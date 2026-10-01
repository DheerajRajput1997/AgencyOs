from django.db import models
from employees.models import Employee 
from django.contrib.auth.models import User
from datetime import datetime
import os

# --- 1. Custom File Renaming Logic ---
def expense_attachment_path(instance, filename):
    # Format: expenses/EMP001_RAHUL_JANUARY.pdf
    try:
        emp = instance.claim.employee
        ext = filename.split('.')[-1]
        timestamp = datetime.now().strftime("%B").upper() # e.g., JANUARY
        return f"expenses/{emp.emp_code}__{emp.user.first_name}_{timestamp}.{ext}"
    except:
        return f"expenses/{filename}"

# --- 2. Admin-Managed Policies ---
class ExpenseCategory(models.Model):
    name = models.CharField(max_length=100) # e.g. "Travel", "Mobile"
    max_limit = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    def __str__(self):
        return self.name

# --- 3. PARENT TABLE: The Claim Header ---
class ExpenseClaim(models.Model):
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('SUBMITTED', 'Submitted'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('PAID', 'Reimbursed'),
    ]
    CURRENCY_CHOICES = [
        ('INR', 'INR'), ('USD', 'USD'), ('AED', 'AED'), 
        ('PHP', 'PHP'), ('LKR', 'LKR'), ('CAD', 'CAD')
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='expenses')
    title = models.CharField(max_length=200, help_text="e.g. Client Visit - Jan")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='INR')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    
    # Audit Fields
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_claims')
    rejection_reason = models.TextField(blank=True)

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"

    @property
    def total_amount(self):
        return sum(item.amount for item in self.items.all())

# --- 4. CHILD TABLE: The Individual Bills ---
class ExpenseItem(models.Model):
    claim = models.ForeignKey(ExpenseClaim, related_name='items', on_delete=models.CASCADE)
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT)
    
    bill_date = models.DateField()
    bill_no = models.CharField(max_length=50, blank=True, null=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    attachment = models.FileField(upload_to=expense_attachment_path, null=True, blank=True)

    def __str__(self):
        return f"{self.category.name} - {self.amount}"