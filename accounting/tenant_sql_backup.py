"""
Per-tenant SQL backup / restore for shared-database multi-tenancy.

Export produces a PostgreSQL-compatible .sql file with DELETE + INSERT statements
for every row belonging to one tenant (including child tables without a tenant FK).
Filename convention: ``{tenant_name}_backup.sql``.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, List, Optional, Sequence, Tuple

from django.apps import apps
from django.db import connection, transaction
from django.db.models import Model, QuerySet
from django.utils import timezone


BACKUP_FORMAT = 'ACCOUNTING2_TENANT_SQL_BACKUP'
BACKUP_VERSION = 1

# Insert order: parents before children (FK-safe).
# filter_path: ORM lookup from model → tenant, e.g. 'tenant' or 'journal__tenant'
EXPORT_TABLES: Sequence[Tuple[str, str]] = (
    ('accounting.FiscalYear', 'tenant'),
    ('accounting.CompanySetting', 'tenant'),
    ('accounting.Account', 'tenant'),
    ('accounting.FinancialStatementMapping', 'tenant'),
    ('accounting.ProductUnit', 'tenant'),
    ('accounting.Warehouse', 'tenant'),
    ('accounting.Customer', 'tenant'),
    ('accounting.Supplier', 'tenant'),
    ('accounting.Product', 'tenant'),
    ('accounting.StockBalance', 'tenant'),
    ('accounting.Employee', 'tenant'),
    ('accounting.OverheadPool', 'tenant'),
    ('accounting.OverheadPoolAccount', 'pool__tenant'),
    ('accounting.Journal', 'tenant'),
    ('accounting.JournalLine', 'journal__tenant'),
    ('accounting.JournalAttachment', 'journal__tenant'),
    ('accounting.Quotation', 'tenant'),
    ('accounting.QuotationItem', 'quotation__tenant'),
    ('accounting.Invoice', 'tenant'),
    ('accounting.InvoiceItem', 'invoice__tenant'),
    ('accounting.Purchase', 'tenant'),
    ('accounting.PurchaseItem', 'purchase__tenant'),
    ('accounting.CreditDebitNote', 'tenant'),
    ('accounting.CreditDebitNoteItem', 'note__tenant'),
    ('accounting.Receipt', 'tenant'),
    ('accounting.Payment', 'tenant'),
    ('accounting.CustomerDeposit', 'tenant'),
    ('accounting.CustomerDepositApplication', 'deposit__tenant'),
    ('accounting.VendorDeposit', 'tenant'),
    ('accounting.VendorDepositApplication', 'deposit__tenant'),
    ('accounting.WithholdingTaxCertificate', 'tenant'),
    ('accounting.StockMove', 'tenant'),
    ('accounting.ElectricityBill', 'tenant'),
    ('accounting.FixedAsset', 'tenant'),
    ('accounting.DepreciationRun', 'tenant'),
    ('accounting.DepreciationRunLine', 'run__tenant'),
    ('accounting.ETaxDocument', 'tenant'),
    ('accounting.Budget', 'tenant'),
    ('accounting.PayrollPeriod', 'tenant'),
    ('accounting.PayrollRecord', 'tenant'),
    ('accounting.PayrollPayment', 'tenant'),
    ('accounting.JobOrder', 'tenant'),
    ('accounting.JobOrderEmployee', 'tenant'),
    ('accounting.JobCost', 'tenant'),
    ('accounting.OverheadAllocationRun', 'tenant'),
    ('accounting.OverheadAllocationLine', 'run__tenant'),
    ('accounting.TaxMonthClose', 'tenant'),
    ('accounting.TaxAuditTrail', 'tenant'),
    ('accounting.TenantActivityLog', 'tenant'),
    ('accounting.PackagePayment', 'tenant'),
    ('accounting.UserProfile', 'tenant'),
    ('accounting.UserFeaturePermission', 'tenant'),
)


class TenantBackupError(Exception):
    """Raised when export/import cannot proceed safely."""


def _resolve_model(label: str) -> type[Model]:
    return apps.get_model(label)


def backup_filename(tenant) -> str:
    """Return ``{tenant_name}_backup.sql``, keeping Thai characters."""
    raw_name = (getattr(tenant, 'name', None) or getattr(tenant, 'slug', None) or 'tenant').strip()
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', raw_name)
    safe = re.sub(r'\s+', ' ', safe).strip(' .')
    if not safe:
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', (getattr(tenant, 'slug', None) or 'tenant')).strip(' .') or 'tenant'
    return f'{safe}_backup.sql'


def content_disposition_attachment(filename: str) -> str:
    """Attachment header that keeps a Unicode tenant name in the download."""
    from urllib.parse import quote
    ascii_name = filename.encode('ascii', 'ignore').decode().strip('._') or 'backup.sql'
    if not ascii_name.lower().endswith('.sql'):
        ascii_name = 'backup.sql'
    encoded = quote(filename, safe='')
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


def _concrete_columns(model: type[Model]) -> List[str]:
    cols = []
    for field in model._meta.local_fields:
        if field.many_to_many:
            continue
        cols.append(field.column)
    return cols


def _db_columns_for_table(table: str) -> set[str]:
    with connection.cursor() as cursor:
        description = connection.introspection.get_table_description(cursor, table)
    return {col.name for col in description}


def _sql_literal(value: Any) -> str:
    if value is None:
        return 'NULL'
    if isinstance(value, bool):
        return 'TRUE' if value else 'FALSE'
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        if value != value or value in (float('inf'), float('-inf')):
            return 'NULL'
        return repr(value)
    if isinstance(value, Decimal):
        return format(value, 'f')
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
            return _quote_str(value.strftime('%Y-%m-%d %H:%M:%S.%f%z'))
        return _quote_str(value.strftime('%Y-%m-%d %H:%M:%S.%f'))
    if isinstance(value, date):
        return _quote_str(value.isoformat())
    if isinstance(value, time):
        return _quote_str(value.isoformat())
    if isinstance(value, (bytes, memoryview)):
        raw = bytes(value)
        return f"E'\\\\x{raw.hex()}'"
    if isinstance(value, (list, dict)):
        import json
        return _quote_str(json.dumps(value, ensure_ascii=False, default=str))
    # FileField / ImageField / str / UUID / etc.
    return _quote_str(str(value))

def _quote_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _row_values(model: type[Model], obj: Model, columns: Sequence[str]) -> List[Any]:
    values = []
    field_by_column = {f.column: f for f in model._meta.local_fields}
    for col in columns:
        field = field_by_column[col]
        values.append(getattr(obj, field.attname))
    return values


def _sql_literal_for_field(field, value: Any) -> str:
    lit = _sql_literal(value)
    if value is not None and field.get_internal_type() == 'JSONField' and lit != 'NULL':
        return f'{lit}::jsonb'
    return lit


def _queryset_for(tenant, model: type[Model], filter_path: str) -> QuerySet:
    return model.objects.filter(**{filter_path: tenant}).order_by('pk')


def _raw_wipe_tenant(cursor, tenant_id: int) -> None:
    """Delete this tenant's backup tables on the same connection that will INSERT."""
    tid = int(tenant_id)
    for label, filter_path in reversed(EXPORT_TABLES):
        model = _resolve_model(label)
        table = model._meta.db_table
        if filter_path == 'tenant':
            cursor.execute(
                f'DELETE FROM {_quote_ident(table)} WHERE {_quote_ident("tenant_id")} = %s',
                [tid],
            )
            continue
        parent_field = filter_path.split('__')[0]
        parent_model_field = model._meta.get_field(parent_field)
        parent_model = parent_model_field.related_model
        parent_table = parent_model._meta.db_table
        fk_col = parent_model_field.column
        rest = '__'.join(filter_path.split('__')[1:])
        if rest != 'tenant':
            continue
        cursor.execute(
            f'DELETE FROM {_quote_ident(table)} WHERE {_quote_ident(fk_col)} IN '
            f'(SELECT {_quote_ident("id")} FROM {_quote_ident(parent_table)} '
            f'WHERE {_quote_ident("tenant_id")} = %s)',
            [tid],
        )


