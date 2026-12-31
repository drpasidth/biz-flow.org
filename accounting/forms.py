from django import forms

from .models import Account, AppSetting, CompanySetting, Customer, EcommerceSetting, FixedAsset, Product, Supplier, WithholdingTaxCertificate


class AccountForm(forms.ModelForm):
    class Meta:
        model = Account
        fields = ['code', 'name', 'type', 'normal']


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = [
            'name', 'tax_id', 'branch_code', 'address', 'contact_name', 'phone', 'credit_days',
            'email', 'line_id', 'bank_name', 'bank_account_name',
            'bank_account_number', 'bank_account_type',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'tax_id': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'เลขประจำตัวผู้เสียภาษี 13 หลัก',
                'inputmode': 'numeric',
                'maxlength': '20',
            }),
            'branch_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '00000 = สำนักงานใหญ่',
                'maxlength': '5',
            }),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'contact_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'ชื่อผู้ติดต่อ',
            }),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'credit_days': forms.NumberInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'name@example.com'}),
            'line_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Line ID'}),
            'bank_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น กสิกรไทย'}),
            'bank_account_name': forms.TextInput(attrs={'class': 'form-control'}),
            'bank_account_number': forms.TextInput(attrs={'class': 'form-control'}),
            'bank_account_type': forms.Select(attrs={'class': 'form-select'}),
        }

    def clean_tax_id(self):
        from .tax_compliance import soft_validate_thai_tax_id
        digits, err = soft_validate_thai_tax_id(self.cleaned_data.get('tax_id'))
        if err:
            raise forms.ValidationError(err)
        return digits

    def clean_branch_code(self):
        from .tax_compliance import resolve_contact_branch_code
        return resolve_contact_branch_code(
            self.data.get('branch_kind', ''),
            self.cleaned_data.get('branch_code') or self.data.get('branch_code') or '',
        )


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = [
            'name', 'tax_id', 'branch_code', 'address', 'contact_name', 'phone', 'credit_days',
            'email', 'line_id', 'bank_name', 'bank_account_name',
            'bank_account_number', 'bank_account_type',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อผู้จำหน่าย'}),
            'tax_id': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'เลขประจำตัวผู้เสียภาษี 13 หลัก',
                'inputmode': 'numeric',
                'maxlength': '20',
            }),
            'branch_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '00000 = สำนักงานใหญ่',
                'maxlength': '5',
            }),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'ที่อยู่'}),
            'contact_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'ชื่อผู้ติดต่อ',
            }),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เบอร์โทร'}),
            'credit_days': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'เครดิต (วัน)'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'name@example.com'}),
            'line_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Line ID'}),
            'bank_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น กสิกรไทย'}),
            'bank_account_name': forms.TextInput(attrs={'class': 'form-control'}),
            'bank_account_number': forms.TextInput(attrs={'class': 'form-control'}),
            'bank_account_type': forms.Select(attrs={'class': 'form-select'}),
        }

    def clean_tax_id(self):
        from .tax_compliance import soft_validate_thai_tax_id
        digits, err = soft_validate_thai_tax_id(self.cleaned_data.get('tax_id'))
        if err:
            raise forms.ValidationError(err)
        return digits

    def clean_branch_code(self):
        from .tax_compliance import resolve_contact_branch_code
        return resolve_contact_branch_code(
            self.data.get('branch_kind', ''),
            self.cleaned_data.get('branch_code') or self.data.get('branch_code') or '',
        )


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            'code', 'name', 'product_type', 'unit', 'cost', 'price', 'promo_price',
            'min_qty', 'description', 'specs', 'storage_location', 'barcode',
            'online_visible', 'image',
        ]
        widgets = {
            'code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น P001'}),
            'product_type': forms.Select(attrs={'class': 'form-select'}),
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อสินค้า'}),
            'unit': forms.Select(attrs={'class': 'form-select'}),
            'cost': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'promo_price': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'min_qty': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'รายละเอียดสินค้า (ถ้ามี)'}),
            'specs': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'สเป็กสินค้า เช่น วัสดุ/ขนาด/น้ำหนัก'}),
            'storage_location': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น ชั้น A-2'}),
            'barcode': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'รหัส Barcode'}),
            'online_visible': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'image': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        }

    def __init__(self, *args, unit_choices=None, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        names = list(unit_choices or [])
        if not names:
            from .models import DEFAULT_PRODUCT_UNITS
            names = list(DEFAULT_PRODUCT_UNITS)
        current = None
        if self.is_bound:
            current = self.data.get(self.add_prefix('unit'))
        elif self.instance and getattr(self.instance, 'pk', None):
            current = self.instance.unit
        elif self.initial.get('unit'):
            current = self.initial.get('unit')
        if current and current not in names:
            names = [current] + names
        self.fields['unit'] = forms.ChoiceField(
            choices=[(name, name) for name in names],
            widget=forms.Select(attrs={'class': 'form-select'}),
            initial=current or (names[0] if names else 'ชิ้น'),
        )
        if tenant is not None:
            from .models import EcommerceProductCategory, Product
            if any(f.name == 'ecommerce_category' for f in Product._meta.get_fields()):
                self.fields['ecommerce_category'] = forms.ModelChoiceField(
                    queryset=EcommerceProductCategory.objects.filter(
                        tenant=tenant, is_active=True,
                    ).order_by('sort_order', 'name', 'id'),
                    required=False,
                    empty_label='-- ไม่ระบุ --',
                    label='หมวด',
                    widget=forms.Select(attrs={'class': 'form-select'}),
                )


class StockAdjustmentForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.none())
    move_type = forms.ChoiceField(choices=[('in', 'รับสินค้า (Stock In)'), ('out', 'จ่ายสินค้า (Stock Out)')])
    qty = forms.DecimalField(min_value=0.01, decimal_places=2)
    cost = forms.DecimalField(min_value=0, decimal_places=2)
    note = forms.CharField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['product'].queryset = Product.objects.filter(is_active=True).order_by('code')


class JournalHeaderForm(forms.Form):
    jdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    description = forms.CharField(max_length=255)


