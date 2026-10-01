# C:\Users\dharminder.singh\Documents\AgencyOS\core\mixins.py

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.apps import apps

# REFACTORED IMPORT: Permissions now live in the Management Tenant App
from management.models import UserModulePermission
from employees.models import Employee

# --- 1. FBV HELPER: MODULE & SUB-MODULE ACCESS ---
def check_module_access(request, module_name, sub_module_name=None, requires_edit=False):
    """
    Checks explicit permissions using STRICT FAIL-CLOSED logic.
    """
    # Prevent anonymous users from crashing the server
    if not request.user.is_authenticated:
        raise PermissionDenied("You must be logged in to access this module.")

    # Only absolute Superusers bypass the Matrix
    if request.user.is_superuser:
        return True

    # 🛡️ SECURITY FIX: The Strict Whitelist. Anything else results in a 403.
    VALID_LEVELS = ['view', 'edit', 'full']
        
    # Check parent module permission safely
    parent_perm = UserModulePermission.objects.filter(user=request.user, module_name=module_name).first()
    # Force lowercase string, fallback to 'blocked' if empty/null
    parent_level = str(parent_perm.access_level).strip().lower() if parent_perm and parent_perm.access_level else 'blocked'
    
    # If checking a specific sub-module (like 'onboarding_it')
    if sub_module_name:
        sub_perm = UserModulePermission.objects.filter(user=request.user, module_name=sub_module_name).first()
        sub_level = str(sub_perm.access_level).strip().lower() if sub_perm and sub_perm.access_level else 'blocked'
        
        # If parent is full, grant access. Otherwise rely on sub-level.
        effective_level = sub_level if parent_level != 'full' else 'full'
        
        # 🛡️ FAIL CLOSED
        if effective_level not in VALID_LEVELS:
            raise PermissionDenied(f"You do not have authorization for the {sub_module_name} section.")
        if requires_edit and effective_level == 'view':
            raise PermissionDenied(f"You have View-Only access to {sub_module_name} and cannot modify data.")
        return True

    # 🛡️ FAIL CLOSED: If only checking parent module
    if parent_level not in VALID_LEVELS:
        raise PermissionDenied(f"You do not have authorization to access the {module_name} module.")
        
    if requires_edit and parent_level == 'view':
        raise PermissionDenied(f"You have View-Only access to {module_name} and cannot modify data.")
        
    return True

# --- 2. FBV HELPER: DATA SCOPING ---
def get_scoped_queryset(request, queryset, module_name):
    """Aggressively filters queries based on Hierarchical and Project allocations."""
    if not request.user.is_authenticated:
        return queryset.none()

    if request.user.is_superuser:
        return queryset
        
    try:
        emp_profile = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return queryset.none()

    model_name = queryset.model.__name__
    
    # Safely load Client models if installed
    ProjectAllocation = apps.get_model('clients', 'ProjectAllocation') if apps.is_installed('clients') else None
    Project = apps.get_model('clients', 'Project') if apps.is_installed('clients') else None

    my_project_ids = []
    managed_project_ids = []
    
    if ProjectAllocation:
        my_project_ids = ProjectAllocation.objects.filter(employee=emp_profile, active=True).values_list('project_id', flat=True)
    if Project:
        managed_project_ids = Project.objects.filter(internal_poc=emp_profile).values_list('id', flat=True)
        
    allowed_project_ids = set(my_project_ids) | set(managed_project_ids)
    subordinate_ids = Employee.objects.filter(manager=emp_profile).values_list('id', flat=True)

    if model_name == 'Employee':
        project_emp_ids = []
        if ProjectAllocation:
            project_emp_ids = ProjectAllocation.objects.filter(
                project_id__in=allowed_project_ids, active=True
            ).values_list('employee_id', flat=True)
        
        return queryset.filter(
            Q(id=emp_profile.id) |
            Q(id__in=subordinate_ids) |
            Q(id__in=project_emp_ids)
        ).distinct()
        
    elif hasattr(queryset.model, 'project'): 
        return queryset.filter(project_id__in=allowed_project_ids).distinct()

    elif hasattr(queryset.model, 'employee'): 
        project_emp_ids = []
        if ProjectAllocation:
            project_emp_ids = ProjectAllocation.objects.filter(
                project_id__in=allowed_project_ids, active=True
            ).values_list('employee_id', flat=True)

        return queryset.filter(
            Q(employee=emp_profile) |
            Q(employee_id__in=subordinate_ids) |
            Q(employee_id__in=project_emp_ids)
        ).distinct()

    return queryset.none()

# --- 3. CBV MIXIN (For Class Based Views) ---
class TenantScopedRBACMixin:
    rbac_module_name = None

    def dispatch(self, request, *args, **kwargs):
        if not self.rbac_module_name:
            raise ValueError("DEVELOPER ERROR: rbac_module_name must be defined.")
        check_module_access(request, self.rbac_module_name, requires_edit=(request.method in ['POST', 'PUT', 'DELETE']))
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return get_scoped_queryset(self.request, super().get_queryset(), self.rbac_module_name)