def wipe_tenant_backup_tables(tenant) -> None:
    """Delete all backed-up tenant rows (child → parent). Keeps the Tenant row."""
    for label, filter_path in reversed(EXPORT_TABLES):
        model = _resolve_model(label)
        model.objects.filter(**{filter_path: tenant}).delete()


def export_tenant_sql(tenant) -> str:
    """Build a full SQL backup string for one tenant."""
    now = timezone.localtime()
    lines: List[str] = [
        f'-- {BACKUP_FORMAT} {BACKUP_VERSION}',
        f'-- tenant_id: {tenant.pk}',
        f'-- tenant_slug: {tenant.slug}',
        f'-- tenant_name: {tenant.name}',
        f'-- exported_at: {now.isoformat()}',
        '-- NOTE: FileField/ImageField values are stored paths only; copy MEDIA files separately if needed.',
        '-- NOTE: Restore is intended after clearing this tenant\'s data (or via the Import UI).',
        '',
        'BEGIN;',
        '',
    ]

    # DELETE in reverse dependency order
    lines.append(f'-- Clear existing data for tenant_id={tenant.pk}')
    for label, filter_path in reversed(EXPORT_TABLES):
        model = _resolve_model(label)
        table = model._meta.db_table
        if filter_path == 'tenant':
            lines.append(
                f'DELETE FROM {_quote_ident(table)} WHERE {_quote_ident("tenant_id")} = {int(tenant.pk)};'
            )
        else:
            # Child table: delete via parent subquery
            parent_field = filter_path.split('__')[0]
            parent_model_field = model._meta.get_field(parent_field)
            parent_model = parent_model_field.related_model
            parent_table = parent_model._meta.db_table
            fk_col = parent_model_field.column
            # Remaining path after parent, e.g. journal__tenant → tenant on parent
            rest = '__'.join(filter_path.split('__')[1:])
            if rest == 'tenant':
                lines.append(
                    f'DELETE FROM {_quote_ident(table)} WHERE {_quote_ident(fk_col)} IN '
                    f'(SELECT {_quote_ident("id")} FROM {_quote_ident(parent_table)} '
                    f'WHERE {_quote_ident("tenant_id")} = {int(tenant.pk)});'
                )
            else:
                # Should not happen with current EXPORT_TABLES; fall back to ORM ids
                ids = list(
                    model.objects.filter(**{filter_path: tenant}).values_list('pk', flat=True)
                )
                if ids:
                    id_list = ', '.join(str(i) for i in ids)
                    lines.append(
                        f'DELETE FROM {_quote_ident(table)} WHERE {_quote_ident("id")} IN ({id_list});'
                    )
                else:
                    lines.append(f'-- (no rows) DELETE skipped for {_quote_ident(table)}')
    lines.append('')

    # INSERT in forward order
    for label, filter_path in EXPORT_TABLES:
        model = _resolve_model(label)
        table = model._meta.db_table
        all_columns = _concrete_columns(model)
        db_columns = _db_columns_for_table(table)
        columns = [col for col in all_columns if col in db_columns]
        qs = _queryset_for(tenant, model, filter_path)
        count = qs.count()
        lines.append(f'-- {label} → {table} ({count} rows)')
        if count == 0:
            lines.append('')
            continue
        if not columns:
            lines.append(f'-- skipped: no compatible columns found in DB table "{table}"')
            lines.append('')
            continue
        col_sql = ', '.join(_quote_ident(c) for c in columns)
        field_by_column = {f.column: f for f in model._meta.local_fields if f.column in columns}
        field_attnames = [field_by_column[c].attname for c in columns]
        for vals in qs.values_list(*field_attnames):
            val_sql = ', '.join(
                _sql_literal_for_field(field_by_column[c], v)
                for c, v in zip(columns, vals)
            )
            lines.append(
                f'INSERT INTO {_quote_ident(table)} ({col_sql}) VALUES ({val_sql});'
            )
        lines.append('')

    # Bump sequences so future inserts don't collide
    lines.append('-- Reset sequences')
    seen_tables = set()
    for label, _fp in EXPORT_TABLES:
        model = _resolve_model(label)
        table = model._meta.db_table
        if table in seen_tables:
            continue
        seen_tables.add(table)
        pk = model._meta.pk
        if not pk or not getattr(pk, 'column', None):
            continue
        if pk.get_internal_type() not in ('AutoField', 'BigAutoField', 'SmallAutoField'):
            continue
        lines.append(
            f"SELECT setval(pg_get_serial_sequence('{table}', '{pk.column}'), "
            f"COALESCE((SELECT MAX({_quote_ident(pk.column)}) FROM {_quote_ident(table)}), 1));"
        )

    lines.append('')
    lines.append('COMMIT;')
    lines.append('')
    return '\n'.join(lines)


