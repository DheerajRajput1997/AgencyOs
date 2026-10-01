# C:\Users\dharminder.singh\Documents\AgencyOS\payroll\models.py

from django.db import models
from django.contrib.auth.models import User
from django.utils.timezone import now
from employees.models import Employee
from decimal import Decimal

# --- 1. COMPENSATION RULES ENGINE ---
class CompensationProfile(models.Model):
    WORKER_TYPES = [('FTE', 'Full Time Employee'), ('CONTRACTOR', 'Contractor'), ('FREELANCER', 'Freelancer'), ('VENDOR', 'Vendor Resource')]
    PAY_BASIS = [('MONTHLY', 'Fixed Monthly (CTC)'), ('HOURLY', 'Hourly Rate'), ('VENDOR_BILLED', 'Vendor Billed')]

    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name='compensation_profile')
    worker_type = models.CharField(max_length=20, choices=WORKER_TYPES, default='FTE')
    pay_basis = models.CharField(max_length=20, choices=PAY_BASIS, default='MONTHLY')
    currency = models.CharField(max_length=10, default='INR')
    base_rate = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, help_text="Total Monthly Gross Earnings")
    
    current_template = models.ForeignKey('SalaryStructureTemplate', on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_profiles')
    vendor_agency_name = models.CharField(max_length=150, blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    def recalculate_percentage_components(self): pass
    def update_base_rate(self): pass
    def __str__(self): return f"{self.employee.first_name} ({self.get_pay_basis_display()})"

# --- 2. MASTER SALARY COMPONENTS ---
class SalaryComponentMaster(models.Model):
    COMPONENT_TYPES = [
        ('EARNING', 'Earning (Addition)'), 
        ('DEDUCTION', 'Pre-Net Deduction'),
        ('DEDUCTION_POST', 'Post-Net / Employer Contribution')
    ]
    name = models.CharField(max_length=100, unique=True)
    component_type = models.CharField(max_length=20, choices=COMPONENT_TYPES)
    is_taxable = models.BooleanField(default=True)
    is_mandatory = models.BooleanField(default=False)
    order = models.IntegerField(default=99)

    def __str__(self): return self.name

# --- 3. SMART TEMPLATE ENGINE ---
class SalaryStructureTemplate(models.Model):
    name = models.CharField(max_length=150, unique=True)
    description = models.TextField(blank=True, null=True)
    target_job_type = models.CharField(max_length=50, choices=Employee.JOB_TYPE_CHOICES, default='FTE')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    def __str__(self): return f"{self.name} ({self.get_target_job_type_display()})"

class TemplateComponent(models.Model):
    CALCULATION_TYPES = [('FIXED', 'Fixed Flat Amount'), ('PERCENTAGE_CTC', '% of Total Monthly CTC'), ('PERCENTAGE_COMP', '% of Another Component')]
    template = models.ForeignKey(SalaryStructureTemplate, on_delete=models.CASCADE, related_name='components')
    component = models.ForeignKey(SalaryComponentMaster, on_delete=models.PROTECT)
    calculation_type = models.CharField(max_length=20, choices=CALCULATION_TYPES, default='FIXED')
    percentage_value = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    flat_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    depends_on_master = models.ForeignKey(SalaryComponentMaster, on_delete=models.SET_NULL, blank=True, null=True, related_name='+')

# --- 4. EMPLOYEE SALARY STRUCTURE ---
class EmployeeSalaryComponent(models.Model):
    CALCULATION_TYPES = [('FIXED', 'Fixed Flat Amount'), ('PERCENTAGE_CTC', '% of Total Monthly CTC'), ('PERCENTAGE_COMP', '% of Another Component')]
    profile = models.ForeignKey(CompensationProfile, on_delete=models.CASCADE, related_name='salary_components')
    component = models.ForeignKey(SalaryComponentMaster, on_delete=models.PROTECT)
    effective_from = models.DateField(default=now)
    effective_to = models.DateField(null=True, blank=True)
    calculation_type = models.CharField(max_length=20, choices=CALCULATION_TYPES, default='FIXED')
    percentage_value = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    depends_on = models.ForeignKey('self', on_delete=models.SET_NULL, blank=True, null=True, related_name='dependent_components')
    monthly_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    annual_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)

    def save(self, *args, **kwargs):
        if self.monthly_amount > 0: self.annual_amount = self.monthly_amount * Decimal('12.00')
        elif self.annual_amount > 0: self.monthly_amount = self.annual_amount / Decimal('12.00')
        super().save(*args, **kwargs)

# --- 5. MONTHLY VARIABLES ---
class MonthlyVariable(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='monthly_variables')
    run_month = models.DateField()
    internet_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    travel_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    food_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    performance_bonus = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    overtime_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    salary_advance_deduction = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    penalty_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    remarks = models.TextField(blank=True, null=True)

    class Meta: unique_together = ('employee', 'run_month')

    def total_variable_additions(self): return self.internet_allowance + self.travel_allowance + self.food_allowance + self.performance_bonus + self.overtime_amount
    def total_variable_deductions(self): return self.salary_advance_deduction + self.penalty_deduction

# --- 6. TENANT PAYROLL CONFIGURATION (NEW) ---
class TenantPayrollConfiguration(models.Model):
    """Global configuration settings dictating how the math engine behaves for this tenant."""
    prorate_earnings_by_lwp = models.BooleanField(default=True, help_text="Should Basic/HRA be reduced if employee takes LWP?")
    prorate_deductions_by_lwp = models.BooleanField(default=False, help_text="Should Deductions (like PF/Mediclaim) reduce if employee takes LWP, or stay fixed?")
    
    epf_calculation_mode = models.CharField(max_length=50, choices=[
        ('FIXED_WAGE_CEILING', 'Fixed on Wage Ceiling (e.g., 12% of 15k)'),
        ('ACTUAL_BASIC', 'Calculated on Actual Basic Earned'),
    ], default='FIXED_WAGE_CEILING')
    
    epf_wage_ceiling = models.DecimalField(max_digits=10, decimal_places=2, default=15000.00)
    epf_employee_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=12.00)
    
    updated_at = models.DateTimeField(auto_now=True)