class QuickCashEntryForm(forms.Form):
    ENTRY_SIDES = [
        ('debit', 'เดบิต'),
        ('credit', 'เครดิต'),
    ]
    VAT_TYPES = [
        ('exclusive', 'แยก VAT (ยอดที่กรอกยังไม่รวม VAT)'),
        ('inclusive', 'รวม VAT (ยอดที่กรอกรวม VAT แล้ว)'),
    ]
    WHT_RATE_CHOICES = [
        ('', '-- เลือกอัตรา --'),
        ('1', '1%'),
        ('2', '2%'),
        ('3', '3% (บริการ/ค่าจ้างทั่วไป)'),
        ('5', '5% (ค่าเช่า)'),
        ('15', '15%'),
        ('custom', 'กำหนดอัตราเอง (%)'),
        ('amount', 'กำหนดจำนวนเงินเอง (บาท)'),
    ]

    jdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}))
    cash_account = forms.ModelChoiceField(queryset=Account.objects.none(), widget=forms.Select(attrs={'class': 'form-select'}))
    entry_side = forms.ChoiceField(choices=ENTRY_SIDES, widget=forms.Select(attrs={'class': 'form-select'}))
    offset_account = forms.ModelChoiceField(queryset=Account.objects.none(), widget=forms.Select(attrs={'class': 'form-select'}))
    amount = forms.DecimalField(min_value=0.01, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': '0.00'}))
    description = forms.CharField(max_length=255, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'คำอธิบายรายการ'}))
    use_vat = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))
    vat_type = forms.ChoiceField(choices=VAT_TYPES, required=False, initial='exclusive', widget=forms.Select(attrs={'class': 'form-select'}))
    vat_account = forms.ModelChoiceField(
        queryset=Account.objects.none(), required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    use_wht = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))
    wht_rate_choice = forms.ChoiceField(choices=WHT_RATE_CHOICES, required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    wht_rate = forms.DecimalField(
        required=False, min_value=0, decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': 'เช่น 3'}),
    )
    wht_amount = forms.DecimalField(
        required=False, min_value=0, decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': '0.00'}),
    )
    wht_account = forms.ModelChoiceField(
        queryset=Account.objects.none(), required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, **kwargs):
        tenant = kwargs.pop('tenant', None)
        super().__init__(*args, **kwargs)
        active_accounts = Account.objects.filter(is_active=True).order_by('code')
        if tenant is not None:
            active_accounts = active_accounts.filter(tenant=tenant)
        parent_codes = active_accounts.exclude(parent='').values_list('parent', flat=True).distinct()
        active_accounts = active_accounts.exclude(code__in=parent_codes)
        self.fields['cash_account'].queryset = active_accounts
        self.fields['offset_account'].queryset = active_accounts
        for field_name in ('vat_account', 'wht_account'):
            self.fields[field_name].queryset = active_accounts
            self.fields[field_name].empty_label = '-- เลือกบัญชี --'

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('use_vat') and not cleaned.get('vat_account'):
            self.add_error('vat_account', 'กรุณาเลือกบัญชีภาษีมูลค่าเพิ่ม')
        if cleaned.get('use_wht'):
            if not cleaned.get('wht_account'):
                self.add_error('wht_account', 'กรุณาเลือกบัญชีหัก ณ ที่จ่าย')
            choice = (cleaned.get('wht_rate_choice') or '').strip()
            if not choice:
                self.add_error('wht_rate_choice', 'กรุณาเลือกอัตราหัก ณ ที่จ่าย')
            elif choice == 'custom' and not cleaned.get('wht_rate'):
                self.add_error('wht_rate', 'กรุณาระบุอัตราหัก ณ ที่จ่าย')
            elif choice == 'amount' and cleaned.get('wht_amount') is None:
                self.add_error('wht_amount', 'กรุณาระบุจำนวนเงินหัก ณ ที่จ่าย')
        return cleaned


class ReceiptForm(forms.Form):
    invoice_id = forms.IntegerField(widget=forms.HiddenInput())
    rdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    method = forms.ChoiceField(choices=[('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค'), ('บัตรเครดิต', 'บัตรเครดิต')])
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    withholding_tax = forms.DecimalField(min_value=0, decimal_places=2, required=False, initial=0)
    other_fees = forms.DecimalField(min_value=0, decimal_places=2, required=False, initial=0)
    note = forms.CharField(required=False)


class RefundCustomerDepositForm(forms.Form):
    deposit_id = forms.IntegerField(widget=forms.HiddenInput())
    rdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    method = forms.ChoiceField(choices=[('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค'), ('บัตรเครดิต', 'บัตรเครดิต')])
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    note = forms.CharField(required=False)


class CancelCustomerDepositForm(forms.Form):
    deposit_id = forms.IntegerField(widget=forms.HiddenInput())
    cdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    note = forms.CharField(required=False)


class VendorDepositForm(forms.Form):
    supplier_id = forms.IntegerField()
    ddate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    method = forms.ChoiceField(choices=[('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค'), ('บัตรเครดิต', 'บัตรเครดิต')])
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    note = forms.CharField(required=False)


class ApplyVendorDepositForm(forms.Form):
    deposit_id = forms.IntegerField(widget=forms.HiddenInput())
    purchase_id = forms.IntegerField(widget=forms.HiddenInput())
    adate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    note = forms.CharField(required=False)


class RefundVendorDepositForm(forms.Form):
    deposit_id = forms.IntegerField(widget=forms.HiddenInput())
    rdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    method = forms.ChoiceField(choices=[('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค'), ('บัตรเครดิต', 'บัตรเครดิต')])
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    note = forms.CharField(required=False)


class CancelVendorDepositForm(forms.Form):
    deposit_id = forms.IntegerField(widget=forms.HiddenInput())
    cdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    note = forms.CharField(required=False)


class ApplyCustomerDepositForm(forms.Form):
    deposit_id = forms.IntegerField(widget=forms.HiddenInput())
    invoice_id = forms.IntegerField(widget=forms.HiddenInput())
    adate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    note = forms.CharField(required=False)


class CustomerDepositForm(forms.Form):
    customer_id = forms.IntegerField()
    ddate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    method = forms.ChoiceField(choices=[('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค'), ('บัตรเครดิต', 'บัตรเครดิต')])
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    document_title = forms.CharField(
        required=False,
        max_length=120,
        initial='ใบรับเงินมัดจำ',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'เช่น ใบรับเงินมัดจำ, ใบรับเงินค้ำประกันสัญญาจ้าง',
            'list': 'customerDepositTitleSuggestions',
        }),
    )
    description = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'เช่น รับเงินมัดจำค้ำประกันสัญญาจ้าง สัญญาเลขที่ ...',
        }),
    )
    note = forms.CharField(required=False)


class PaymentForm(forms.Form):
    purchase_id = forms.IntegerField(widget=forms.HiddenInput())
    pdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    method = forms.ChoiceField(choices=[('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค')])
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    note = forms.CharField(required=False)


