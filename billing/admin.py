from django.contrib import admin
from .models import ProjectBillingConfig, BillingRule, BillingWorksheet, BillingLineItem, BillingArtifact

class BillingRuleInline(admin.TabularInline):
    model = BillingRule
    extra = 1

@admin.register(BillingRule)
class BillingRuleAdmin(admin.ModelAdmin):
    """Registered explicitly to support autocomplete_fields in line items."""
    search_fields = ('name', 'item_code', 'rule_type')
    list_display = ('name', 'config', 'rule_type', 'rate')
    list_select_related = ('config', 'config__project')

@admin.register(ProjectBillingConfig)
class ProjectBillingConfigAdmin(admin.ModelAdmin):
    list_display = ('project', 'currency', 'po_number', 'po_value', 'po_expiry_date')
    search_fields = ('project__project_name', 'po_number')
    list_select_related = ('project',)
    inlines = [BillingRuleInline]

class BillingLineItemInline(admin.TabularInline):
    model = BillingLineItem
    extra = 1
    # Note: Ensure the 'Employee' model is also registered in employees/admin.py with search_fields defined
    autocomplete_fields = ['employee', 'rule_applied']

class BillingArtifactInline(admin.TabularInline):
    model = BillingArtifact
    extra = 0

@admin.register(BillingWorksheet)
class BillingWorksheetAdmin(admin.ModelAdmin):
    list_display = ('project', 'billing_month', 'status', 'system_calculated_total', 'final_revenue')
    list_filter = ('status', 'billing_month', 'project__client')
    search_fields = ('project__project_name',)
    list_select_related = ('project',)
    inlines = [BillingLineItemInline, BillingArtifactInline]