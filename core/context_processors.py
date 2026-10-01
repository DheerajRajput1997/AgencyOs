# C:\Users\dharminder.singh\Documents\AgencyOS\core\context_processors.py

from django.db import connection
from management.models import UserModulePermission

def module_permissions(request):
    """
    Injects a 'module_perms' dictionary into all templates.
    SAFEGUARD: Ignores the Public schema to prevent crashes.
    """
    # 📌 SECURITY GATE: Never query tenant-only tables on the Public schema
    if connection.schema_name == 'public' or not request.user.is_authenticated:
        return {'module_perms': {}}

    try:
        # Fetch all permissions for the current user in this isolated tenant
        perms = UserModulePermission.objects.filter(user=request.user)
        perm_dict = {p.module_name: p.access_level for p in perms}
    except Exception:
        # Fallback if tables are missing during schema creation
        perm_dict = {}

    return {
        'module_perms': perm_dict
    }