class WithholdingTaxCertificateForm(forms.ModelForm):
    def __init__(self, *args, tenant=None, **kwargs):
        self.tenant = tenant
        super().__init__(*args, **kwargs)
        if self.instance and getattr(self.instance, 'tenant_id', None) and not self.tenant:
            self.tenant = self.instance.tenant
        # Allow blank; clean() fills mm-xxx automatically
        self.fields['certificate_no'].required = False
        self.fields['attachment_seq_no'].required = False
        self.fields['form_type'].widget.attrs.update({'class': 'form-select'})
        if not self.instance or not self.instance.pk:
            self.fields['form_type'].initial = self.fields['form_type'].initial or 'pnd3'
        labels = {
            'form_type': 'แบบฟอร์ม',
            'certificate_date': 'วันที่หนังสือรับรอง',
            'payment_date': 'วันที่จ่ายเงิน',
            'certificate_no': 'เลขที่หนังสือรับรอง',
            'attachment_seq_no': 'ลำดับที่ในใบแนบ',
            'income_type': 'ประเภทเงินได้',
            'income_description': 'ระบุประเภทเงินได้อื่น ๆ',
            'tax_rate': 'อัตราภาษี (%)',
            'gross_amount': 'จำนวนเงินที่จ่าย',
            'withheld_amount': 'ภาษีที่หักและนำส่ง',
            'payer_name': 'ผู้จ่ายเงิน',
            'payer_tax_id': 'เลขประจำตัวผู้เสียภาษีผู้จ่าย',
            'payer_branch_code': 'รหัสสาขาผู้จ่าย',
            'payer_address': 'ที่อยู่ผู้จ่าย',
            'payee_name': 'ผู้ถูกหักภาษี ณ ที่จ่าย',
            'payee_tax_id': 'เลขประจำตัวผู้เสียภาษีผู้ถูกหัก',
            'payee_branch_code': 'รหัสสาขาผู้ถูกหัก',
            'payee_address': 'ที่อยู่ผู้ถูกหัก',
            'payer_condition': 'เงื่อนไขการออกหนังสือรับรอง',
            'note': 'หมายเหตุ',
            'show_signature': 'ลงลายเซ็นอิเล็กทรอนิกส์',
            'show_stamp': 'ประทับตรายางบริษัท',
        }
        for name, label in labels.items():
            if name in self.fields:
                self.fields[name].label = label

    class Meta:
        model = WithholdingTaxCertificate
        fields = [
            'form_type', 'certificate_date', 'payment_date', 'certificate_no', 'attachment_seq_no',
            'income_type', 'income_description',
            'tax_rate', 'gross_amount', 'withheld_amount',
            'payer_name', 'payer_tax_id', 'payer_branch_code', 'payer_address',
            'payee_name', 'payee_tax_id', 'payee_branch_code', 'payee_address',
            'payer_condition', 'note', 'show_signature', 'show_stamp',
        ]
        widgets = {
            'certificate_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d'),
            'payment_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d'),
            'certificate_no': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'เช่น 07-001 (เว้นว่าง = ออกอัตโนมัติ)',
                'autocomplete': 'off',
            }),
            'attachment_seq_no': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'เช่น 1 (เว้นว่างได้)',
                'autocomplete': 'off',
                'inputmode': 'numeric',
            }),
            'income_type': forms.Select(attrs={'class': 'form-select', 'id': 'id_income_type'}),
            'income_description': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ระบุประเภทเงินได้อื่น ๆ'}),
            'tax_rate': forms.NumberInput(attrs={'step': '0.01', 'class': 'form-control'}),
            'gross_amount': forms.NumberInput(attrs={'step': '0.01', 'class': 'form-control'}),
            'withheld_amount': forms.NumberInput(attrs={'step': '0.01', 'class': 'form-control'}),
            'payer_name': forms.TextInput(attrs={'class': 'form-control'}),
            'payer_tax_id': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '13 หลัก', 'inputmode': 'numeric', 'maxlength': '20',
            }),
            'payer_branch_code': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '00000', 'maxlength': '6',
            }),
            'payer_address': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'payee_name': forms.TextInput(attrs={'class': 'form-control'}),
            'payee_tax_id': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '13 หลัก', 'inputmode': 'numeric', 'maxlength': '20',
            }),
            'payee_branch_code': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '00000', 'maxlength': '6',
            }),
            'payee_address': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'payer_condition': forms.RadioSelect(attrs={'class': 'form-check-input'}),
            'note': forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}),
            'show_signature': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'show_stamp': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_certificate_no(self):
        from .services import normalize_wht_certificate_no
        return normalize_wht_certificate_no(self.cleaned_data.get('certificate_no'))

    def clean_attachment_seq_no(self):
        return (self.cleaned_data.get('attachment_seq_no') or '').strip()

    def clean(self):
        cleaned = super().clean()
        from .services import next_wht_certificate_no, wht_certificate_no_is_unique

        cert_date = cleaned.get('certificate_date')
        cert_no = (cleaned.get('certificate_no') or '').strip()
        if not cert_no and cert_date and self.tenant:
            cert_no = next_wht_certificate_no(self.tenant, cert_date)
            cleaned['certificate_no'] = cert_no
        if cert_no and cert_date and self.tenant:
            exclude_pk = self.instance.pk if self.instance and self.instance.pk else None
            if not wht_certificate_no_is_unique(self.tenant, cert_no, cert_date, exclude_pk=exclude_pk):
                self.add_error(
                    'certificate_no',
                    f'เลขที่ {cert_no} ถูกใช้แล้วในเดือน {cert_date.month:02d}/{cert_date.year}',
                )

        income_type = cleaned.get('income_type') or ''
        income_description = (cleaned.get('income_description') or '').strip()
        from .models import is_wht_income_type_other, normalize_wht_income_type
        cleaned['income_type'] = normalize_wht_income_type(income_type)
        if is_wht_income_type_other(cleaned['income_type']) and not income_description:
            self.add_error('income_description', 'กรุณาระบุประเภทเงินได้ เมื่อเลือก "อื่น ๆ (ระบุ)"')

        gross = cleaned.get('gross_amount')
        withheld = cleaned.get('withheld_amount')
        if gross is not None and gross < 0:
            self.add_error('gross_amount', 'จำนวนเงินที่จ่ายต้องไม่ติดลบ')
        if withheld is not None and withheld < 0:
            self.add_error('withheld_amount', 'ภาษีที่หักต้องไม่ติดลบ')
        if gross is not None and withheld is not None and withheld > gross:
            self.add_error('withheld_amount', 'ภาษีที่หักต้องไม่เกินจำนวนเงินที่จ่าย')

        return cleaned

    def clean_payer_tax_id(self):
        from .tax_compliance import soft_validate_thai_tax_id
        digits, err = soft_validate_thai_tax_id(self.cleaned_data.get('payer_tax_id'))
        if err:
            raise forms.ValidationError(err)
        return digits

    def clean_payee_tax_id(self):
        from .tax_compliance import soft_validate_thai_tax_id
        digits, err = soft_validate_thai_tax_id(self.cleaned_data.get('payee_tax_id'))
        if err:
            raise forms.ValidationError(err)
        return digits

    def clean_payer_branch_code(self):
        from .tax_compliance import normalize_branch_code
        return normalize_branch_code(self.cleaned_data.get('payer_branch_code'), length=5)

    def clean_payee_branch_code(self):
        from .tax_compliance import normalize_branch_code
        return normalize_branch_code(self.cleaned_data.get('payee_branch_code'), length=5)

    def error_summary(self):
        """Human-readable list of validation reasons for UI alerts."""
        items = []
        for err in self.non_field_errors():
            items.append(str(err))
        for name, errors in self.errors.items():
            if name == '__all__':
                continue
            label = self.fields[name].label if name in self.fields else name
            for err in errors:
                items.append(f'{label}: {err}')
        return items


