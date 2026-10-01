from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.core.exceptions import PermissionDenied

from .models import ExpenseClaim
from .forms import ExpenseClaimForm, ExpenseItemFormSet
from core.mixins import check_module_access

# --- 🛡️ SECURITY HELPER: MATRIX RBAC CHECK ---
def get_finance_access_level(user, module_name='finance'):
    if user.is_superuser or user.is_staff:
        return 'full'
    try:
        from management.models import UserModulePermission
        perm = UserModulePermission.objects.get(user=user, module_name=module_name)
        return perm.access_level
    except Exception:
        return 'none'

def can_access_claim(user, claim, access_level):
    """
    Determines if the user has permission to view/interact with a specific claim.
    Allows: The Owner, The Owner's Manager, or users with explicit 'finance' matrix access.
    """
    if access_level in ['view', 'edit', 'full']:
        return True
    if hasattr(user, 'employee'):
        if claim.employee == user.employee:
            return True
        # Check if the user is the manager of the claim's owner
        if claim.employee.manager == user.employee:
            return True
    return False

# --- 1. LIST VIEW ---
@login_required
def expense_list(request):
    check_module_access(request, 'finance')
    access_level = get_finance_access_level(request.user, 'finance')

    if access_level in ['view', 'edit', 'full']:
        claims = ExpenseClaim.objects.all().order_by('-created_at')
    elif hasattr(request.user, 'employee'):
        # Normal employees / Managers see their claims AND their team's claims
        claims = ExpenseClaim.objects.filter(
            models.Q(employee=request.user.employee) | 
            models.Q(employee__manager=request.user.employee)
        ).order_by('-created_at').distinct()
    else:
        claims = [] 
        
    return render(request, 'finance/expense_list.html', {
        'claims': claims,
        'can_edit': access_level in ['edit', 'full']
    })

# --- 2. CREATE VIEW ---
@login_required
def create_expense(request):
    check_module_access(request, 'finance')
    if request.method == 'POST':
        form = ExpenseClaimForm(request.POST)
        formset = ExpenseItemFormSet(request.POST, request.FILES)
        
        if form.is_valid() and formset.is_valid():
            claim = form.save(commit=False)
            if hasattr(request.user, 'employee'):
                claim.employee = request.user.employee
                claim.save()
                
                items = formset.save(commit=False)
                for item in items:
                    item.claim = claim
                    item.save()
                formset.save_m2m()
                
                messages.success(request, "Expense Claim Submitted Successfully!")
                return redirect('finance:list')
            else:
                messages.error(request, "Error: Your user account is not linked to an Employee profile.")
    else:
        form = ExpenseClaimForm()
        formset = ExpenseItemFormSet()

    return render(request, 'finance/expense_form.html', {'form': form, 'formset': formset})

# --- 3. DETAIL VIEW ---
@login_required
def expense_detail(request, pk):
    check_module_access(request, 'finance')
    claim = get_object_or_404(ExpenseClaim, pk=pk)
    
    # 🛡️ SECURITY: Strict RBAC Check
    access_level = get_finance_access_level(request.user, 'finance')
    if not can_access_claim(request.user, claim, access_level):
        messages.error(request, "You are not authorized to view this claim.")
        return redirect('finance:list')

    return render(request, 'finance/expense_detail.html', {'claim': claim})

# --- 4. EDIT VIEW ---
@login_required
def expense_edit(request, pk):
    check_module_access(request, 'finance')
    claim = get_object_or_404(ExpenseClaim, pk=pk)

    is_owner = hasattr(request.user, 'employee') and claim.employee == request.user.employee
    access_level = get_finance_access_level(request.user, 'finance')
    is_finance_admin = access_level in ['edit', 'full']

    # 🛡️ SECURITY: Only owners or finance admins can EDIT
    if not (is_owner or is_finance_admin):
         messages.error(request, "You do not have permission to edit this claim.")
         return redirect('finance:list')

    if claim.status != 'DRAFT' and not is_finance_admin:
        messages.error(request, "Only Finance Admins can edit claims after submission.")
        return redirect('finance:list')

    if request.method == 'POST':
        form = ExpenseClaimForm(request.POST, instance=claim)
        formset = ExpenseItemFormSet(request.POST, request.FILES, instance=claim)
        
        if form.is_valid() and formset.is_valid():
            form.save()
            formset.save()
            messages.success(request, "Expense Claim Updated Successfully!")
            return redirect('finance:list')
    else:
        form = ExpenseClaimForm(instance=claim)
        formset = ExpenseItemFormSet(instance=claim)

    return render(request, 'finance/expense_form.html', {
        'form': form,
        'formset': formset,
        'is_edit': True,
        'claim': claim
    })

