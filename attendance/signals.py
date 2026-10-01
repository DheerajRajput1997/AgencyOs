from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from employees.models import Employee
from .models import LeaveType, LeaveBalance, LeaveRequest
from datetime import date
from decimal import Decimal

# --- 1. Auto-Create Balances for New Employees ---
@receiver(post_save, sender=Employee)
def create_leave_balances(sender, instance, created, **kwargs):
    """
    When a new Employee is added, automatically create their Leave Balances.
    """
    if created:
        all_leave_types = LeaveType.objects.all()
        for l_type in all_leave_types:
            # Force Decimal type for initial balance
            initial_balance = Decimal(0) if l_type.is_monthly_accrual else Decimal(l_type.default_annual_quota)
            
            LeaveBalance.objects.create(
                employee=instance,
                leave_type=l_type,
                balance=initial_balance,
                last_accrual_run=date.today()
            )

# --- 2. The Accrual Engine (Fix for Float Error) ---
def run_monthly_accrual(employee):
    """
    Checks if EL needs to be added based on joining date.
    Adds (AnnualQuota / 12) per month.
    """
    el_types = LeaveType.objects.filter(is_monthly_accrual=True)
    
    for l_type in el_types:
        balance_record, created = LeaveBalance.objects.get_or_create(employee=employee, leave_type=l_type)
        
        # --- CRITICAL FIX: Convert DB Float to Decimal ---
        # SQLite sometimes returns floats. We must convert it to Decimal to do math.
        current_balance = Decimal(str(balance_record.balance))
        
        # Calculate monthly rate (e.g. 15 / 12 = 1.25)
        # We wrap 12 in Decimal to ensure the result is Decimal, not float.
        monthly_rate = Decimal(l_type.default_annual_quota) / Decimal(12)
        
        # Check months passed
        last_run = balance_record.last_accrual_run or employee.joining_date or date.today()
        today = date.today()
        
        if (today - last_run).days >= 30:
            months_passed = (today - last_run).days // 30
            
            if months_passed > 0:
                credit_amount = monthly_rate * Decimal(months_passed)
                
                # Safe Addition
                balance_record.balance = current_balance + credit_amount
                
                balance_record.last_accrual_run = today
                balance_record.save()

# --- 3. Auto-Deduct Balance on Approval ---
@receiver(pre_save, sender=LeaveRequest)
def manage_leave_balance(sender, instance, **kwargs):
    """
    1. If status changes to 'APPROVED', deduct balance.
    2. If status changes from 'APPROVED' back to 'REJECTED', refund balance.
    """
    if instance.pk: # Only on update
        try:
            old_record = LeaveRequest.objects.get(pk=instance.pk)
            
            # Get the balance record
            bal = LeaveBalance.objects.get(employee=instance.employee, leave_type=instance.leave_type)
            # Ensure Decimal
            current_bal = Decimal(str(bal.balance))
            
            # CASE A: Manager just APPROVED it
            if old_record.status != 'APPROVED' and instance.status == 'APPROVED':
                deduction = Decimal(str(instance.days_count))
                if current_bal >= deduction:
                    bal.balance = current_bal - deduction
                    bal.save()

            # CASE B: Manager REVERSED an Approval (Refund)
            elif old_record.status == 'APPROVED' and instance.status != 'APPROVED':
                refund = Decimal(str(instance.days_count))
                bal.balance = current_bal + refund
                bal.save()
                
        except LeaveBalance.DoesNotExist:
            pass