class CompanySettingForm(forms.ModelForm):
    smtp_password = forms.CharField(
        required=False,
        label='SMTP App Password',
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'เว้นว่างถ้าไม่ต้องการเปลี่ยน',
            'autocomplete': 'new-password',
        }),
        help_text='App Password จาก Google Account (ไม่ใช่รหัสผ่านปกติ) — เว้นว่างเพื่อคงค่าเดิม',
    )

    class Meta:
        model = CompanySetting
        fields = [
            'company_name', 'company_name_en', 'address', 'address_en', 'tax_id', 'branch_code', 'is_vat_registered',
            'phone', 'email',
            'smtp_host', 'smtp_port', 'smtp_use_tls', 'smtp_use_ssl',
            'smtp_username', 'smtp_password', 'smtp_from_email',
            'line_id',
            'logo', 'logo_height', 'doc_font_size', 'signature_image', 'stamp_image',
            'show_signature_on_docs', 'show_stamp_on_docs',
            'vat_rate', 'social_security_rate', 'social_security_max',
            'base_currency',
            'theme_preset', 'sidebar_color', 'sidebar_text_color', 'screen_background_color',
            'panel_background_color', 'primary_color', 'table_header_color', 'accent_color',
            'ai_advisor_icon',
            'delivery_note_color', 'billing_note_color', 'tax_invoice_color', 'receipt_color',
            'customer_deposit_color', 'payment_voucher_color', 'receipt_voucher_color', 'vendor_deposit_color',
            'pos_print_font_color', 'pos_print_font_size',
            'job_costing_link_gl',
            'virtual_journal_enabled',
            'date_display_format',
            'quotation_numbering_mode', 'invoice_numbering_mode', 'receipt_numbering_mode',
            'delivery_note_numbering_mode',
            'quotation_number_prefix', 'invoice_number_prefix', 'receipt_number_prefix',
            'delivery_note_number_prefix',
            'quotation_number_format', 'invoice_number_format', 'receipt_number_format',
            'delivery_note_number_format',
            'quotation_number_digits', 'invoice_number_digits', 'receipt_number_digits',
            'delivery_note_number_digits',
        ]
        widgets = {
            'company_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อบริษัท / ร้านค้า (ภาษาไทย)'}),
            'company_name_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Company Name (English)'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'ที่อยู่ (ภาษาไทย)'}),
            'address_en': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Address (English)'}),
            'tax_id': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'เลขประจำตัวผู้เสียภาษี 13 หลัก',
                'inputmode': 'numeric',
                'maxlength': '20',
            }),
            'branch_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '00000 = สำนักงานใหญ่',
                'maxlength': '5',
            }),
            'is_vat_registered': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '0XX-XXX-XXXX'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'email@company.com'}),
            'smtp_host': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'smtp.gmail.com'}),
            'smtp_port': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 65535}),
            'smtp_use_tls': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'smtp_use_ssl': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'smtp_username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'you@gmail.com', 'autocomplete': 'username'}),
            'smtp_from_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'optional from@company.com'}),
            'line_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '@lineid'}),
            'logo': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'logo_height': forms.NumberInput(attrs={
                'class': 'form-control', 'min': '24', 'max': '200', 'step': '1',
            }),
            'doc_font_size': forms.NumberInput(attrs={
                'class': 'form-control', 'min': '8', 'max': '24', 'step': '1',
            }),
            'signature_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'stamp_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'show_signature_on_docs': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'show_stamp_on_docs': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'vat_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'social_security_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'social_security_max': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'base_currency': forms.Select(attrs={'class': 'form-select'}),
            'theme_preset': forms.Select(attrs={'class': 'form-select'}),
            'sidebar_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100 theme-color-input'}),
            'sidebar_text_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100 theme-color-input'}),
            'screen_background_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100 theme-color-input'}),
            'panel_background_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100 theme-color-input'}),
            'primary_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100 theme-color-input'}),
            'table_header_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100 theme-color-input'}),
            'accent_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100 theme-color-input'}),
            'ai_advisor_icon': forms.Select(attrs={'class': 'form-select'}),
            'delivery_note_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'billing_note_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'tax_invoice_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'receipt_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'customer_deposit_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'payment_voucher_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'receipt_voucher_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'vendor_deposit_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'pos_print_font_color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color w-100'}),
            'pos_print_font_size': forms.NumberInput(attrs={
                'class': 'form-control', 'min': '10', 'max': '20', 'step': '1',
            }),
            'job_costing_link_gl': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'virtual_journal_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'date_display_format': forms.Select(attrs={'class': 'form-select'}),
            'quotation_numbering_mode': forms.Select(attrs={'class': 'form-select'}),
            'invoice_numbering_mode': forms.Select(attrs={'class': 'form-select'}),
            'receipt_numbering_mode': forms.Select(attrs={'class': 'form-select'}),
            'delivery_note_numbering_mode': forms.Select(attrs={'class': 'form-select'}),
            'quotation_number_prefix': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'QT', 'maxlength': '20'}),
            'invoice_number_prefix': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'INV', 'maxlength': '20'}),
            'receipt_number_prefix': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'REC', 'maxlength': '20'}),
            'delivery_note_number_prefix': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'DN', 'maxlength': '20'}),
            'quotation_number_format': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '{PREFIX}{SEQ}', 'maxlength': '60'}),
            'invoice_number_format': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '{PREFIX}{SEQ}', 'maxlength': '60'}),
            'receipt_number_format': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '{PREFIX}{SEQ}', 'maxlength': '60'}),
            'delivery_note_number_format': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '{PREFIX}{SEQ}', 'maxlength': '60'}),
            'quotation_number_digits': forms.Select(attrs={'class': 'form-select'}),
            'invoice_number_digits': forms.Select(attrs={'class': 'form-select'}),
            'receipt_number_digits': forms.Select(attrs={'class': 'form-select'}),
            'delivery_note_number_digits': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Never prefill password into the form field
        self.fields['smtp_password'].initial = ''
        try:
            from .currency_fx import ensure_default_currencies
            from .models import Currency
            ensure_default_currencies()
            self.fields['base_currency'].queryset = Currency.objects.filter(is_active=True).order_by('code')
            self.fields['base_currency'].required = False
            self.fields['base_currency'].empty_label = 'THB (ค่าเริ่มต้น)'
        except Exception:
            pass

    def clean_smtp_password(self):
        password = (self.cleaned_data.get('smtp_password') or '').strip()
        if password:
            return password
        return ''

    def clean(self):
        cleaned = super().clean()
        use_tls = cleaned.get('smtp_use_tls')
        use_ssl = cleaned.get('smtp_use_ssl')
        if use_tls and use_ssl:
            raise forms.ValidationError('เลือกได้เพียง TLS หรือ SSL อย่างใดอย่างหนึ่ง')
        username = (cleaned.get('smtp_username') or '').strip()
        password = (cleaned.get('smtp_password') or '').strip()
        # Do not block company-settings save when SMTP username is set but password
        # is blank — keep existing secret in save(); new SMTP still needs a password later.
        if password and not username:
            self.add_error('smtp_username', 'กรุณาระบุ SMTP Username')
        if cleaned.get('is_vat_registered') and not cleaned.get('tax_id'):
            self.add_error('tax_id', 'เมื่อจดทะเบียน VAT ต้องระบุเลขประจำตัวผู้เสียภาษี 13 หลัก')
        return cleaned

    def clean_tax_id(self):
        from .tax_compliance import soft_validate_thai_tax_id
        digits, err = soft_validate_thai_tax_id(self.cleaned_data.get('tax_id'))
        if err:
            raise forms.ValidationError(err)
        return digits

    def clean_logo_height(self):
        value = self.cleaned_data.get('logo_height') or 72
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = 72
        return max(24, min(200, value))

    def clean_doc_font_size(self):
        value = self.cleaned_data.get('doc_font_size') or 16
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = 16
        return max(8, min(24, value))

    def clean_pos_print_font_size(self):
        value = self.cleaned_data.get('pos_print_font_size') or 13
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = 13
        return max(10, min(20, value))

    def clean_pos_print_font_color(self):
        value = (self.cleaned_data.get('pos_print_font_color') or '#000000').strip()
        if len(value) == 7 and value.startswith('#') and all(
            ch in '0123456789abcdefABCDEF' for ch in value[1:]
        ):
            return value.lower()
        return '#000000'

    def clean_branch_code(self):
        from .tax_compliance import normalize_branch_code
        return normalize_branch_code(self.cleaned_data.get('branch_code'))

    def save(self, commit=True):
        new_password = (self.cleaned_data.get('smtp_password') or '').strip()
        instance = super().save(commit=False)
        if new_password:
            instance.smtp_password = new_password
            if commit:
                instance.save()
            return instance
        if commit:
            if instance.pk:
                update_fields = [
                    f.name for f in instance._meta.concrete_fields
                    if not f.primary_key and f.name != 'smtp_password'
                ]
                instance.save(update_fields=update_fields)
            else:
                instance.smtp_password = ''
                instance.save()
        return instance