# --- 5. DELETE VIEW ---
@login_required
def expense_delete(request, pk):
    check_module_access(request, 'finance', requires_edit=True)
    claim = get_object_or_404(ExpenseClaim, pk=pk)

    is_owner = hasattr(request.user, 'employee') and claim.employee == request.user.employee
    access_level = get_finance_access_level(request.user, 'finance')
    is_finance_admin = access_level in ['edit', 'full']

    # 🛡️ SECURITY: Only owners or finance admins can DELETE
    if not (is_owner or is_finance_admin):
         messages.error(request, "You do not have permission to delete this claim.")
         return redirect('finance:list')

    if claim.status != 'DRAFT' and not is_finance_admin:
        messages.error(request, "Only Finance Admins can delete processed claims.")
        return redirect('finance:list')

    if request.method == 'POST':
        claim.delete()
        messages.success(request, "Expense Claim Deleted Successfully.")
        return redirect('finance:list')

    return render(request, 'finance/expense_confirm_delete.html', {'claim': claim})

# ==========================================
# --- NEW APPROVAL MODULE (Manager Side) ---
# ==========================================

# --- 6. APPROVAL LIST (Dashboard) ---
@login_required
def approval_list(request):
    check_module_access(request, 'finance')
    
    # 🛡️ SECURITY: Managers, Admins, and Finance Approval matrix
    is_manager = hasattr(request.user, 'employee') and request.user.employee.subordinates.exists()
    approval_access_level = get_finance_access_level(request.user, 'finance_approvals')
    is_finance_approver = approval_access_level in ['edit', 'full']
    
    if not (is_manager or is_finance_approver):
        messages.error(request, "Access Denied. You are not an approver.")
        return redirect('finance:list')

    if is_finance_approver:
        pending_claims = ExpenseClaim.objects.filter(status='SUBMITTED').order_by('created_at')
    else:
        # Managers only see their direct reports
        pending_claims = ExpenseClaim.objects.filter(
            status='SUBMITTED', 
            employee__manager=request.user.employee
        ).order_by('created_at')
    
    return render(request, 'finance/approval_list.html', {'claims': pending_claims})

# --- 7. APPROVE ACTION ---
@login_required
def approve_expense(request, pk):
    check_module_access(request, 'finance')
    claim = get_object_or_404(ExpenseClaim, pk=pk)
    
    # 🛡️ SECURITY: Check if user is THIS employee's manager or a Finance Approver
    is_manager = hasattr(request.user, 'employee') and claim.employee.manager == request.user.employee
    approval_access_level = get_finance_access_level(request.user, 'finance_approvals')
    is_finance_approver = approval_access_level in ['edit', 'full']

    if not (is_manager or is_finance_approver):
        messages.error(request, "Unauthorized to approve this claim.")
        return redirect('finance:list')
    
    if claim.status == 'SUBMITTED':
        claim.status = 'APPROVED'
        claim.approved_by = request.user
        claim.updated_at = timezone.now()
        claim.save()
        messages.success(request, f"Claim #{claim.id} Approved Successfully.")
    
    return redirect('finance:approval_list')

# --- 8. REJECT ACTION ---
@login_required
def reject_expense(request, pk):
    check_module_access(request, 'finance')
    claim = get_object_or_404(ExpenseClaim, pk=pk)

    # 🛡️ SECURITY: Check if user is THIS employee's manager or a Finance Approver
    is_manager = hasattr(request.user, 'employee') and claim.employee.manager == request.user.employee
    approval_access_level = get_finance_access_level(request.user, 'finance_approvals')
    is_finance_approver = approval_access_level in ['edit', 'full']

    if not (is_manager or is_finance_approver):
        messages.error(request, "Unauthorized to reject this claim.")
        return redirect('finance:list')

    if request.method == 'POST':
        reason = request.POST.get('rejection_reason')
        if claim.status == 'SUBMITTED':
            claim.status = 'REJECTED'
            claim.rejection_reason = reason
            claim.approved_by = request.user
            claim.updated_at = timezone.now()
            claim.save()
            messages.warning(request, f"Claim #{claim.id} Rejected.")
    
    return redirect('finance:approval_list')