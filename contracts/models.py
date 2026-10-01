# C:\Users\dharminder.singh\Documents\AgencyOS\contracts\models.py

from django.db import models
from django.contrib.auth.models import User
from django.utils.timezone import now
import datetime

class DocumentType(models.Model):
    """Dynamic Document Types (e.g., MSA, SOW, PO)"""
    name = models.CharField(max_length=100, unique=True)
    
    def __str__(self):
        return self.name
    
    class Meta:
        ordering = ['name']

class ContractDocument(models.Model):
    # Links to other modules
    client = models.ForeignKey('clients.Client', on_delete=models.CASCADE, related_name='contracts', null=True, blank=True)
    project = models.ForeignKey('clients.Project', on_delete=models.CASCADE, related_name='contracts', null=True, blank=True)

    # Dynamic Type & Details
    document_type = models.ForeignKey(DocumentType, on_delete=models.PROTECT)
    document_number = models.CharField(max_length=100, blank=True, help_text="e.g., PO-2026-001")
    title = models.CharField(max_length=255, help_text="e.g., 'Q3 Marketing PO'")
    file = models.FileField(upload_to='contracts/')

    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_perpetual = models.BooleanField(default=False)
    
    # --- VERSION HISTORY TRAIL & HIERARCHY ---
    previous_version = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='renewals', help_text="Links to the older, replaced contract")
    parent_document = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='child_documents', help_text="Hierarchical Link (e.g. Master MSA for this SOW/PO)")
    
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_perpetual', 'end_date', '-start_date']

    def __str__(self):
        return f"{self.document_type.name} - {self.title}"

    @property
    def status_data(self):
        if self.is_perpetual:
            return {'label': 'Perpetual / Active', 'color': 'success', 'sort_val': 3, 'code': 'ACTIVE'}
        if not self.end_date:
            return {'label': 'Missing End Date', 'color': 'secondary', 'sort_val': 4, 'code': 'UNKNOWN'}

        today = now().date()
        days_left = (self.end_date - today).days

        if days_left < 0:
            return {'label': 'Expired', 'color': 'danger', 'sort_val': 0, 'code': 'EXPIRED'}
        elif days_left <= 60:
            return {'label': f'Expiring Soon ({days_left} days)', 'color': 'warning', 'sort_val': 1, 'code': 'EXPIRING'}
        else:
            return {'label': 'Active', 'color': 'primary', 'sort_val': 2, 'code': 'ACTIVE'}

    @property
    def expiring_resources(self):
        """Checks child resources to see if any specific employee is expiring soon"""
        today = now().date()
        alerts = []
        for res in self.resources.all():
            if res.end_date:
                days_left = (res.end_date - today).days
                if days_left < 0:
                    alerts.append({'name': res.employee.first_name, 'status': 'Expired', 'color': 'danger'})
                elif days_left <= 30:
                    alerts.append({'name': res.employee.first_name, 'status': f'Exp in {days_left}d', 'color': 'warning'})
        return alerts


# --- NEW: PO / CONTRACT RESOURCE ALLOCATION ---
class ContractResource(models.Model):
    """Allocates an employee to a specific PO with their own dates and rates"""
    RATE_TYPES = [
        ('HOURLY', 'Hourly Rate'),
        ('MONTHLY', 'Monthly / Fixed Rate'),
        ('DAILY', 'Daily Rate'),
        ('PPU', 'Pay Per Unit / Volume'),
    ]
    CURRENCIES = [('USD', 'USD'), ('INR', 'INR'), ('EUR', 'EUR'), ('GBP', 'GBP')]

    contract = models.ForeignKey(ContractDocument, on_delete=models.CASCADE, related_name='resources')
    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='contract_allocations')
    
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    
    currency = models.CharField(max_length=10, choices=CURRENCIES, default='USD')
    rate_type = models.CharField(max_length=20, choices=RATE_TYPES, default='HOURLY')
    bill_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="The billing rate for this specific PO")

    class Meta:
        ordering = ['-end_date']

    def __str__(self):
        return f"{self.employee.first_name} on {self.contract.document_number}"