class AppSettingForm(forms.ModelForm):
    smtp_password = forms.CharField(
        required=False,
        label='SMTP App Password (ระบบ)',
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'เว้นว่างถ้าไม่ต้องการเปลี่ยน',
            'autocomplete': 'new-password',
        }),
        help_text='App Password จาก Google Account — เว้นว่างเพื่อคงค่าเดิม',
    )

    class Meta:
        model = AppSetting
        fields = [
            'app_title', 'app_title_en', 'app_subtitle', 'app_subtitle_en', 'notify_email',
            'smtp_host', 'smtp_port', 'smtp_use_tls', 'smtp_use_ssl',
            'smtp_username', 'smtp_password', 'smtp_from_email',
            'billing_company_name', 'billing_address', 'billing_tax_id',
            'package_payment_qr_mode',
            'promptpay_id', 'promptpay_account_name',
            'billing_bank_name', 'billing_bank_branch',
            'billing_bank_account_no', 'billing_bank_account_name',
            'billing_tenant', 'package_quotation_tenant',
            'contact_phone', 'contact_email', 'contact_website', 'contact_line', 'contact_facebook', 'contact_hours',
            'rd_software_notice',
            'show_rd_software_notice',
            'privacy_document', 'privacy_document_version',
            'terms_document', 'terms_document_version',
            'security_alert_emails', 'security_telegram_bot_token', 'security_telegram_chat_id',
            'security_slack_webhook_url', 'security_webhook_url',
            'security_pii_export_threshold', 'security_pii_export_window_minutes',
            'security_unusual_login_enabled', 'security_privilege_alert_enabled',
            'trial_promo_enabled', 'trial_promo_code', 'trial_promo_months',
            'ai_ocr_webhook_url',
            'ai_chat_webhook_url', 'ai_chat_coa_ingest_webhook_url', 'ai_chat_timeout_seconds',
        ]
        widgets = {
            'app_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อแอปพลิเคชัน (ภาษาไทย)'}),
            'app_title_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'App Title (English)'}),
            'app_subtitle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'คำอธิบายสั้น (ภาษาไทย)'}),
            'app_subtitle_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'App Subtitle (English)'}),
            'notify_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'admin@example.com'}),
            'smtp_host': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'smtp.gmail.com'}),
            'smtp_port': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 65535}),
            'smtp_use_tls': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'smtp_use_ssl': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'smtp_username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'you@gmail.com', 'autocomplete': 'username'}),
            'smtp_from_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'optional from@company.com'}),
            'billing_company_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อบริษัทผู้รับชำระ'}),
            'billing_address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'ที่อยู่บริษัท'}),
            'billing_tax_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เลขประจำตัวผู้เสียภาษี 13 หลัก'}),
            'package_payment_qr_mode': forms.Select(attrs={'class': 'form-select'}),
            'promptpay_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '0922648640'}),
            'promptpay_account_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อบัญชี PromptPay'}),
            'billing_bank_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น ธนาคารกสิกรไทย'}),
            'billing_bank_branch': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'สาขา (ถ้ามี)'}),
            'billing_bank_account_no': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เลขที่บัญชี'}),
            'billing_bank_account_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อบัญชีตามธนาคาร'}),
            'billing_tenant': forms.Select(attrs={'class': 'form-select'}),
            'package_quotation_tenant': forms.Select(attrs={'class': 'form-select'}),
            'contact_phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '02-XXX-XXXX / 08X-XXX-XXXX'}),
            'contact_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'contact@example.com'}),
            'contact_website': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://'}),
            'contact_line': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '@lineid'}),
            'contact_facebook': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://www.facebook.com/yourpage'}),
            'contact_hours': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'จันทร์–ศุกร์ 09:00–18:00 น.'}),
            'rd_software_notice': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'ข้อความรับรองซอฟต์แวร์ตามมาตรฐานกรมสรรพากร',
            }),
            'show_rd_software_notice': forms.RadioSelect(choices=[(True, 'Show'), (False, 'No Show')]),
            'privacy_document': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.doc,.docx,.txt,.odt,application/pdf',
            }),
            'privacy_document_version': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'เช่น 1.1', 'maxlength': '20',
            }),
            'terms_document': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.doc,.docx,.txt,.odt,application/pdf',
            }),
            'terms_document_version': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'เช่น 1.1', 'maxlength': '20',
            }),
            'security_alert_emails': forms.Textarea(attrs={
                'class': 'form-control', 'rows': 2,
                'placeholder': 'dpo@company.com, ir-team@company.com',
            }),
            'security_telegram_bot_token': forms.PasswordInput(attrs={
                'class': 'form-control', 'placeholder': 'เว้นว่างถ้าไม่เปลี่ยน', 'autocomplete': 'new-password',
            }, render_value=False),
            'security_telegram_chat_id': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'เช่น -1001234567890 หรือ 123456789',
            }),
            'security_slack_webhook_url': forms.URLInput(attrs={
                'class': 'form-control', 'placeholder': 'https://hooks.slack.com/services/...',
            }),
            'security_webhook_url': forms.URLInput(attrs={
                'class': 'form-control', 'placeholder': 'https://example.com/hooks/security',
            }),
            'security_pii_export_threshold': forms.NumberInput(attrs={
                'class': 'form-control', 'min': 1, 'step': 1,
            }),
            'security_pii_export_window_minutes': forms.NumberInput(attrs={
                'class': 'form-control', 'min': 1, 'max': 120, 'step': 1,
            }),
            'security_unusual_login_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'security_privilege_alert_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'trial_promo_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'trial_promo_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'เช่น BIZFLOW6M',
                'autocomplete': 'off',
            }),
            'trial_promo_months': forms.NumberInput(attrs={
                'class': 'form-control', 'min': 1, 'max': 36, 'step': 1,
            }),
            'ai_ocr_webhook_url': forms.URLInput(attrs={
                'class': 'form-control',
                'placeholder': 'https://n8n.example.com/webhook/invoice-ocr',
            }),
            'ai_chat_webhook_url': forms.URLInput(attrs={
                'class': 'form-control',
                'placeholder': 'https://n8n.example.com/webhook/accounting-ai-chat',
            }),
            'ai_chat_coa_ingest_webhook_url': forms.URLInput(attrs={
                'class': 'form-control',
                'placeholder': 'https://n8n.example.com/webhook/accounting-coa-ingest',
            }),
            'ai_chat_timeout_seconds': forms.NumberInput(attrs={
                'class': 'form-control', 'min': 30, 'max': 300, 'step': 1,
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['smtp_password'].initial = ''
        from .models import Tenant
        self.fields['billing_tenant'].queryset = Tenant.objects.order_by('name')
        self.fields['billing_tenant'].required = False
        self.fields['billing_tenant'].empty_label = '— เลือก Tenant ที่จะออกใบกำกับแพ็กเกจ —'
        self.fields['package_quotation_tenant'].queryset = Tenant.objects.order_by('name')
        self.fields['package_quotation_tenant'].required = False
        self.fields['package_quotation_tenant'].empty_label = '— ใช้ Tenant ออกใบกำกับ (ค่าเริ่มต้น) —'
        # Avoid blocking whole company-settings save when choice is blank in POST
        if 'package_payment_qr_mode' in self.fields:
            self.fields['package_payment_qr_mode'].required = False
        if 'security_telegram_bot_token' in self.fields:
            self.fields['security_telegram_bot_token'].required = False
            self.fields['security_telegram_bot_token'].initial = ''
        for name in (
            'security_telegram_chat_id', 'security_slack_webhook_url',
            'security_webhook_url', 'security_alert_emails', 'ai_ocr_webhook_url',
            'ai_chat_webhook_url', 'ai_chat_coa_ingest_webhook_url',
        ):
            if name in self.fields:
                self.fields[name].required = False

    def clean_smtp_password(self):
        return (self.cleaned_data.get('smtp_password') or '').strip()

    def clean_package_payment_qr_mode(self):
        from .models import AppSetting
        value = (self.cleaned_data.get('package_payment_qr_mode') or '').strip()
        if value:
            return value
        if self.instance and getattr(self.instance, 'package_payment_qr_mode', None):
            return self.instance.package_payment_qr_mode
        return AppSetting.PACKAGE_PAYMENT_QR_PROMPTPAY

    def clean_ai_ocr_webhook_url(self):
        url = (self.cleaned_data.get('ai_ocr_webhook_url') or '').strip()
        if not url:
            return ''
        if not url.lower().startswith('https://'):
            raise forms.ValidationError('URL ต้องขึ้นต้นด้วย https://')
        return url

    def _clean_https_webhook(self, field_name):
        url = (self.cleaned_data.get(field_name) or '').strip()
        if not url:
            return ''
        if not url.lower().startswith('https://'):
            raise forms.ValidationError('URL ต้องขึ้นต้นด้วย https://')
        return url

    def clean_ai_chat_webhook_url(self):
        return self._clean_https_webhook('ai_chat_webhook_url')

    def clean_ai_chat_coa_ingest_webhook_url(self):
        return self._clean_https_webhook('ai_chat_coa_ingest_webhook_url')

    def clean_ai_chat_timeout_seconds(self):
        val = self.cleaned_data.get('ai_chat_timeout_seconds')
        if val is None:
            return 120
        return max(30, min(int(val), 300))

    def _clean_legal_upload(self, field_name: str):
        upload = self.cleaned_data.get(field_name)
        if not upload or upload is False:
            return upload
        name = (getattr(upload, 'name', '') or '').lower()
        allowed = ('.pdf', '.doc', '.docx', '.txt', '.odt')
        if not any(name.endswith(ext) for ext in allowed):
            raise forms.ValidationError('รองรับเฉพาะไฟล์ PDF, Word (.doc/.docx), ODT หรือ TXT')
        max_bytes = 12 * 1024 * 1024
        size = getattr(upload, 'size', None)
        if size is not None and size > max_bytes:
            raise forms.ValidationError('ไฟล์ใหญ่เกิน 12 MB')
        return upload

    def clean_privacy_document(self):
        return self._clean_legal_upload('privacy_document')

    def clean_terms_document(self):
        return self._clean_legal_upload('terms_document')

    def clean_trial_promo_code(self):
        return (self.cleaned_data.get('trial_promo_code') or '').strip().upper()

    def clean_trial_promo_months(self):
        months = self.cleaned_data.get('trial_promo_months')
        if months is None:
            return 6
        return max(1, min(int(months), 36))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('trial_promo_enabled') and not cleaned.get('trial_promo_code'):
            self.add_error('trial_promo_code', 'กรุณาระบุรหัสโปรโมชันเมื่อเปิดใช้งาน')
        return cleaned

    def save(self, commit=True):
        new_password = (self.cleaned_data.get('smtp_password') or '').strip()
        new_tg_token = (self.cleaned_data.get('security_telegram_bot_token') or '').strip()
        instance = super().save(commit=False)
        if new_password:
            instance.smtp_password = new_password
        if new_tg_token:
            instance.security_telegram_bot_token = new_tg_token
        if not commit:
            return instance
        if not instance.pk:
            instance.save()
            return instance
        skip = set()
        if not new_password:
            skip.add('smtp_password')
        if not new_tg_token:
            skip.add('security_telegram_bot_token')
        update_fields = [
            f.name for f in instance._meta.concrete_fields
            if not f.primary_key and f.name not in skip
        ]
        instance.save(update_fields=update_fields)
        return instance


class EcommerceSettingForm(forms.ModelForm):
    """Storefront settings. Each style exposes only the inputs its layout uses."""

    # Editorial renders hero typography + 4 banner tiles + "our world"; Fresh Market does not.
    EDITORIAL_ONLY_PREFIXES = ('hero_', 'banner_', 'world_', 'newsletter_')
    FRESH_ONLY_PREFIXES = ('carousel_',)
    SOFTWARE_DROP_PREFIXES = ('carousel_', 'banner_', 'world_', 'newsletter_')

    @classmethod
    def fields_for_style(cls, style):
        if style == 'fresh_market':
            drop = cls.EDITORIAL_ONLY_PREFIXES
        elif style == 'software':
            drop = cls.SOFTWARE_DROP_PREFIXES
        else:
            drop = cls.FRESH_ONLY_PREFIXES
        return [f for f in cls.Meta.fields if not f.startswith(drop)]

    def __init__(self, *args, storefront_style=None, **kwargs):
        super().__init__(*args, **kwargs)
        style = storefront_style or getattr(self.instance, 'storefront_style', '') or 'editorial'
        self.storefront_style = style
        keep = set(self.fields_for_style(style))
        for name in list(self.fields.keys()):
            if name not in keep:
                del self.fields[name]

    class Meta:
        model = EcommerceSetting
        fields = [
            'store_name', 'store_name_en', 'logo', 'logo_height', 'brand_font', 'brand_color', 'brand_size',
            'announcement_text', 'announcement_text_en',
            'ecommerce_vat_mode', 'ecommerce_vat_rate_percent',
            'promptpay_mobile', 'promptpay_qr_image',
            'nav_items', 'nav_items_en',
            'hero_image',
            'hero_eyebrow', 'hero_eyebrow_en',
            'hero_title', 'hero_title_en', 'hero_title_font', 'hero_title_color', 'hero_title_size',
            'hero_subtitle', 'hero_subtitle_en', 'hero_subtitle_font', 'hero_subtitle_color', 'hero_subtitle_size',
            'hero_cta_label', 'hero_cta_label_en',
            'banner_1_order', 'banner_1_title', 'banner_1_title_en', 'banner_1_title_font', 'banner_1_title_color', 'banner_1_title_size',
            'banner_1_title_align', 'banner_1_title_valign', 'banner_1_image',
            'banner_2_order', 'banner_2_title', 'banner_2_title_en', 'banner_2_title_font', 'banner_2_title_color', 'banner_2_title_size',
            'banner_2_title_align', 'banner_2_title_valign', 'banner_2_image',
            'banner_3_order', 'banner_3_title', 'banner_3_title_en', 'banner_3_title_font', 'banner_3_title_color', 'banner_3_title_size',
            'banner_3_title_align', 'banner_3_title_valign', 'banner_3_image',
            'banner_4_order', 'banner_4_title', 'banner_4_title_en', 'banner_4_title_font', 'banner_4_title_color', 'banner_4_title_size',
            'banner_4_title_align', 'banner_4_title_valign', 'banner_4_image',
            'carousel_1_order', 'carousel_1_image', 'carousel_1_title', 'carousel_1_title_en',
            'carousel_1_subtitle', 'carousel_1_subtitle_en',
            'carousel_2_order', 'carousel_2_image', 'carousel_2_title', 'carousel_2_title_en',
            'carousel_2_subtitle', 'carousel_2_subtitle_en',
            'carousel_3_order', 'carousel_3_image', 'carousel_3_title', 'carousel_3_title_en',
            'carousel_3_subtitle', 'carousel_3_subtitle_en',
            'carousel_interval_ms',
            'world_title', 'world_title_en', 'world_subtitle', 'world_subtitle_en',
            'world_cta_label', 'world_cta_label_en', 'world_image',
            'service_1_order', 'service_1_title', 'service_1_title_en', 'service_1_text', 'service_1_text_en',
            'service_2_order', 'service_2_title', 'service_2_title_en', 'service_2_text', 'service_2_text_en',
            'service_3_order', 'service_3_title', 'service_3_title_en', 'service_3_text', 'service_3_text_en',
            'service_4_order', 'service_4_title', 'service_4_title_en', 'service_4_text', 'service_4_text_en',
            'about_title', 'about_title_en', 'about_title_size', 'about_text', 'about_text_en',
            'contact_text', 'contact_text_en',
            'newsletter_title', 'newsletter_title_en', 'newsletter_text', 'newsletter_text_en',
            'footer_note', 'footer_note_en', 'copyright_text', 'copyright_text_en',
        ]
        widgets = {
            'store_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อร้าน (ไทย)'}),
            'store_name_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Store name (EN)'}),
            'logo': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'logo_height': forms.NumberInput(attrs={
                'class': 'form-control', 'min': 16, 'max': 120, 'step': 1,
            }),
            'brand_font': forms.Select(attrs={'class': 'form-select'}),
            'brand_color': forms.TextInput(attrs={'class': 'form-control form-control-color', 'type': 'color'}),
            'brand_size': forms.NumberInput(attrs={'class': 'form-control', 'min': 12, 'max': 72}),
            'announcement_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'แถบประกาศ (ไทย)'}),
            'announcement_text_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Announcement (EN)'}),
            'ecommerce_vat_mode': forms.Select(attrs={'class': 'form-select'}),
            'ecommerce_vat_rate_percent': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0', 'max': '100'}),
            'promptpay_mobile': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น 0812345678'}),
            'promptpay_qr_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'nav_items': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'หน้าแรก|#\nร้านค้า|#shop'}),
            'nav_items_en': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Home|#\nShop|#shop'}),
            'carousel_1_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 9}),
            'carousel_1_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'carousel_1_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'หัวข้อสไลด์ (ไทย)'}),
            'carousel_1_title_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Slide title (EN)'}),
            'carousel_1_subtitle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'คำโปรย (ไทย)'}),
            'carousel_1_subtitle_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Slide subtitle (EN)'}),
            'carousel_2_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 9}),
            'carousel_2_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'carousel_2_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'หัวข้อสไลด์ (ไทย)'}),
            'carousel_2_title_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Slide title (EN)'}),
            'carousel_2_subtitle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'คำโปรย (ไทย)'}),
            'carousel_2_subtitle_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Slide subtitle (EN)'}),
            'carousel_3_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 9}),
            'carousel_3_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'carousel_3_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'หัวข้อสไลด์ (ไทย)'}),
            'carousel_3_title_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Slide title (EN)'}),
            'carousel_3_subtitle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'คำโปรย (ไทย)'}),
            'carousel_3_subtitle_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Slide subtitle (EN)'}),
            'carousel_interval_ms': forms.NumberInput(attrs={'class': 'form-control', 'min': 1000, 'max': 20000, 'step': 500}),
            'hero_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'hero_eyebrow': forms.TextInput(attrs={'class': 'form-control'}),
            'hero_eyebrow_en': forms.TextInput(attrs={'class': 'form-control'}),
            'hero_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'หัวข้อใหญ่ (ไทย)'}),
            'hero_title_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Hero title (EN)'}),
            'hero_title_font': forms.Select(attrs={'class': 'form-select'}),
            'hero_title_color': forms.TextInput(attrs={'class': 'form-control form-control-color', 'type': 'color'}),
            'hero_title_size': forms.NumberInput(attrs={'class': 'form-control', 'min': 12, 'max': 160}),
            'hero_subtitle': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'hero_subtitle_en': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'hero_subtitle_font': forms.Select(attrs={'class': 'form-select'}),
            'hero_subtitle_color': forms.TextInput(attrs={'class': 'form-control form-control-color', 'type': 'color'}),
            'hero_subtitle_size': forms.NumberInput(attrs={'class': 'form-control', 'min': 10, 'max': 64}),
            'hero_cta_label': forms.TextInput(attrs={'class': 'form-control'}),
            'hero_cta_label_en': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_1_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 99, 'style': 'max-width:80px;'}),
            'banner_1_title': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_1_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_1_title_font': forms.Select(attrs={'class': 'form-select'}),
            'banner_1_title_color': forms.TextInput(attrs={'class': 'form-control form-control-color', 'type': 'color'}),
            'banner_1_title_size': forms.NumberInput(attrs={'class': 'form-control', 'min': 12, 'max': 96}),
            'banner_1_title_align': forms.Select(attrs={'class': 'form-select'}),
            'banner_1_title_valign': forms.Select(attrs={'class': 'form-select'}),
            'banner_1_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'banner_2_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 99, 'style': 'max-width:80px;'}),
            'banner_2_title': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_2_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_2_title_font': forms.Select(attrs={'class': 'form-select'}),
            'banner_2_title_color': forms.TextInput(attrs={'class': 'form-control form-control-color', 'type': 'color'}),
            'banner_2_title_size': forms.NumberInput(attrs={'class': 'form-control', 'min': 12, 'max': 96}),
            'banner_2_title_align': forms.Select(attrs={'class': 'form-select'}),
            'banner_2_title_valign': forms.Select(attrs={'class': 'form-select'}),
            'banner_2_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'banner_3_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 99, 'style': 'max-width:80px;'}),
            'banner_3_title': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_3_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_3_title_font': forms.Select(attrs={'class': 'form-select'}),
            'banner_3_title_color': forms.TextInput(attrs={'class': 'form-control form-control-color', 'type': 'color'}),
            'banner_3_title_size': forms.NumberInput(attrs={'class': 'form-control', 'min': 12, 'max': 96}),
            'banner_3_title_align': forms.Select(attrs={'class': 'form-select'}),
            'banner_3_title_valign': forms.Select(attrs={'class': 'form-select'}),
            'banner_3_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'banner_4_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 99, 'style': 'max-width:80px;'}),
            'banner_4_title': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_4_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'banner_4_title_font': forms.Select(attrs={'class': 'form-select'}),
            'banner_4_title_color': forms.TextInput(attrs={'class': 'form-control form-control-color', 'type': 'color'}),
            'banner_4_title_size': forms.NumberInput(attrs={'class': 'form-control', 'min': 12, 'max': 96}),
            'banner_4_title_align': forms.Select(attrs={'class': 'form-select'}),
            'banner_4_title_valign': forms.Select(attrs={'class': 'form-select'}),
            'banner_4_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'world_title': forms.TextInput(attrs={'class': 'form-control'}),
            'world_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'world_subtitle': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'world_subtitle_en': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'world_cta_label': forms.TextInput(attrs={'class': 'form-control'}),
            'world_cta_label_en': forms.TextInput(attrs={'class': 'form-control'}),
            'world_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'service_1_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 99, 'style': 'max-width:80px;'}),
            'service_1_title': forms.TextInput(attrs={'class': 'form-control'}),
            'service_1_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'service_1_text': forms.TextInput(attrs={'class': 'form-control'}),
            'service_1_text_en': forms.TextInput(attrs={'class': 'form-control'}),
            'service_2_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 99, 'style': 'max-width:80px;'}),
            'service_2_title': forms.TextInput(attrs={'class': 'form-control'}),
            'service_2_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'service_2_text': forms.TextInput(attrs={'class': 'form-control'}),
            'service_2_text_en': forms.TextInput(attrs={'class': 'form-control'}),
            'service_3_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 99, 'style': 'max-width:80px;'}),
            'service_3_title': forms.TextInput(attrs={'class': 'form-control'}),
            'service_3_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'service_3_text': forms.TextInput(attrs={'class': 'form-control'}),
            'service_3_text_en': forms.TextInput(attrs={'class': 'form-control'}),
            'service_4_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 99, 'style': 'max-width:80px;'}),
            'service_4_title': forms.TextInput(attrs={'class': 'form-control'}),
            'service_4_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'service_4_text': forms.TextInput(attrs={'class': 'form-control'}),
            'service_4_text_en': forms.TextInput(attrs={'class': 'form-control'}),
            'about_title': forms.TextInput(attrs={'class': 'form-control'}),
            'about_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'about_title_size': forms.NumberInput(attrs={
                'class': 'form-control', 'min': 16, 'max': 96, 'step': 1,
            }),
            'about_text': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'about_text_en': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'contact_text': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'contact_text_en': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'newsletter_title': forms.TextInput(attrs={'class': 'form-control'}),
            'newsletter_title_en': forms.TextInput(attrs={'class': 'form-control'}),
            'newsletter_text': forms.TextInput(attrs={'class': 'form-control'}),
            'newsletter_text_en': forms.TextInput(attrs={'class': 'form-control'}),
            'footer_note': forms.TextInput(attrs={'class': 'form-control'}),
            'footer_note_en': forms.TextInput(attrs={'class': 'form-control'}),
            'copyright_text': forms.TextInput(attrs={'class': 'form-control'}),
            'copyright_text_en': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def clean_logo_height(self):
        value = self.cleaned_data.get('logo_height') or 36
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = 36
        return max(16, min(120, value))


class FixedAssetForm(forms.ModelForm):
    class Meta:
        model = FixedAsset
        fields = [
            'asset_code', 'name', 'category', 'purchase_date', 'purchase_price',
            'salvage_value', 'useful_life_years', 'depreciation_method', 'note',
        ]
        widgets = {
            'asset_code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น FA-0001'}),
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อสินทรัพย์'}),
            'category': forms.Select(attrs={'class': 'form-select', 'id': 'id_asset_category'}),
            'purchase_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'purchase_price': forms.NumberInput(attrs={'class': 'form-control depreciation-input', 'step': '0.01', 'min': '0'}),
            'salvage_value': forms.NumberInput(attrs={'class': 'form-control depreciation-input', 'step': '0.01', 'min': '0'}),
            'useful_life_years': forms.NumberInput(attrs={'class': 'form-control depreciation-input', 'min': '1', 'id': 'id_useful_life_years'}),
            'depreciation_method': forms.Select(attrs={'class': 'form-select'}),
            'note': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'รายละเอียดเพิ่มเติม'}),
        }
