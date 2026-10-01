from django.db import models
from employees.models import Employee
from decimal import Decimal

CURRENCY_CHOICES = [
    ('USD', 'USD - US Dollar'), ('INR', 'INR - Indian Rupee'), ('EUR', 'EUR - Euro'),
    ('GBP', 'GBP - British Pound'), ('CAD', 'CAD - Canadian Dollar'), ('AUD', 'AUD - Australian Dollar'),
    ('AED', 'AED - UAE Dirham'), ('SGD', 'SGD - Singapore Dollar'),
]

class Client(models.Model):
    STATUS_CHOICES = [
        ('PROSPECT', 'Prospect'),
        ('ONBOARDING', 'In Onboarding'),
        ('ACTIVE', 'Active / Verified'),
        ('INACTIVE', 'Inactive'),
    ]
    
    company_name = models.CharField(max_length=200)
    industry = models.CharField(max_length=100, blank=True)
    website = models.URLField(max_length=255, blank=True, null=True)
    registration_number = models.CharField(max_length=100, blank=True, verbose_name="Company Reg # / EIN")
    billing_address = models.TextField()
    gst_vat_number = models.CharField(max_length=50, blank=True, verbose_name="GST / VAT ID")
    default_currency = models.CharField(max_length=10, default='USD', choices=CURRENCY_CHOICES)
    
    # Onboarding Info
    contact_person_name = models.CharField(max_length=100)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=20)
    onboarding_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PROSPECT')
    
    # Internal Audit
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.company_name

class Project(models.Model):
    STATUS_CHOICES = [('DRAFT', 'Draft / Pipeline'), ('ACTIVE', 'Active'), ('ON_HOLD', 'On Hold'), ('CLOSED', 'Closed')]
    BILLING_TYPES = [('TM', 'Time & Material (Hourly)'), ('FIXED', 'Fixed Cost'), ('RETAINER', 'Monthly Retainer')]

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name='projects')
    project_name = models.CharField(max_length=200)
    sow_number = models.CharField(max_length=50, unique=True, verbose_name="SOW / Contract #")
    
    currency = models.CharField(max_length=10, choices=CURRENCY_CHOICES, default='USD', blank=True, null=True)
    po_number = models.CharField(max_length=100, blank=True, null=True)
    po_value = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True, default=Decimal('0.00')) # 🛡️ FIX
    sow_document = models.FileField(upload_to='sow_documents/%Y/%m/', blank=True, null=True)
    internal_poc = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='managed_projects')
    
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    
    billing_type = models.CharField(max_length=20, choices=BILLING_TYPES, default='TM')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    description = models.TextField(blank=True)

    def __str__(self):
        return f"{self.project_name} ({self.client.company_name})"

class ClientPOC(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='client_pocs')
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True, null=True)

    def __str__(self):
        return f"{self.name} ({self.project.project_name})"

class ProjectAllocation(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='allocations')
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='allocations')
    sow = models.ForeignKey('contracts.ContractDocument', on_delete=models.SET_NULL, null=True, blank=True, related_name='project_allocations', help_text="Specific PO/SOW for this resource")
    bill_rate = models.DecimalField(max_digits=10, decimal_places=2, help_text="Hourly Rate or Monthly Cost", default=Decimal('0.00')) # 🛡️ FIX
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.employee.first_name} -> {self.project.project_name}"