from django.db import models
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.utils.timezone import now
from employees.models import Employee
from clients.models import Project
from .utils import evaluate_formula
from decimal import Decimal

CURRENCY_CHOICES = [
    ('Top Traded', (
        ('USD', 'USD - US Dollar'),
        ('INR', 'INR - Indian Rupee'),
        ('CAD', 'CAD - Canadian Dollar'),
        ('AED', 'AED - UAE Dirham'),
        ('EUR', 'EUR - Euro'),
        ('GBP', 'GBP - British Pound'),
    )),
    ('Other ISO 4217', (
        ('AUD', 'AUD - Australian Dollar'),
        ('CHF', 'CHF - Swiss Franc'),
        ('CNY', 'CNY - Chinese Yuan'),
        ('JPY', 'JPY - Japanese Yen'),
        ('NZD', 'NZD - New Zealand Dollar'),
        ('SGD', 'SGD - Singapore Dollar'),
        ('ZAR', 'ZAR - South African Rand'),
    ))
]

class InvoiceCycleChoices(models.TextChoices):
    WEEKLY = 'WEEKLY', 'Weekly'
    MONTHLY = 'MONTHLY', 'Monthly'
    MILESTONE = 'MILESTONE', 'Milestone'

class ProjectBillingConfig(models.Model):
    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name='billing_config')
    currency = models.CharField(max_length=10, default='USD', choices=CURRENCY_CHOICES)
    default_exchange_rate = models.DecimalField(max_digits=10, decimal_places=4, default=1.0000, validators=[MinValueValidator(0.0001)])
    po_number = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    po_value = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, validators=[MinValueValidator(0.00)])
    po_start_date = models.DateField(blank=True, null=True)
    po_expiry_date = models.DateField(blank=True, null=True, db_index=True)
    invoice_cycle = models.CharField(max_length=20, default=InvoiceCycleChoices.MONTHLY, choices=InvoiceCycleChoices.choices)
    
    # NEW: Workflow Control Toggles
    workflow_client_approval = models.BooleanField(default=True, help_text="Require Client Approval Stage")
    workflow_finance_push = models.BooleanField(default=True, help_text="Require Finance Push Stage")

    def __str__(self):
        return f"Config: {self.project.project_name}"

class BillingRule(models.Model):
    class RuleTypeChoices(models.TextChoices):
        HOURLY_REGULAR = 'HOURLY_REGULAR', 'Hourly (Regular)'
        HOURLY_BENCH = 'HOURLY_BENCH', 'Hourly (Bench Rate)'
        FIXED_FLAT = 'FIXED_FLAT', 'Fixed Flat Fee (Per Employee)'
        FIXED_PRORATED = 'FIXED_PRORATED', 'Fixed Pro-Rated (Working Days)'
        PAY_PER_UNIT = 'PAY_PER_UNIT', 'Pay-Per-Unit (Volume/Lines)'
        COST_PLUS = 'COST_PLUS', 'Cost Plus (Payroll + Margin)'
        ASSET_PASS_THROUGH = 'ASSET_PASS_THROUGH', 'Asset Rental / Pass-through'
        CUSTOM_MANUAL = 'CUSTOM_MANUAL', 'Custom / Manual Entry'

    config = models.ForeignKey(ProjectBillingConfig, on_delete=models.CASCADE, related_name='rules')
    name = models.CharField(max_length=100)
    requires_employee = models.BooleanField(default=False, help_text="If true, forces user to select an allocated resource.")
    
    # Bridge to Inventory (Asset Type)
    asset_category = models.ForeignKey('inventory.AssetType', on_delete=models.SET_NULL, null=True, blank=True, help_text="Specify category for Asset Rental rules.")
    
    rule_type = models.CharField(max_length=30, choices=RuleTypeChoices.choices)
    custom_formula = models.CharField(max_length=255, default='hours * rate', help_text="e.g. hours * rate")
    rate = models.DecimalField(max_digits=10, decimal_places=4, default=0.00, validators=[MinValueValidator(0.00)]) 
    item_code = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    effective_from = models.DateField(default=now)
    effective_to = models.DateField(null=True, blank=True)
    apply_tax = models.BooleanField(default=False)
    tax_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0.00, validators=[MinValueValidator(0.00)])

    def __str__(self):
        return f"{self.config.project.project_name} - {self.name}"

