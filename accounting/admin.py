from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User

from .models import (
    Account, AIChatQAEntry, AIChatSetting, AppVersion, ConsentRecord, Currency, Customer, CustomerDeposit, DepreciationRun, DepreciationRunLine, ETaxDocument, ExchangeRate, FixedAsset,
    Invoice, InvoiceItem, JobCost, JobOrder, JobOrderEmployee, Journal, JournalLine,
    OverheadPool, Package, Payment, Product, Purchase, PurchaseItem, QuickTutorial,
    Receipt, SecurityIncident, StockBalance, StockMove, Supplier, Tenant, TenantBackupLog,
    TenantBackupSchedule, UserProfile, UserTwoFactor,
    VendorDeposit, Warehouse,
)
from .permissions import FEATURES, FEATURE_GROUPS, invalidate_tenant_permissions


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = 'Tenant'
    fk_name = 'user'
    fields = ('tenant', 'role', 'phone', 'google_sub')


class CustomUserAdmin(UserAdmin):
    inlines = (UserProfileInline,)


admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'tenant', 'role')
    list_filter = ('role', 'tenant')
    search_fields = ('user__username', 'user__email', 'tenant__slug', 'tenant__name')


class PackageAdminForm(forms.ModelForm):
    feature_selector = forms.MultipleChoiceField(
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label='ฟีเจอร์ในแพ็กเกจ',
    )

    class Meta:
        model = Package
        fields = (
            'code', 'name', 'tagline', 'description', 'price_label', 'price_note',
            'trial_days', 'is_featured', 'is_active', 'sort_order',
            'overwrite_public_highlights', 'highlight_features', 'feature_selector',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = []
        for group_key, group_label in FEATURE_GROUPS:
            for key, label, group in FEATURES:
                if group == group_key:
                    choices.append((key, f'[{group_label}] {label}'))
        self.fields['feature_selector'].choices = choices
        if self.instance and self.instance.pk:
            self.fields['feature_selector'].initial = list(self.instance.feature_keys or [])

    def save(self, commit=True):
        instance = super().save(commit=False)
        selected = list(self.cleaned_data.get('feature_selector') or [])
        if 'dashboard' not in selected:
            selected.insert(0, 'dashboard')
        instance.feature_keys = selected
        if commit:
            instance.save()
        return instance


@admin.register(Package)
class PackageAdmin(admin.ModelAdmin):
    form = PackageAdminForm
    list_display = ('name', 'code', 'price_label', 'trial_days', 'is_featured', 'is_active', 'sort_order', 'feature_count_display')
    list_filter = ('is_active', 'is_featured', 'code')
    search_fields = ('name', 'code', 'tagline')
    ordering = ('sort_order', 'id')

    @admin.display(description='ฟีเจอร์')
    def feature_count_display(self, obj):
        return len(obj.feature_keys or [])

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        from .permissions import sync_all_package_public_highlights
        sync_all_package_public_highlights()
        for tenant in obj.tenants.all():
            invalidate_tenant_permissions(tenant)


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ('slug', 'name', 'package', 'is_active', 'trial_ends_at', 'package_started_at', 'created_at')
    list_filter = ('is_active', 'package')
    search_fields = ('slug', 'name')
    fields = ('slug', 'name', 'is_active', 'package', 'package_started_at', 'trial_ends_at', 'created_at')
    readonly_fields = ('created_at',)

    def save_model(self, request, obj, form, change):
        if 'package' in form.changed_data and obj.package_id:
            obj.apply_package(obj.package, start_trial=True)
        super().save_model(request, obj, form, change)
        invalidate_tenant_permissions(obj)


@admin.register(TenantBackupSchedule)
class TenantBackupScheduleAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'enabled', 'frequency', 'schedule_time', 'next_run_at', 'last_run_at')
    list_filter = ('enabled', 'frequency')
    search_fields = ('tenant__slug', 'tenant__name')


