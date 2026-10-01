# C:\Users\dharminder.singh\Documents\AgencyOS\attendance\utils.py

from django.db.models import Q
from employees.models import Employee

def has_attendance_admin_perm(user):
    """
    Integrates with the Custom AgencyOS Permission Matrix.
    Returns True ONLY for Global Admins (Superuser or 'full' access level).
    """
    if user.is_superuser: 
        return True
    try:
        from management.models import UserModulePermission
        perm = UserModulePermission.objects.get(user=user, module_name='attendance_approvals')
        # 🛡️ SECURITY FIX: Only 'full' grants global visibility. 'edit' is restricted to hierarchy.
        return perm.access_level == 'full'
    except Exception:
        return False

def get_manageable_employees(user):
    """
    Returns a queryset of employees the user is authorized to mark leave for.
    """
    # 1. Admin/HR Teams with explicit 'full' Module Permissions see everyone
    if has_attendance_admin_perm(user):
        return Employee.objects.all().order_by('first_name')

    # 2. Hierarchical Row-Level Security (RLS) for 'view' and 'edit' levels
    try:
        me = user.employee
        # Get direct reports
        direct_reports = Employee.objects.filter(manager=me)
        # Get indirect reports (subordinates of subordinates)
        indirect_reports = Employee.objects.filter(manager__in=direct_reports)
        
        # Combine: Self + Direct + Indirect
        return Employee.objects.filter(
            Q(id=me.id) | 
            Q(id__in=direct_reports) | 
            Q(id__in=indirect_reports)
        ).distinct().order_by('first_name')
        
    except (AttributeError, Employee.DoesNotExist):
        return Employee.objects.none()