# --- 7. MASTER PAYROLL CYCLE ---
class PayrollRun(models.Model):
    STATUS_CHOICES = [('DRAFT', 'Draft'), ('APPROVED', 'Approved'), ('PROCESSED', 'Processed')]
    run_month = models.DateField(unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    generated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    def __str__(self): return f"Run: {self.run_month.strftime('%B %Y')}"

# --- 8. INDIVIDUAL PAY STATEMENTS ---
class PayStatement(models.Model):
    payroll_run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name='statements')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='pay_statements')
    
    # Time Tracking
    total_calendar_days = models.DecimalField(max_digits=4, decimal_places=1, default=30.0)
    total_payable_hours = models.DecimalField(max_digits=6, decimal_places=2, default=0.00)
    approved_leave_days = models.DecimalField(max_digits=4, decimal_places=1, default=0.0)
    lwp_days = models.DecimalField(max_digits=4, decimal_places=1, default=0.0)
    total_paid_days = models.DecimalField(max_digits=4, decimal_places=1, default=0.0) 
    
    earnings_breakdown = models.JSONField(default=dict)
    deductions_breakdown = models.JSONField(default=dict)
    
    total_variable_additions = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    total_variable_deductions = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    
    system_calculated_gross = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    final_gross_pay = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    net_payable = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    override_applied = models.BooleanField(default=False)
    override_reason = models.TextField(blank=True, null=True)

    class Meta: unique_together = ('payroll_run', 'employee')

# --- 9. VENDOR RECONCILIATION ---
class VendorReconciliation(models.Model):
    payroll_run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name='vendor_recons')
    vendor_agency_name = models.CharField(max_length=150)
    system_logged_hours = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    vendor_billed_hours = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    is_disputed = models.BooleanField(default=False)