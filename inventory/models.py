import json
from django.db import models
from django.db.models import JSONField
from django.utils.timezone import now
from django.conf import settings  

class AssetType(models.Model):
    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=5, help_text="e.g., LPT, VEH", default="AST")
    description = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

class AssetFieldDefinition(models.Model):
    class FieldTypeChoices(models.TextChoices):
        TEXT = 'TEXT', 'Short Text'
        LONG_TEXT = 'LONG_TEXT', 'Long Text'
        NUMBER = 'NUMBER', 'Number'
        CURRENCY = 'CURRENCY', 'Currency'
        DATE = 'DATE', 'Date'
        BOOLEAN = 'BOOLEAN', 'Yes/No Checkbox'
        DROPDOWN = 'DROPDOWN', 'Single Select'
        DEPENDENT_DROPDOWN = 'DEPENDENT_DROPDOWN', 'Dependent Dropdown'
        FILE = 'FILE', 'File Upload'

    asset_type = models.ForeignKey(AssetType, on_delete=models.CASCADE, related_name='custom_fields')
    field_name = models.CharField(max_length=50)
    field_key = models.SlugField(max_length=50)
    field_type = models.CharField(max_length=25, choices=FieldTypeChoices.choices)
    default_value = models.CharField(max_length=255, blank=True, null=True)
    parent_field = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True)
    choices_configuration = models.TextField(blank=True, null=True)
    is_required = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order']
        unique_together = ('asset_type', 'field_key')

    @property
    def get_choices_list(self):
        if self.choices_configuration and self.field_type != 'DEPENDENT_DROPDOWN':
            return [choice.strip() for choice in self.choices_configuration.split(',') if choice.strip()]
        return []

    @property
    def get_dependent_json(self):
        if self.field_type == 'DEPENDENT_DROPDOWN' and self.choices_configuration:
            try: return json.dumps(json.loads(self.choices_configuration))
            except: return "{}"
        return "{}"

    def __str__(self):
        return f"{self.field_name} ({self.field_type})"

class Asset(models.Model):
    class StatusChoices(models.TextChoices):
        AVAILABLE = 'AVAILABLE', 'Available'
        ALLOCATED = 'ALLOCATED', 'Allocated'
        MAINTENANCE = 'MAINTENANCE', 'In Service'
        RETIRED = 'RETIRED', 'Retired'

    asset_tag = models.CharField(max_length=100, unique=True, blank=True) 
    asset_type = models.ForeignKey(AssetType, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.AVAILABLE)
    custom_attributes = JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.asset_tag or self.asset_tag.strip() == "":
            prefix = self.asset_type.prefix.upper()
            year = now().year
            count = Asset.objects.filter(asset_type=self.asset_type).count() + 1
            self.asset_tag = f"{prefix}-{year}-{count:04d}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.asset_tag}] {self.asset_type.name}"

# ==========================================
# 📌 ITAM LIFECYCLE MODELS
# ==========================================

class AssetAssignment(models.Model):
    """Tracks WHO has the asset, for HOW LONG, and for HOW MUCH (Billing)"""
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='assignments')
    
    # Internal User
    assigned_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, help_text="Internal Employee")
    
    # 📌 Client / Project / Billing Assignment
    assigned_client = models.ForeignKey('clients.Client', on_delete=models.SET_NULL, null=True, blank=True)
    assigned_project = models.ForeignKey('clients.Project', on_delete=models.SET_NULL, null=True, blank=True)
    
    # NEW: Direct link to the Billing Engine
    billing_rule = models.ForeignKey('billing.BillingRule', on_delete=models.SET_NULL, null=True, blank=True, help_text="Link this asset to a specific Billing Rule for automatic invoicing")
    
    # Timeline
    assigned_date = models.DateField(auto_now_add=True)
    expected_return_date = models.DateField(null=True, blank=True)
    returned_date = models.DateField(null=True, blank=True)
    
    # Billing Logic (Legacy/Overrides)
    is_billable = models.BooleanField(default=False)
    currency = models.CharField(max_length=10, default='USD')
    monthly_billing_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    
    # Status
    is_active = models.BooleanField(default=True)
    condition_out = models.CharField(max_length=50, default="Good")
    condition_in = models.CharField(max_length=50, null=True, blank=True)

    def __str__(self):
        if self.assigned_client:
            return f"{self.asset.asset_tag} -> {self.assigned_client.company_name}"
        assignee = self.assigned_user.email if self.assigned_user else "Unknown"
        return f"{self.asset.asset_tag} -> {assignee}"


class AssetJourney(models.Model):
    """The Immutable Audit Log (The Timeline Tracker)"""
    class ActionChoices(models.TextChoices):
        PROCURED = 'PROCURED', 'Procured & Added to Stock'
        ASSIGNED = 'ASSIGNED', 'Assigned to User/Client'
        RETURNED_GOOD = 'RETURNED_GOOD', 'Returned (Ramp Down / Offboarding)'
        REPORTED_FAULTY = 'REPORTED_FAULTY', 'Reported Faulty'
        SENT_TO_REPAIR = 'SENT_TO_REPAIR', 'Sent for Repair'
        REPAIRED = 'REPAIRED', 'Repaired successfully'
        RETIRED = 'RETIRED', 'Retired / Scrapped'

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='journey_logs')
    action = models.CharField(max_length=25, choices=ActionChoices.choices)
    logged_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    notes = models.TextField(blank=True, null=True)
    location = models.CharField(max_length=100, default="Main Office")
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.asset.asset_tag} - {self.get_action_display()}"