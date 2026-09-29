"""งบกระทบยอดธนาคาร (Bank Reconciliation)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import (
    Account,
    BANK_RECON_ADJ_TYPES,
    BankClearedLine,
    BankReconciliation,
    BankReconciliationAdjustment,
    Journal,
    JournalLine,
)
from .services import post_journal


def tenant_redirect(request, url_name, *args, **kwargs):
    from django.shortcuts import redirect
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


def _dec(value, default='0'):
    try:
        return Decimal(str(value or default)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0.00')


def _parse_date(raw, fallback=None):
    raw = (raw or '').strip()
    if not raw:
        return fallback or timezone.localdate()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return fallback or timezone.localdate()


def _is_bank_account(account):
    text = f'{account.code} {account.name}'.lower()
    bank_terms = ('ธนาคาร', 'เงินฝาก', 'bank', 'ออมทรัพย์', 'กระแสรายวัน')
    cash_only = ('เงินสด', 'cash')
    if any(t in text for t in cash_only) and not any(t in text for t in bank_terms):
        return False
    return any(t in text for t in bank_terms)


def _leaf_asset_accounts(tenant):
    qs = Account.objects.filter(tenant=tenant, type='asset', is_active=True).order_by('code')
    accounts = list(qs)
    parent_codes = {a.parent for a in accounts if a.parent}
    return [a for a in accounts if a.code not in parent_codes]


def get_bank_accounts(tenant):
    leaves = _leaf_asset_accounts(tenant)
    banks = [a for a in leaves if _is_bank_account(a)]
    return banks or leaves


def _reversed_journal_pk_set(tenant):
    """PKs of journals that already have a posted reverse_entry."""
    reversed_ids = set(
        Journal.objects.filter(
            tenant=tenant,
            ref_type='reverse_entry',
            is_posted=True,
        ).exclude(ref_id='')
        .values_list('ref_id', flat=True)
    )
    result = set()
    for rid in reversed_ids:
        try:
            result.add(int(rid))
        except (TypeError, ValueError):
            continue
    return result


def _is_recon_ignored_journal(journal, reversed_pk_set):
    """Skip reversed originals and reverse_entry rows in bank recon."""
    if not journal:
        return True
    if (journal.ref_type or '') == 'reverse_entry':
        return True
    if journal.id in reversed_pk_set:
        return True
    return False


def account_book_balance(account, tenant, through):
    """ยอดตามบัญชีสำหรับกระทบยอด = opening + posted lines ถึงวัน through

    ไม่นับรายการที่ถูก reverse แล้ว และไม่นับ reverse_entry
    (แม้วัน reverse จะอยู่หลังวัน Statement — เพราะรายการเดิมเป็นรายการผิด)
    """
    bal = Decimal(account.opening_balance or Decimal('0.00'))
    reversed_pk_set = _reversed_journal_pk_set(tenant)
    lines = (
        JournalLine.objects.select_related('journal')
        .filter(
            journal__tenant=tenant,
            journal__is_posted=True,
            account=account,
            journal__jdate__lte=through,
        )
    )
    debit = Decimal('0.00')
    credit = Decimal('0.00')
    for line in lines:
        if _is_recon_ignored_journal(line.journal, reversed_pk_set):
            continue
        debit += Decimal(str(line.debit or 0))
        credit += Decimal(str(line.credit or 0))
    if account.normal == 'credit':
        return (bal + credit - debit).quantize(Decimal('0.01'))
    return (bal + debit - credit).quantize(Decimal('0.01'))


def cleared_journal_line_ids(tenant, account, *, exclude_recon_id=None):
    """Journal lines already cleared on a non-void reconciliation for this account."""
    qs = BankClearedLine.objects.filter(
        reconciliation__tenant=tenant,
        reconciliation__account=account,
    ).exclude(reconciliation__status='void')
    if exclude_recon_id:
        qs = qs.exclude(reconciliation_id=exclude_recon_id)
    return set(qs.values_list('journal_line_id', flat=True))


def uncleared_book_lines(tenant, account, through, *, exclude_recon_id=None, include_cleared_ids=None):
    """Posted GL lines on/before statement date that are not cleared elsewhere.

    Each row includes ``balance`` = running book balance after that line
    (excluding reversed journals / reverse entries).
    """
    already = cleared_journal_line_ids(tenant, account, exclude_recon_id=exclude_recon_id)
    include_cleared_ids = set(include_cleared_ids or [])
    reversed_pk_set = _reversed_journal_pk_set(tenant)

    lines = list(
        JournalLine.objects.select_related('journal')
        .filter(
            journal__tenant=tenant,
            journal__is_posted=True,
            account=account,
            journal__jdate__lte=through,
        )
        .order_by('journal__jdate', 'journal_id', 'id')
    )
    running = Decimal(account.opening_balance or Decimal('0.00'))
    result = []
    for line in lines:
        journal = line.journal
        if _is_recon_ignored_journal(journal, reversed_pk_set):
            continue

        debit = Decimal(str(line.debit or 0))
        credit = Decimal(str(line.credit or 0))
        if account.normal == 'credit':
            running = (running + credit - debit).quantize(Decimal('0.01'))
        else:
            running = (running + debit - credit).quantize(Decimal('0.01'))

        if line.id in already and line.id not in include_cleared_ids:
            continue
        result.append({
            'line': line,
            'debit': debit,
            'credit': credit,
            'is_deposit': debit > 0,
            'is_payment': credit > 0,
            'amount': debit if debit > 0 else credit,
            'cleared': line.id in include_cleared_ids,
            'balance': running,
        })
    return result


def _leaf_accounts_of_type(tenant, *account_types):
    qs = Account.objects.filter(
        tenant=tenant, type__in=account_types, is_active=True,
    ).order_by('code')
    accounts = list(qs)
    parent_codes = {a.parent for a in accounts if a.parent}
    return [a for a in accounts if a.code not in parent_codes]


def _default_bank_fee_expense(tenant):
    """Prefer bank fee / other expense leaf accounts."""
    keywords = ('ค่าธรรมเนียม', 'ธนาคาร', 'bank fee', 'bank charge', 'ค่าใช้จ่ายอื่น')
    expenses = _leaf_accounts_of_type(tenant, 'expense')
    for acc in expenses:
        text = f'{acc.code} {acc.name}'.lower()
        if any(k.lower() in text for k in keywords):
            return acc
    return expenses[0] if expenses else None


# ประเภทปรับที่เพิ่มยอดธนาคาร (Dr ธนาคาร / Cr คู่บัญชี)
_ADJ_BANK_ADD = frozenset({'outstanding_deposit', 'bank_interest', 'other_add'})
# ประเภทปรับที่ลดยอดธนาคาร (Dr คู่บัญชี / Cr ธนาคาร)
_ADJ_BANK_SUB = frozenset({'outstanding_check', 'bank_charge', 'other_sub'})


def _attach_bank_line_and_refresh(tenant, recon, journal):
    """ติ๊กขึ้นเงินบรรทัดธนาคารของ JV นี้ แล้วรีเฟรชยอด book."""
    bank = recon.account
    bank_line = (
        JournalLine.objects.filter(journal=journal, account=bank)
        .order_by('id')
        .first()
    )
    if bank_line:
        BankClearedLine.objects.get_or_create(
            reconciliation=recon, journal_line=bank_line,
        )
    recon.book_balance = account_book_balance(bank, tenant, recon.statement_date)
    recon.save(update_fields=['book_balance', 'updated_at'])
    return journal


def _post_recon_bank_expense_journal(tenant, recon, *, jdate, description, amount, expense_account):
    """Dr ค่าใช้จ่าย / Cr บัญชีธนาคาร — ลงบัญชีทันที."""
    bank = recon.account
    amount = Decimal(str(amount)).quantize(Decimal('0.01'))
    if amount <= 0:
        raise ValueError('จำนวนเงินต้องมากกว่า 0')
    desc = (description or '').strip() or 'ค่าธรรมเนียมธนาคาร / รายการระหว่างทาง'
    journal = post_journal(
        jdate,
        f'{desc} | กระทบยอด {bank.code}',
        [
            (expense_account.code, desc, amount, Decimal('0.00')),
            (bank.code, desc, Decimal('0.00'), amount),
        ],
        ref_type='bank_recon',
        ref_id=str(recon.id),
        tenant=tenant,
        force_posted=True,
    )
    return _attach_bank_line_and_refresh(tenant, recon, journal)


def _post_recon_bank_deposit_journal(tenant, recon, *, jdate, description, amount, counter_account):
    """Dr บัญชีธนาคาร / Cr คู่บัญชี — เงินฝากระหว่างทาง / ดอกเบี้ย / รับเข้า."""
    bank = recon.account
    amount = Decimal(str(amount)).quantize(Decimal('0.01'))
    if amount <= 0:
        raise ValueError('จำนวนเงินต้องมากกว่า 0')
    if counter_account.id == bank.id:
        raise ValueError('คู่บัญชีต้องไม่ใช่บัญชีธนาคารเดียวกัน')
    desc = (description or '').strip() or 'เงินฝากระหว่างทาง'
    journal = post_journal(
        jdate,
        f'{desc} | กระทบยอด {bank.code}',
        [
            (bank.code, desc, amount, Decimal('0.00')),
            (counter_account.code, desc, Decimal('0.00'), amount),
        ],
        ref_type='bank_recon',
        ref_id=str(recon.id),
        tenant=tenant,
        force_posted=True,
    )
    return _attach_bank_line_and_refresh(tenant, recon, journal)


def compute_recon_totals(recon):
    cleared = list(
        BankClearedLine.objects.filter(reconciliation=recon)
        .select_related('journal_line')
    )
    cleared_deposits = Decimal('0.00')
    cleared_payments = Decimal('0.00')
    for row in cleared:
        jl = row.journal_line
        cleared_deposits += Decimal(str(jl.debit or 0))
        cleared_payments += Decimal(str(jl.credit or 0))

    adj_add = Decimal('0.00')
    adj_sub = Decimal('0.00')
    for adj in recon.adjustments.all():
        signed = adj.signed_amount
        if signed >= 0:
            adj_add += signed
        else:
            adj_sub += abs(signed)

    book = Decimal(str(recon.book_balance or 0))
    statement = Decimal(str(recon.statement_ending_balance or 0))
    adjusted_book = (book + adj_add - adj_sub).quantize(Decimal('0.01'))
    difference = (statement - adjusted_book).quantize(Decimal('0.01'))
    return {
        'cleared_deposits': cleared_deposits.quantize(Decimal('0.01')),
        'cleared_payments': cleared_payments.quantize(Decimal('0.01')),
        'cleared_count': len(cleared),
        'adj_add': adj_add.quantize(Decimal('0.01')),
        'adj_sub': adj_sub.quantize(Decimal('0.01')),
        'adjusted_book': adjusted_book,
        'difference': difference,
        'is_balanced': difference == Decimal('0.00'),
    }


def bank_recon_list_view(request):
    tenant = request.tenant
    recons = (
        BankReconciliation.objects.filter(tenant=tenant)
        .select_related('account', 'created_by', 'completed_by')
        .order_by('-statement_date', '-id')[:100]
    )
    bank_accounts = get_bank_accounts(tenant)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'create':
            account_id = request.POST.get('account_id')
            account = get_object_or_404(Account, pk=account_id, tenant=tenant)
            statement_date = _parse_date(request.POST.get('statement_date'))
            ending = _dec(request.POST.get('statement_ending_balance'))
            note = (request.POST.get('note') or '').strip()
            book = account_book_balance(account, tenant, statement_date)
            recon = BankReconciliation.objects.create(
                tenant=tenant,
                account=account,
                statement_date=statement_date,
                statement_ending_balance=ending,
                book_balance=book,
                note=note,
                created_by=request.user if request.user.is_authenticated else None,
            )
            upload = request.FILES.get('statement_file')
            if upload:
                recon.statement_file = upload
                recon.save(update_fields=['statement_file'])
            messages.success(
                request,
                f'สร้างงบกระทบยอด {account.code} ณ {statement_date.strftime("%d/%m/%Y")} แล้ว',
            )
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

    return render(request, 'accounting/bank_recon_list.html', {
        'section': 'bank_reconciliation',
        'recons': recons,
        'bank_accounts': bank_accounts,
        'today': timezone.localdate(),
    })


def bank_recon_detail_view(request, recon_id):
    tenant = request.tenant
    recon = get_object_or_404(
        BankReconciliation.objects.select_related('account'),
        pk=recon_id, tenant=tenant,
    )

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()

        if not recon.is_editable and action not in ('reopen', 'void'):
            messages.error(request, 'งบนี้กระทบยอดแล้ว — เปิดใหม่ก่อนแก้ไข')
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'refresh_book':
            recon.book_balance = account_book_balance(
                recon.account, tenant, recon.statement_date,
            )
            recon.save(update_fields=['book_balance', 'updated_at'])
            messages.success(request, 'รีเฟรชยอดตามบัญชีแล้ว')
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'update_header':
            recon.statement_date = _parse_date(
                request.POST.get('statement_date'), recon.statement_date,
            )
            recon.statement_ending_balance = _dec(request.POST.get('statement_ending_balance'))
            recon.note = (request.POST.get('note') or '').strip()
            recon.book_balance = account_book_balance(
                recon.account, tenant, recon.statement_date,
            )
            upload = request.FILES.get('statement_file')
            update_fields = [
                'statement_date', 'statement_ending_balance', 'note',
                'book_balance', 'updated_at',
            ]
            if upload:
                recon.statement_file = upload
                update_fields.append('statement_file')
            recon.save(update_fields=update_fields)
            messages.success(request, 'บันทึกหัวข้องบกระทบยอดแล้ว')
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'save_clears':
            selected = set()
            for raw in request.POST.getlist('cleared_line_ids'):
                try:
                    selected.add(int(raw))
                except (TypeError, ValueError):
                    continue
            eligible_ids = {
                row['line'].id
                for row in uncleared_book_lines(
                    tenant, recon.account, recon.statement_date,
                    exclude_recon_id=recon.id,
                    include_cleared_ids=set(
                        BankClearedLine.objects.filter(reconciliation=recon)
                        .values_list('journal_line_id', flat=True)
                    ),
                )
            }
            selected &= eligible_ids
            with transaction.atomic():
                BankClearedLine.objects.filter(reconciliation=recon).exclude(
                    journal_line_id__in=selected,
                ).delete()
                existing = set(
                    BankClearedLine.objects.filter(reconciliation=recon)
                    .values_list('journal_line_id', flat=True)
                )
                to_add = selected - existing
                BankClearedLine.objects.bulk_create([
                    BankClearedLine(reconciliation=recon, journal_line_id=jid)
                    for jid in to_add
                ])
            messages.success(request, f'บันทึกรายการกระทบยอด {len(selected)} รายการ')
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'add_adjustment':
            adj_type = (request.POST.get('adj_type') or '').strip()
            valid_types = {k for k, _ in BANK_RECON_ADJ_TYPES}
            if adj_type not in valid_types:
                messages.error(request, 'ประเภทการปรับไม่ถูกต้อง')
                return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)
            desc = (request.POST.get('description') or '').strip()
            amount = _dec(request.POST.get('amount'))
            if not desc or amount <= 0:
                messages.error(request, 'กรุณาระบุรายละเอียดและจำนวนเงิน (> 0)')
                return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)
            BankReconciliationAdjustment.objects.create(
                reconciliation=recon,
                adj_type=adj_type,
                adj_date=_parse_date(request.POST.get('adj_date'), None)
                if (request.POST.get('adj_date') or '').strip() else None,
                description=desc,
                amount=amount,
            )
            messages.success(request, 'เพิ่มรายการระหว่างทางแล้ว')
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'post_bank_expense':
            # สร้างรายการลงบัญชีทันที (ตัดออกจากธนาคาร หรือ รับเข้าธนาคาร)
            desc = (request.POST.get('description') or '').strip()
            amount = _dec(request.POST.get('amount'))
            jdate = _parse_date(
                request.POST.get('jdate'), recon.statement_date,
            )
            direction = (request.POST.get('direction') or 'out').strip()
            counter_id = request.POST.get('counter_account_id') or request.POST.get('expense_account_id')
            if not desc or amount <= 0:
                messages.error(request, 'กรุณาระบุรายละเอียดและจำนวนเงิน (> 0)')
                return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)
            try:
                with transaction.atomic():
                    if direction == 'in':
                        counter = get_object_or_404(
                            Account, pk=counter_id, tenant=tenant, is_active=True,
                        )
                        if counter.type not in ('asset', 'liability', 'revenue', 'equity'):
                            raise ValueError('คู่บัญชียอดรับเข้าต้องเป็น สินทรัพย์ / หนี้สิน / รายได้')
                        journal = _post_recon_bank_deposit_journal(
                            tenant, recon,
                            jdate=jdate,
                            description=desc,
                            amount=amount,
                            counter_account=counter,
                        )
                        msg = (
                            f'ลงบัญชีแล้ว {journal.entry_no}: Dr {recon.account.code} / '
                            f'Cr {counter.code} {amount:,.2f}'
                        )
                    else:
                        expense = get_object_or_404(
                            Account, pk=counter_id, tenant=tenant,
                            type__in=('expense', 'cogs', 'liability'), is_active=True,
                        )
                        journal = _post_recon_bank_expense_journal(
                            tenant, recon,
                            jdate=jdate,
                            description=desc,
                            amount=amount,
                            expense_account=expense,
                        )
                        msg = (
                            f'ลงบัญชีแล้ว {journal.entry_no}: Dr {expense.code} / '
                            f'Cr {recon.account.code} {amount:,.2f}'
                        )
                messages.success(request, f'{msg} — รายการโผล่ในตารางซ้ายแล้ว')
            except ValueError as exc:
                messages.error(request, str(exc))
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'post_adjustment_to_journal':
            # แปลงรายการระหว่างทาง → ลงบัญชี แล้วลบรายการปรับ
            adj = get_object_or_404(
                BankReconciliationAdjustment,
                pk=request.POST.get('adj_id'),
                reconciliation=recon,
            )
            counter_id = request.POST.get('counter_account_id') or request.POST.get('expense_account_id')
            jdate = adj.adj_date or recon.statement_date
            try:
                with transaction.atomic():
                    if adj.adj_type in _ADJ_BANK_ADD:
                        counter = get_object_or_404(
                            Account, pk=counter_id, tenant=tenant, is_active=True,
                        )
                        if counter.type not in ('asset', 'liability', 'revenue', 'equity'):
                            raise ValueError('คู่บัญชีเงินฝากระหว่างทางต้องเป็น สินทรัพย์ / หนี้สิน / รายได้')
                        journal = _post_recon_bank_deposit_journal(
                            tenant, recon,
                            jdate=jdate,
                            description=adj.description,
                            amount=adj.amount,
                            counter_account=counter,
                        )
                    elif adj.adj_type in _ADJ_BANK_SUB:
                        expense = get_object_or_404(
                            Account, pk=counter_id, tenant=tenant,
                            type__in=('expense', 'cogs', 'liability'), is_active=True,
                        )
                        journal = _post_recon_bank_expense_journal(
                            tenant, recon,
                            jdate=jdate,
                            description=adj.description,
                            amount=adj.amount,
                            expense_account=expense,
                        )
                    else:
                        raise ValueError('ประเภทรายการปรับไม่รองรับการลงบัญชี')
                    adj.delete()
                messages.success(
                    request,
                    f'แปลงรายการระหว่างทาง → ลงบัญชี {journal.entry_no} แล้ว',
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'delete_adjustment':
            adj_id = request.POST.get('adj_id')
            deleted, _ = BankReconciliationAdjustment.objects.filter(
                pk=adj_id, reconciliation=recon,
            ).delete()
            if deleted:
                messages.success(request, 'ลบรายการปรับแล้ว')
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'complete':
            totals = compute_recon_totals(recon)
            if not totals['is_balanced']:
                messages.error(
                    request,
                    f'ยังกระทบยอดไม่ลงตัว — ผลต่าง {totals["difference"]:,.2f} บาท '
                    f'(ต้องเป็น 0.00)',
                )
                return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)
            recon.status = 'completed'
            recon.completed_at = timezone.now()
            recon.completed_by = request.user if request.user.is_authenticated else None
            recon.save(update_fields=[
                'status', 'completed_at', 'completed_by', 'updated_at',
            ])
            messages.success(request, 'กระทบยอดธนาคารสำเร็จ — ผลต่างเป็นศูนย์')
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'reopen':
            if recon.status != 'completed':
                messages.error(request, 'เปิดใหม่ได้เฉพาะงบที่กระทบยอดแล้ว')
                return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)
            recon.status = 'draft'
            recon.completed_at = None
            recon.completed_by = None
            recon.save(update_fields=[
                'status', 'completed_at', 'completed_by', 'updated_at',
            ])
            messages.success(request, 'เปิดงบกระทบยอดเป็นร่างแล้ว')
            return tenant_redirect(request, 'accounting:bank_recon_detail', recon.id)

        if action == 'void':
            recon.status = 'void'
            recon.save(update_fields=['status', 'updated_at'])
            messages.warning(request, 'ยกเลิกงบกระทบยอดแล้ว')
            return tenant_redirect(request, 'accounting:bank_reconciliation')

    this_cleared_ids = set(
        BankClearedLine.objects.filter(reconciliation=recon)
        .values_list('journal_line_id', flat=True)
    )
    book_rows = uncleared_book_lines(
        tenant, recon.account, recon.statement_date,
        exclude_recon_id=recon.id,
        include_cleared_ids=this_cleared_ids,
    )
    adjustments = list(recon.adjustments.all())
    totals = compute_recon_totals(recon)
    expense_accounts = _leaf_accounts_of_type(tenant, 'expense', 'cogs', 'liability')
    # คู่บัญชีสำหรับรับเข้าธนาคาร (เงินฝากระหว่างทาง / ดอกเบี้ย)
    deposit_counter_accounts = [
        a for a in _leaf_accounts_of_type(tenant, 'asset', 'liability', 'revenue', 'equity')
        if a.id != recon.account_id
    ]
    default_expense = _default_bank_fee_expense(tenant)
    default_deposit_counter = None
    for acc in deposit_counter_accounts:
        text = f'{acc.code} {acc.name}'
        if any(k in text for k in ('เงินประกัน', 'มัดจำ', 'ดอกเบี้ย', 'รายได้อื่น')):
            default_deposit_counter = acc
            break
    if default_deposit_counter is None and deposit_counter_accounts:
        default_deposit_counter = deposit_counter_accounts[0]

    return render(request, 'accounting/bank_recon_detail.html', {
        'section': 'bank_reconciliation',
        'recon': recon,
        'book_rows': book_rows,
        'adjustments': adjustments,
        'adj_types': BANK_RECON_ADJ_TYPES,
        'totals': totals,
        'expense_accounts': expense_accounts,
        'deposit_counter_accounts': deposit_counter_accounts,
        'default_expense_id': default_expense.id if default_expense else None,
        'default_deposit_counter_id': (
            default_deposit_counter.id if default_deposit_counter else None
        ),
        'adj_bank_add_types': _ADJ_BANK_ADD,
        'adj_bank_sub_types': _ADJ_BANK_SUB,
    })
