from django import forms

from .models import Account, AppSetting, CompanySetting, Customer, FixedAsset, Product, Supplier, WithholdingTaxCertificate


class AccountForm(forms.ModelForm):
    class Meta:
        model = Account
        fields = ['code', 'name', 'type', 'normal']


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['name', 'tax_id', 'branch_code', 'address', 'phone', 'credit_days']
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
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'credit_days': forms.NumberInput(attrs={'class': 'form-control'}),
        }

    def clean_tax_id(self):
        from .tax_compliance import soft_validate_thai_tax_id
        digits, err = soft_validate_thai_tax_id(self.cleaned_data.get('tax_id'))
        if err:
            raise forms.ValidationError(err)
        return digits

    def clean_branch_code(self):
        from .tax_compliance import normalize_branch_code
        return normalize_branch_code(self.cleaned_data.get('branch_code'))


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ['name', 'tax_id', 'branch_code', 'address', 'phone', 'credit_days']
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
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เบอร์โทร'}),
            'credit_days': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'เครดิต (วัน)'}),
        }

    def clean_tax_id(self):
        from .tax_compliance import soft_validate_thai_tax_id
        digits, err = soft_validate_thai_tax_id(self.cleaned_data.get('tax_id'))
        if err:
            raise forms.ValidationError(err)
        return digits

    def clean_branch_code(self):
        from .tax_compliance import normalize_branch_code
        return normalize_branch_code(self.cleaned_data.get('branch_code'))


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['code', 'name', 'product_type', 'unit', 'cost', 'price', 'min_qty', 'description', 'storage_location', 'barcode', 'image']
        widgets = {
            'code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น P001'}),
            'product_type': forms.Select(attrs={'class': 'form-select'}),
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อสินค้า'}),
            'unit': forms.Select(attrs={'class': 'form-select'}),
            'cost': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'min_qty': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'รายละเอียดสินค้า (ถ้ามี)'}),
            'storage_location': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เช่น ชั้น A-2'}),
            'barcode': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'รหัส Barcode'}),
            'image': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        }

    def __init__(self, *args, unit_choices=None, **kwargs):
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

    jdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}))
    cash_account = forms.ModelChoiceField(queryset=Account.objects.none(), widget=forms.Select(attrs={'class': 'form-select'}))
    entry_side = forms.ChoiceField(choices=ENTRY_SIDES, widget=forms.Select(attrs={'class': 'form-select'}))
    offset_account = forms.ModelChoiceField(queryset=Account.objects.none(), widget=forms.Select(attrs={'class': 'form-select'}))
    amount = forms.DecimalField(min_value=0.01, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': '0.00'}))
    description = forms.CharField(max_length=255, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'คำอธิบายรายการ'}))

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
    note = forms.CharField(required=False)


class PaymentForm(forms.Form):
    purchase_id = forms.IntegerField(widget=forms.HiddenInput())
    pdate = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    method = forms.ChoiceField(choices=[('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค')])
    amount = forms.DecimalField(min_value=0.01, decimal_places=2)
    note = forms.CharField(required=False)


class WithholdingTaxCertificateForm(forms.ModelForm):
    class Meta:
        model = WithholdingTaxCertificate
        fields = ['form_type', 'certificate_date', 'payment_date', 'income_type', 'income_description',
                  'tax_rate', 'gross_amount', 'withheld_amount',
                  'payer_name', 'payer_tax_id', 'payer_branch_code', 'payer_address',
                  'payee_name', 'payee_tax_id', 'payee_branch_code', 'payee_address',
                  'payer_condition', 'note', 'show_signature', 'show_stamp']
        widgets = {
            'certificate_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d'),
            'payment_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d'),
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


class CompanySettingForm(forms.ModelForm):
    class Meta:
        model = CompanySetting
        fields = [
            'company_name', 'company_name_en', 'address', 'address_en', 'tax_id', 'branch_code', 'is_vat_registered',
            'phone', 'email', 'line_id',
            'logo', 'logo_height', 'signature_image', 'stamp_image',
            'show_signature_on_docs', 'show_stamp_on_docs',
            'vat_rate', 'social_security_rate', 'social_security_max',
            'theme_preset', 'sidebar_color', 'sidebar_text_color', 'screen_background_color',
            'panel_background_color', 'primary_color', 'table_header_color', 'accent_color',
            'ai_advisor_icon',
            'delivery_note_color', 'billing_note_color', 'tax_invoice_color', 'receipt_color', 'customer_deposit_color',
            'job_costing_link_gl',
            'quotation_numbering_mode', 'invoice_numbering_mode', 'receipt_numbering_mode',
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
            'line_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '@lineid'}),
            'logo': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'logo_height': forms.NumberInput(attrs={
                'class': 'form-control', 'min': '24', 'max': '200', 'step': '1',
            }),
            'signature_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'stamp_image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'show_signature_on_docs': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'show_stamp_on_docs': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'vat_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'social_security_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'social_security_max': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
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
            'job_costing_link_gl': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'quotation_numbering_mode': forms.Select(attrs={'class': 'form-select'}),
            'invoice_numbering_mode': forms.Select(attrs={'class': 'form-select'}),
            'receipt_numbering_mode': forms.Select(attrs={'class': 'form-select'}),
        }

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

    def clean_branch_code(self):
        from .tax_compliance import normalize_branch_code
        return normalize_branch_code(self.cleaned_data.get('branch_code'))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('is_vat_registered') and not cleaned.get('tax_id'):
            self.add_error('tax_id', 'เมื่อจดทะเบียน VAT ต้องระบุเลขประจำตัวผู้เสียภาษี 13 หลัก')
        return cleaned


class AppSettingForm(forms.ModelForm):
    class Meta:
        model = AppSetting
        fields = [
            'app_title', 'app_title_en', 'app_subtitle', 'app_subtitle_en', 'notify_email',
            'billing_company_name', 'billing_address', 'billing_tax_id',
            'promptpay_id', 'promptpay_account_name',
            'contact_phone', 'contact_email', 'contact_website', 'contact_line', 'contact_hours',
            'rd_software_notice',
        ]
        widgets = {
            'app_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อแอปพลิเคชัน (ภาษาไทย)'}),
            'app_title_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'App Title (English)'}),
            'app_subtitle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'คำอธิบายสั้น (ภาษาไทย)'}),
            'app_subtitle_en': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'App Subtitle (English)'}),
            'notify_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'admin@example.com'}),
            'billing_company_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อบริษัทผู้รับชำระ'}),
            'billing_address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'ที่อยู่บริษัท'}),
            'billing_tax_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'เลขประจำตัวผู้เสียภาษี 13 หลัก'}),
            'promptpay_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '0xxxxxxxxx หรือเลขภาษี 13 หลัก'}),
            'promptpay_account_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ชื่อบัญชี PromptPay'}),
            'contact_phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '02-XXX-XXXX / 08X-XXX-XXXX'}),
            'contact_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'contact@example.com'}),
            'contact_website': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://'}),
            'contact_line': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '@lineid'}),
            'contact_hours': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'จันทร์–ศุกร์ 09:00–18:00 น.'}),
            'rd_software_notice': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'ข้อความรับรองซอฟต์แวร์ตามมาตรฐานกรมสรรพากร (แสดงท้ายหน้า Home)',
            }),
        }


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