def _parse_header(sql_text: str) -> dict:
    meta = {}
    for line in sql_text.splitlines()[:20]:
        if not line.startswith('--'):
            continue
        body = line[2:].strip()
        if body.startswith(BACKUP_FORMAT):
            parts = body.split()
            meta['format'] = parts[0]
            if len(parts) > 1 and parts[1].isdigit():
                meta['version'] = int(parts[1])
        elif ':' in body:
            key, _, val = body.partition(':')
            key = key.strip().lower().replace(' ', '_')
            if key in ('tenant_id', 'tenant_slug', 'tenant_name', 'exported_at'):
                meta[key] = val.strip()
    return meta


def _rewrite_tenant_ids(sql_text: str, source_tenant_id: int, target_tenant_id: int) -> str:
    if source_tenant_id == target_tenant_id:
        return sql_text
    # Rewrite only tenant_id literals in DELETE/INSERT we generate.
    # Pattern: "tenant_id" = N   or   tenant_id column value between commas after id
    out = sql_text
    out = re.sub(
        rf'(DELETE FROM "[^"]+" WHERE "tenant_id" = ){source_tenant_id}(;)',
        rf'\g<1>{target_tenant_id}\2',
        out,
    )
    out = re.sub(
        rf'(WHERE "tenant_id" = ){source_tenant_id}(\))',
        rf'\g<1>{target_tenant_id}\2',
        out,
    )
    # INSERT column lists always include "tenant_id"; replace the value that sits in that column.
    # Safer approach: replace `, {source},` when preceded by opening values that start with (id, tenant_id, ...)
    # Match VALUES (pk, source_tenant_id, ...) — tenant_id is always the column named tenant_id;
    # for tables with tenant_id, our export puts it at its natural column order (often 2nd).
    def repl_insert(match: re.Match) -> str:
        prefix, cols, values = match.group(1), match.group(2), match.group(3)
        col_list = [c.strip().strip('"') for c in cols.split(',')]
        if 'tenant_id' not in col_list:
            return match.group(0)
        idx = col_list.index('tenant_id')
        # Split values respecting quotes — simple scanner
        parts: List[str] = []
        buf: List[str] = []
        in_str = False
        i = 0
        while i < len(values):
            ch = values[i]
            if in_str:
                buf.append(ch)
                if ch == "'":
                    if i + 1 < len(values) and values[i + 1] == "'":
                        buf.append(values[i + 1])
                        i += 2
                        continue
                    in_str = False
                i += 1
                continue
            if ch == "'":
                in_str = True
                buf.append(ch)
                i += 1
                continue
            if ch == ',':
                parts.append(''.join(buf).strip())
                buf = []
                i += 1
                continue
            buf.append(ch)
            i += 1
        if buf or values.endswith(','):
            parts.append(''.join(buf).strip())
        if idx >= len(parts):
            return match.group(0)
        if parts[idx] == str(source_tenant_id):
            parts[idx] = str(target_tenant_id)
        return f'{prefix}({cols}) VALUES ({", ".join(parts)});'

    out = re.sub(
        r'(INSERT INTO "[^"]+" )'
        r'\(([^)]+)\) VALUES \((.*)\);',
        repl_insert,
        out,
    )
    return out