@admin.register(TenantBackupLog)
class TenantBackupLogAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'status', 'trigger', 'filename', 'size_bytes', 'created_at')
    list_filter = ('status', 'trigger')
    search_fields = ('tenant__slug', 'filename', 'sha256')
    readonly_fields = ('created_at', 'manifest')


admin.site.register(AppVersion)
admin.site.register(QuickTutorial)


@admin.register(AIChatSetting)
class AIChatSettingAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_enabled', 'timeout_seconds', 'updated_at')
    list_filter = ('is_enabled',)
    search_fields = ('name', 'webhook_url', 'ingest_webhook_url')
    fields = (
        'name',
        'is_enabled',
        'timeout_seconds',
        'webhook_url',
        'ingest_webhook_url',
        'system_prompt',
        'created_at',
        'updated_at',
    )
    readonly_fields = ('created_at', 'updated_at')


@admin.register(AIChatQAEntry)
class AIChatQAEntryAdmin(admin.ModelAdmin):
    list_display = ('title', 'tenant', 'created_by', 'created_at')
    list_filter = ('tenant',)
    search_fields = ('title', 'question', 'answer')
    readonly_fields = ('created_at', 'updated_at')


admin.site.register(Account)
admin.site.register(Journal)
admin.site.register(JournalLine)
admin.site.register(Customer)
admin.site.register(Supplier)
admin.site.register(Product)
admin.site.register(Warehouse)
admin.site.register(StockBalance)
admin.site.register(FixedAsset)
admin.site.register(DepreciationRun)
admin.site.register(DepreciationRunLine)
admin.site.register(Currency)
admin.site.register(ExchangeRate)
admin.site.register(ETaxDocument)
admin.site.register(StockMove)
admin.site.register(Invoice)
admin.site.register(InvoiceItem)
admin.site.register(Purchase)
admin.site.register(PurchaseItem)
admin.site.register(Receipt)
admin.site.register(Payment)
admin.site.register(CustomerDeposit)
admin.site.register(VendorDeposit)
admin.site.register(JobOrder)
admin.site.register(JobOrderEmployee)
admin.site.register(JobCost)
admin.site.register(OverheadPool)


@admin.register(UserTwoFactor)
class UserTwoFactorAdmin(admin.ModelAdmin):
    list_display = ('user', 'is_enabled', 'confirmed_at', 'updated_at')
    list_filter = ('is_enabled',)
    search_fields = ('user__username', 'user__email')
    readonly_fields = ('secret', 'confirmed_at', 'updated_at')


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    list_display = (
        'created_at', 'purpose', 'granted', 'subject_email', 'subject_name',
        'privacy_version', 'terms_version', 'tenant', 'ip_address',
    )
    list_filter = ('purpose', 'granted', 'privacy_version')
    search_fields = ('subject_email', 'subject_name', 'subject_phone', 'evidence', 'related_object_id')
    readonly_fields = (
        'purpose', 'granted', 'privacy_version', 'terms_version',
        'subject_name', 'subject_email', 'subject_phone', 'user', 'tenant',
        'ip_address', 'user_agent', 'evidence', 'source_path',
        'related_object_type', 'related_object_id', 'meta', 'created_at',
    )
    ordering = ('-created_at',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

@admin.register(SecurityIncident)
class SecurityIncidentAdmin(admin.ModelAdmin):
    list_display = (
        'detected_at', 'category', 'severity', 'title', 'tenant',
        'actor_username', 'notification_status', 'status',
    )
    list_filter = ('category', 'severity', 'status', 'notification_status')
    search_fields = ('title', 'summary', 'actor_username', 'ip_address', 'threshold_key')
    readonly_fields = (
        'tenant', 'category', 'severity', 'title', 'summary', 'detail',
        'detected_at', 'notified_at', 'notification_status', 'notification_results',
        'timeline', 'actor_user', 'actor_username', 'ip_address', 'record_count',
        'threshold_key', 'created_at', 'updated_at',
    )
    ordering = ('-detected_at',)

    def has_add_permission(self, request):
        return False