class BillingWorksheet(models.Model):
    class StatusChoices(models.TextChoices):
        DRAFT = 'DRAFT', 'Drafting Inputs'
        PENDING_CLIENT = 'PENDING_CLIENT', 'Pending Client Approval'
        PENDING_FINANCE = 'PENDING_FINANCE', 'Pending Finance Invoice'
        APPROVED = 'APPROVED', 'Client Approved / Revenue Locked'
        INVOICED = 'INVOICED', 'Final Invoice Attached'

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name='billing_worksheets')
    billing_month = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.DRAFT, db_index=True)
    prepared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    exchange_rate = models.DecimalField(max_digits=10, decimal_places=4, default=1.0000, help_text="1 USD = X Local Currency")
    base_usd_total = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, help_text="Total normalized to USD")
    system_calculated_total = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    final_override_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    
    system_audits = models.TextField(blank=True, null=True)
    remarks = models.TextField(blank=True, null=True)
    
    client_email_sent_at = models.DateTimeField(null=True, blank=True)
    client_email_sent_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='client_billing_emails')
    finance_email_sent_at = models.DateTimeField(null=True, blank=True)
    finance_email_sent_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='finance_billing_emails')
    invoice_sent_at = models.DateTimeField(null=True, blank=True)
    invoice_sent_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='final_invoice_emails')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('project', 'billing_month')
        ordering = ['-billing_month']

    @property
    def final_revenue(self):
        return self.final_override_total if self.final_override_total is not None else self.system_calculated_total

    def __str__(self):
        return f"{self.project.project_name} - {self.billing_month.strftime('%b %Y')}"

class BillingLineItem(models.Model):
    worksheet = models.ForeignKey(BillingWorksheet, on_delete=models.CASCADE, related_name='line_items')
    rule_applied = models.ForeignKey(BillingRule, on_delete=models.SET_NULL, null=True, blank=True)
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True)
    
    # Bridge to specific Asset for the Invoice Line Item
    asset_source = models.ForeignKey('inventory.Asset', on_delete=models.SET_NULL, null=True, blank=True)

    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    
    calendar_days = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    cal_worked_days = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    workable_days = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    worked_days = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    leave_days = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1.00)
    rate_used = models.DecimalField(max_digits=10, decimal_places=4, default=0.00)
    is_manual_entry = models.BooleanField(default=False)
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    
    has_warning = models.BooleanField(default=False)
    warning_message = models.CharField(max_length=255, blank=True, null=True)

    def save(self, *args, **kwargs):
        if not self.is_manual_entry:
            if self.rule_applied and self.rule_applied.custom_formula:
                variables = {
                    'qty': self.quantity, 'hours': self.quantity, 'volume': self.quantity, 'days': self.quantity, 'units': self.quantity,
                    'cal_days': self.calendar_days, 'cal_worked_days': self.cal_worked_days,
                    'work_days': self.workable_days, 'worked_days': self.worked_days, 'leaves': self.leave_days,
                    'rate': self.rate_used, 'ctc': self.rate_used, 'flat_fee': self.rate_used, 'margin': self.rate_used,
                    'tax': self.rule_applied.tax_percentage if self.rule_applied.apply_tax else 0
                }
                self.line_total = evaluate_formula(self.rule_applied.custom_formula, variables)
            else:
                self.line_total = self.quantity * self.rate_used
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.description}: {self.line_total}"

class BillingArtifact(models.Model):
    class ArtifactChoices(models.TextChoices):
        CLIENT_TIMESHEET = 'CLIENT_TIMESHEET', 'Client Timesheet'
        APPROVAL_EMAIL = 'APPROVAL_EMAIL', 'Approval Email Screenshot'
        PPU_REPORT = 'PPU_REPORT', 'Volume / PPU Data Report'
        PAYROLL_DUMP = 'PAYROLL_DUMP', 'Payroll Cost Report'
        FINAL_INVOICE = 'FINAL_INVOICE', 'Final Generated Invoice'
        OTHER = 'OTHER', 'Other Proof'

    worksheet = models.ForeignKey(BillingWorksheet, on_delete=models.CASCADE, related_name='artifacts')
    file = models.FileField(upload_to='billing_proofs/%Y/%m/')
    artifact_type = models.CharField(max_length=50, choices=ArtifactChoices.choices)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)

    def __str__(self):
        return f"{self.get_artifact_type_display()} for {self.worksheet.project.project_name}"

class EmailTemplate(models.Model):
    class TemplateTypeChoices(models.TextChoices):
        CLIENT_APPROVAL = 'CLIENT_APPROVAL', 'Client Approval Request'
        FINANCE_PUSH = 'FINANCE_PUSH', 'Finance Invoice Request'
        CLIENT_INVOICE = 'CLIENT_INVOICE', 'Final Invoice Delivery'

    template_type = models.CharField(max_length=50, choices=TemplateTypeChoices.choices, unique=True)
    subject = models.CharField(max_length=255)
    body_text = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.get_template_type_display()