def _split_sql_statements(sql_text: str) -> List[str]:
    """Split on semicolons outside quotes (good enough for our generated SQL)."""
    stmts: List[str] = []
    buf: List[str] = []
    in_str = False
    i = 0
    text = sql_text
    while i < len(text):
        ch = text[i]
        if in_str:
            buf.append(ch)
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    buf.append(text[i + 1])
                    i += 2
                    continue
                in_str = False
            i += 1
            continue
        if ch == "'":
            in_str = True
            buf.append(ch)
            i += 1
            continue
        if ch == ';':
            stmt = ''.join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
            i += 1
            continue
        # strip full-line comments when buffer empty
        if ch == '-' and i + 1 < len(text) and text[i + 1] == '-' and not ''.join(buf).strip():
            while i < len(text) and text[i] != '\n':
                i += 1
            continue
        buf.append(ch)
        i += 1
    tail = ''.join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


_INSERT_RE = re.compile(
    r'^INSERT INTO "([^"]+)" \(([^)]+)\) VALUES \((.*)\)\s*;?\s*$',
    re.S,
)


def _split_csv_values(values: str) -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    in_str = False
    i = 0
    while i < len(values):
        ch = values[i]
        if in_str:
            buf.append(ch)
            if ch == "'":
                if i + 1 < len(values) and values[i + 1] == "'":
                    buf.append(values[i + 1])
                    i += 2
                    continue
                in_str = False
            i += 1
            continue
        if ch == "'":
            in_str = True
            buf.append(ch)
            i += 1
            continue
        if ch == ',':
            parts.append(''.join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf or values.endswith(','):
        parts.append(''.join(buf).strip())
    return parts


def _parse_insert_statement(stmt: str):
    match = _INSERT_RE.match(stmt.strip())
    if not match:
        return None
    table = match.group(1)
    columns = [col.strip().strip('"') for col in match.group(2).split(',')]
    parts = _split_csv_values(match.group(3))
    if len(parts) != len(columns):
        return None
    return table, columns, parts


def _model_by_table() -> dict:
    found = {}
    for label, _filter_path in EXPORT_TABLES:
        model = _resolve_model(label)
        found[model._meta.db_table] = model
    return found


def _fk_columns(model):
    found = []
    for field in model._meta.local_fields:
        if not getattr(field, 'many_to_one', False) or not field.column:
            continue
        remote = field.related_model
        if remote is None:
            continue
        found.append((field.column, remote._meta.db_table))
    return found


def _alloc_new_ids(cursor, table: str, pk_col: str, count: int) -> List[int]:
    cursor.execute(
        f'SELECT COALESCE(MAX({_quote_ident(pk_col)}), 0) FROM {_quote_ident(table)}'
    )
    start = int(cursor.fetchone()[0] or 0)
    return list(range(start + 1, start + 1 + count))


def _execute_remapped_inserts(cursor, statements: List[str], target_tenant_id: int) -> int:
    """Insert backup rows with fresh primary keys so another tenant's ids do not collide."""
    parsed = []
    for stmt in statements:
        if not stmt.lstrip().upper().startswith('INSERT'):
            continue
        item = _parse_insert_statement(stmt)
        if item is None:
            raise TenantBackupError(f'อ่านคำสั่ง INSERT ไม่ได้: {stmt[:160]}')
        parsed.append(item)

    _raw_wipe_tenant(cursor, target_tenant_id)
    models = _model_by_table()
    one_to_one_tenant_tables = set()
    for model in models.values():
        for field in model._meta.local_fields:
            if field.column == 'tenant_id' and getattr(field, 'one_to_one', False):
                one_to_one_tenant_tables.add(model._meta.db_table)
    if one_to_one_tenant_tables:
        kept = []
        seen_one = set()
        for item in reversed(parsed):
            table = item[0]
            if table in one_to_one_tenant_tables:
                if table in seen_one:
                    continue
                seen_one.add(table)
            kept.append(item)
        parsed = list(reversed(kept))
    id_map: dict = {}
    grouped: dict = {}
    for table, columns, parts in parsed:
        grouped.setdefault(table, []).append((columns, parts))
    for table, rows in grouped.items():
        model = models.get(table)
        pk_col = model._meta.pk.column if model is not None and model._meta.pk is not None else 'id'
        if pk_col not in rows[0][0]:
            continue
        idx = rows[0][0].index(pk_col)
        new_ids = _alloc_new_ids(cursor, table, pk_col, len(rows))
        for (_columns, parts), new_id in zip(rows, new_ids):
            old = parts[idx]
            if old.isdigit():
                id_map[(table, int(old))] = new_id

    inserted_keys = set()
    deferred = []
    inserted = 0
    for table, columns, parts in parsed:
        model = models.get(table)
        pk_col = model._meta.pk.column if model is not None and model._meta.pk is not None else 'id'
        parts = list(parts)
        pk_idx = columns.index(pk_col) if pk_col in columns else None
        old_pk = int(parts[pk_idx]) if pk_idx is not None and parts[pk_idx].isdigit() else None
        new_pk = id_map.get((table, old_pk)) if old_pk is not None else None
        if new_pk is not None and pk_idx is not None:
            parts[pk_idx] = str(new_pk)

        for col, target_table in (_fk_columns(model) if model is not None else []):
            if col not in columns:
                continue
            idx = columns.index(col)
            if col == 'tenant_id':
                parts[idx] = str(int(target_tenant_id))
                continue
            raw = parts[idx]
            if raw == 'NULL' or not raw.lstrip('-').isdigit():
                continue
            if target_table not in models:
                continue
            old_fk = int(raw)
            mapped = id_map.get((target_table, old_fk))
            if mapped is None:
                parts[idx] = 'NULL'
                continue
            if (target_table, old_fk) in inserted_keys:
                parts[idx] = str(mapped)
            else:
                parts[idx] = 'NULL'
                if new_pk is not None:
                    deferred.append((table, pk_col, new_pk, col, mapped))

        col_sql = ', '.join(_quote_ident(col) for col in columns)
        if table in one_to_one_tenant_tables and pk_col:
            cursor.execute(
                f'DELETE FROM {_quote_ident(table)} WHERE {_quote_ident("tenant_id")} = %s',
                [int(target_tenant_id)],
            )
        sql = f'INSERT INTO {_quote_ident(table)} ({col_sql}) VALUES ({", ".join(parts)});'
        try:
            sid = transaction.savepoint() if table in one_to_one_tenant_tables else None
            cursor.execute(sql)
            if sid is not None:
                transaction.savepoint_commit(sid)
        except Exception as exc:
            message = str(exc)
            if sid is not None and 'tenant_id_key' in message and pk_col:
                transaction.savepoint_rollback(sid)
                assignments = ', '.join(
                    f'{_quote_ident(col)} = {part}'
                    for col, part in zip(columns, parts)
                    if col != pk_col
                )
                sql = (
                    f'UPDATE {_quote_ident(table)} SET {assignments} '
                    f'WHERE {_quote_ident("tenant_id")} = {int(target_tenant_id)}'
                )
                try:
                    cursor.execute(sql)
                except Exception as update_exc:
                    raise TenantBackupError(
                        f'นำเข้าไม่สำเร็จใกล้คำสั่ง: {sql[:160]}… — {update_exc}'
                    ) from update_exc
            else:
                raise TenantBackupError(
                    f'นำเข้าไม่สำเร็จใกล้คำสั่ง: {sql[:160]}… — {exc}'
                ) from exc
        inserted += 1
        if old_pk is not None:
            inserted_keys.add((table, old_pk))

    for table, pk_col, new_pk, col, mapped in deferred:
        cursor.execute(
            f'UPDATE {_quote_ident(table)} SET {_quote_ident(col)} = %s WHERE {_quote_ident(pk_col)} = %s',
            [mapped, new_pk],
        )

    seen = set()
    for table, model in models.items():
        if table in seen:
            continue
        seen.add(table)
        pk = model._meta.pk
        if pk is None or pk.get_internal_type() not in ('AutoField', 'BigAutoField', 'SmallAutoField'):
            continue
        cursor.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', '{pk.column}'), "
            f"COALESCE((SELECT MAX({_quote_ident(pk.column)}) FROM {_quote_ident(table)}), 1))"
        )
    return inserted


