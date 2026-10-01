# C:\Users\dharminder.singh\Documents\AgencyOS\employees\models.py

from django.db import models
from django.contrib.auth.models import User
from decimal import Decimal, InvalidOperation

class Department(models.Model):
    name = models.CharField(max_length=100)
    def __str__(self): return self.name

class Employee(models.Model):
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'), ('BENCH', 'Bench'), 
        ('NOTICE', 'Notice Period'), ('EXIT', 'Exited'),
    ]
    SHIFT_CHOICES = [
        ('General Shift (9-6)', 'General Shift (9-6)'),
        ('Morning', 'Morning Shift'), ('Night', 'Night Shift'), ('Rotational', 'Rotational'),
    ]
    SALARY_TYPE_CHOICES = [('Monthly', 'Monthly Fixed'), ('Hourly', 'Hourly Rate')]
    
    JOB_TYPE_CHOICES = [
        ('FTE', 'Full Time Employee (FTE)'),
        ('Freelance', 'Freelancer'),
        ('Contractual', 'Contractual'),
        ('Vendor', 'Vendor Resource'),
        ('Remote', 'Remote Staff'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True)
    employee_id = models.CharField(max_length=50, unique=True, null=True, blank=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField(unique=True, help_text="Official Company Email")
    personal_email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=20)
    dob = models.DateField(null=True, blank=True)
    current_address = models.TextField(blank=True, null=True)
    
    job_type = models.CharField(max_length=50, choices=JOB_TYPE_CHOICES, default='FTE')
    
    designation = models.CharField(max_length=100, default="TBD")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    manager = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='subordinates')

    joining_date = models.DateField(null=True, blank=True)
    exit_date = models.DateField(null=True, blank=True) 
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
    is_billable = models.BooleanField(default=False)
    shift_timing = models.CharField(max_length=100, choices=SHIFT_CHOICES, default='General Shift (9-6)')

    laptop_serial = models.CharField(max_length=100, blank=True, null=True)
    access_card_serial = models.CharField(max_length=100, blank=True, null=True)
    vendiman_id = models.CharField(max_length=50, blank=True, null=True)

    salary_type = models.CharField(max_length=20, choices=SALARY_TYPE_CHOICES, default='Monthly')
    currency = models.CharField(max_length=10, default='INR')
    
    offered_monthly_ctc = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'), help_text="Monthly CTC offered at hiring")
    offered_annual_ctc = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    monthly_ctc = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    bonus_type = models.CharField(max_length=50, blank=True, null=True)
    bonus_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    annual_ctc = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))

    bank_name = models.CharField(max_length=100, blank=True)
    account_number = models.CharField(max_length=50, blank=True)
    ifsc_code = models.CharField(max_length=20, blank=True)
    
    is_clockin_mandatory = models.BooleanField(default=True)
    is_timesheet_mandatory = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [
            ("view_financials", "Can view sensitive financial data (CTC, Bank)"),
            ("use_bulk_tools", "Can use bulk import and export tools"),
        ]

    def save(self, *args, **kwargs):
        def safe_decimal(val):
            try: return Decimal(str(val)) if val else Decimal('0.00')
            except InvalidOperation: return Decimal('0.00')

        self.monthly_ctc = safe_decimal(self.monthly_ctc)
        self.hourly_rate = safe_decimal(self.hourly_rate)
        self.bonus_amount = safe_decimal(self.bonus_amount)
        self.offered_monthly_ctc = safe_decimal(self.offered_monthly_ctc)
        self.offered_annual_ctc = self.offered_monthly_ctc * Decimal('12.00')

        if self.salary_type == 'Monthly':
            self.hourly_rate = Decimal('0.00')
            self.annual_ctc = (self.monthly_ctc * Decimal('12.00')) + self.bonus_amount
        else: 
            self.monthly_ctc, self.bonus_amount, self.annual_ctc, self.bonus_type = Decimal('0.00'), Decimal('0.00'), Decimal('0.00'), ''

        super(Employee, self).save(*args, **kwargs)

        try:
            from payroll.models import CompensationProfile
            pay_basis_map = {'Monthly': 'MONTHLY', 'Hourly': 'HOURLY'}
            worker_type_map = {
                'FTE': 'FTE', 'Freelance': 'FREELANCER', 'Contractual': 'CONTRACTOR', 
                'Vendor': 'VENDOR', 'Remote': 'CONTRACTOR'
            }
            mapped_worker_type = worker_type_map.get(self.job_type, 'FTE')
            
            base_rate = self.hourly_rate if self.salary_type == 'Hourly' else self.monthly_ctc
            profile, _ = CompensationProfile.objects.update_or_create(
                employee=self,
                defaults={
                    'pay_basis': pay_basis_map.get(self.salary_type, 'MONTHLY'), 
                    'currency': self.currency, 
                    'base_rate': base_rate,
                    'worker_type': mapped_worker_type
                }
            )
            # Re-run existing smart components based on new base rate
            for comp in profile.salary_components.filter(calculation_type='PERCENTAGE_CTC', effective_to__isnull=True):
                comp.monthly_amount = (profile.base_rate * comp.percentage_value) / Decimal('100.00')
                comp.save(update_fields=['monthly_amount'])
                
            for comp in profile.salary_components.filter(calculation_type='PERCENTAGE_COMP', effective_to__isnull=True).select_related('depends_on'):
                if comp.depends_on:
                    comp.monthly_amount = (comp.depends_on.monthly_amount * comp.percentage_value) / Decimal('100.00')
                    comp.save(update_fields=['monthly_amount'])
        except Exception:
            pass 

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.employee_id})"


class AppraisalHistory(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='appraisals')
    appraisal_date = models.DateField()
    
    previous_salary_type = models.CharField(max_length=20, default='Monthly')
    previous_monthly_ctc = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    previous_hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    
    # 🛡️ SECURITY FIX: Auditing fields added
    hike_percentage = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('0.00'))
    is_prorated = models.BooleanField(default=False)
    
    new_salary_type = models.CharField(max_length=20, choices=Employee.SALARY_TYPE_CHOICES, default='Monthly')
    new_monthly_ctc = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    new_hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    new_bonus_type = models.CharField(max_length=50, blank=True, null=True)
    new_bonus_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    
    comments = models.TextField(blank=True)
    executed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    
    class Meta:
        ordering = ['-appraisal_date']

    def save(self, *args, **kwargs):
        def safe_decimal(val):
            try: return Decimal(str(val)) if val else Decimal('0.00')
            except InvalidOperation: return Decimal('0.00')

        if not self.pk: 
            self.employee.salary_type = self.new_salary_type
            self.employee.monthly_ctc = safe_decimal(self.new_monthly_ctc)
            self.employee.hourly_rate = safe_decimal(self.new_hourly_rate)
            self.employee.bonus_type = self.new_bonus_type
            self.employee.bonus_amount = safe_decimal(self.new_bonus_amount)
            self.employee.save() 
        super(AppraisalHistory, self).save(*args, **kwargs)