# C:\Users\dharminder.singh\Documents\AgencyOS\core\admin.py

from django.contrib import admin
from django import forms
from django_tenants.admin import TenantAdminMixin
from .models import Client, Domain, default_active_modules

# =========================================================
# SAAS PROVISIONING CONTROL PANEL (CUSTOM ADMIN FORM)
# =========================================================
class ClientAdminForm(forms.ModelForm):
    """
    Unpacks the 'active_modules' JSONField into individual Boolean Checkboxes
    so the Super Admin can toggle client features directly from the UI.
    """
    # 1. Define Virtual Checkboxes
    module_payroll = forms.BooleanField(required=False, label="✓ Payroll Module", help_text="Allow access to salary processing and compensation profiles.")
    module_billing = forms.BooleanField(required=False, label="✓ Billing & Invoicing Module", help_text="Allow access to timesheet billing and client invoicing.")
    module_finance = forms.BooleanField(required=False, label="✓ Finance & Expenses Module", help_text="Allow access to expense claims and reimbursements.")
    module_employees = forms.BooleanField(required=False, label="✓ Employees Module", help_text="Core HR database for active staff and bench management.")
    module_offboarding = forms.BooleanField(required=False, label="✓ Offboarding Module", help_text="Allow access to resignation and exit processing.")
    module_attendance = forms.BooleanField(required=False, label="✓ Attendance Module", help_text="Allow access to clock-in/out and timesheet logging.")
    module_contracts = forms.BooleanField(required=False, label="✓ Contracts Module", help_text="Allow access to SOWs and master service agreements.")
    module_management = forms.BooleanField(required=False, label="✓ Management/Approvals Module", help_text="Allow access to hierarchy workflows and IT provisioning.")
    module_inventory = forms.BooleanField(required=False, label="✓ Inventory Module", help_text="Allow access to dynamic asset tracking and assignment.")

    class Meta:
        model = Client
        # active_modules is hidden from the UI since we manage it via checkboxes
        exclude = ('active_modules',) 

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # 2. When the form loads, check the database JSON and check/uncheck the boxes
        if self.instance and self.instance.pk:
            active_modules = self.instance.active_modules or default_active_modules()
            self.fields['module_payroll'].initial = active_modules.get('payroll', False)
            self.fields['module_billing'].initial = active_modules.get('billing', False)
            self.fields['module_finance'].initial = active_modules.get('finance', False)
            self.fields['module_employees'].initial = active_modules.get('employees', False)
            self.fields['module_offboarding'].initial = active_modules.get('offboarding', False)
            self.fields['module_attendance'].initial = active_modules.get('attendance', False)
            self.fields['module_contracts'].initial = active_modules.get('contracts', False)
            self.fields['module_management'].initial = active_modules.get('management', False)
            self.fields['module_inventory'].initial = active_modules.get('inventory', False)
        else:
            # If creating a NEW client, default them to the system defaults
            defaults = default_active_modules()
            self.fields['module_payroll'].initial = defaults.get('payroll', True)
            self.fields['module_billing'].initial = defaults.get('billing', True)
            self.fields['module_finance'].initial = defaults.get('finance', True)
            self.fields['module_employees'].initial = defaults.get('employees', True)
            self.fields['module_offboarding'].initial = defaults.get('offboarding', True)
            self.fields['module_attendance'].initial = defaults.get('attendance', True)
            self.fields['module_contracts'].initial = defaults.get('contracts', True)
            self.fields['module_management'].initial = defaults.get('management', True)
            self.fields['module_inventory'].initial = defaults.get('inventory', True)

    def save(self, commit=True):
        # 3. Before saving to the database, repack the Checkboxes into the JSON Dictionary
        instance = super().save(commit=False)
        instance.active_modules = {
            'payroll': self.cleaned_data.get('module_payroll', False),
            'billing': self.cleaned_data.get('module_billing', False),
            'finance': self.cleaned_data.get('module_finance', False),
            'employees': self.cleaned_data.get('module_employees', False),
            'offboarding': self.cleaned_data.get('module_offboarding', False),
            'attendance': self.cleaned_data.get('module_attendance', False),
            'contracts': self.cleaned_data.get('module_contracts', False),
            'management': self.cleaned_data.get('module_management', False),
            'inventory': self.cleaned_data.get('module_inventory', False),
        }
        
        if commit:
            instance.save()
        return instance

# =========================================================
# ADMIN REGISTRATION
# =========================================================
@admin.register(Client)
class ClientAdmin(TenantAdminMixin, admin.ModelAdmin):
    form = ClientAdminForm
    list_display = ('name', 'schema_name', 'max_users', 'created_on')
    search_fields = ('name', 'schema_name')
    
    # Organize the form into beautiful grouped sections
    fieldsets = (
        ('Tenant Infrastructure', {
            'fields': ('name', 'schema_name'),
            'description': "Core routing parameters. The schema name must be lowercase with no spaces (e.g., 'agency_a')."
        }),
        ('SaaS Billing & Plan Limits', {
            'fields': ('max_users',),
            'description': "Set the maximum allowed active employees for this client before the system triggers an upgrade blockade."
        }),
        ('Active Modules (Feature Flags)', {
            'fields': (
                'module_payroll', 'module_billing', 'module_finance', 
                'module_employees', 'module_offboarding', 'module_attendance', 
                'module_contracts', 'module_management', 'module_inventory'
            ),
            'classes': ('collapse',), # Makes it neatly collapsible in the UI
            'description': "Toggle these to grant or revoke access to entire modules. Deactivated modules will throw a 403 Forbidden Error if accessed."
        }),
    )

@admin.register(Domain)
class DomainAdmin(admin.ModelAdmin):
    list_display = ('domain', 'tenant', 'is_primary')
    search_fields = ('domain',)
    list_filter = ('is_primary',)