def import_tenant_sql(tenant, sql_text: str, *, wipe_first: bool = True) -> dict:
    """
    Restore a tenant SQL backup into ``tenant``.

    - Validates backup header
    - Optionally wipes current tenant business data (recommended)
    - Rewrites tenant_id from the dump to the target tenant
    - Assigns new primary keys so a copy into another company does not collide
    """
    meta = _parse_header(sql_text)
    if meta.get('format') != BACKUP_FORMAT:
        raise TenantBackupError(
            'ไฟล์นี้ไม่ใช่รูปแบบ SQL backup ของระบบ (ต้องมี header ACCOUNTING2_TENANT_SQL_BACKUP)'
        )
    try:
        source_tenant_id = int(meta.get('tenant_id') or '')
    except (TypeError, ValueError) as exc:
        raise TenantBackupError('ไม่พบ tenant_id ใน header ของไฟล์ backup') from exc

    statements = _split_sql_statements(sql_text)

    inserted = 0
    with transaction.atomic():
        if wipe_first:
            wipe_tenant_backup_tables(tenant)
        with connection.cursor() as cursor:
            inserted = _execute_remapped_inserts(cursor, statements, int(tenant.pk))

    return {
        'source_tenant_id': source_tenant_id,
        'source_slug': meta.get('tenant_slug', ''),
        'source_name': meta.get('tenant_name', ''),
        'target_tenant_id': tenant.pk,
        'inserted_rows': inserted,
        'wiped': wipe_first,
    }


def export_tenant_sql_response_bytes(tenant) -> Tuple[str, bytes]:
    """Return (filename, utf-8 bytes) for download."""
    name = backup_filename(tenant)
    content = export_tenant_sql(tenant)
    return name, content.encode('utf-8')
