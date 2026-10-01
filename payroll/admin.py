from django.contrib import admin
from .models import (
    CompensationProfile, SalaryComponentMaster, EmployeeSalaryComponent, 
    MonthlyVariable, PayrollRun, PayStatement
)

# --- 1. Master Component Builder ---
@admin.register(SalaryComponentMaster)
class SalaryComponentMasterAdmin(admin.ModelAdmin):
    list_display = ('name', 'component_type', 'is_taxable', 'is_mandatory')
    list_filter = ('component_type', 'is_taxable', 'is_mandatory')
    search_fields = ('name',)

# --- 2. Dynamic Salary Structure Inline ---
class EmployeeSalaryComponentInline(admin.TabularInline):
    model = EmployeeSalaryComponent
    extra = 1
    fields = ('component', 'monthly_amount', 'annual_amount')
    # We display both, but user only needs to fill one. The save() method calculates the other!

@admin.register(CompensationProfile)
class CompensationProfileAdmin(admin.ModelAdmin):
    list_display = ('employee', 'worker_type', 'pay_basis', 'currency', 'base_rate')
    list_filter = ('worker_type', 'pay_basis')
    search_fields = ('employee__first_name',)
    
    # Lock base_rate because the Inline Components calculate it automatically
    readonly_fields = ('base_rate',) 
    inlines = [EmployeeSalaryComponentInline]

@admin.register(MonthlyVariable)
class MonthlyVariableAdmin(admin.ModelAdmin):
    list_display = ('employee', 'run_month', 'total_variable_additions', 'total_variable_deductions')
    list_filter = ('run_month',)

@admin.register(PayrollRun)
class PayrollRunAdmin(admin.ModelAdmin):
    list_display = ('run_month', 'status', 'created_at')

@admin.register(PayStatement)
class PayStatementAdmin(admin.ModelAdmin):
    list_display = ('employee', 'payroll_run', 'net_payable', 'override_applied')
    list_filter = ('payroll_run',)
    readonly_fields = ('earnings_breakdown', 'deductions_breakdown', 'system_calculated_gross', 'net_payable')