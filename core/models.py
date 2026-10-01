# C:\Users\dharminder.singh\Documents\AgencyOS\core\models.py

from django.db import models
from django.db.models import JSONField
from django_tenants.models import TenantMixin, DomainMixin

def default_active_modules():
    """
    Default configuration for a new client. 
    Set modules to True/False based on your default pricing tier.
    """
    return {
        'payroll': True,
        'billing': True,
        'finance': True,
        'employees': True,
        'offboarding': True,
        'attendance': True,
        'contracts': True,
        'management': True,
        'inventory': True  # ADDED NEW INVENTORY MODULE
    }

class Client(TenantMixin):
    """
    The Tenant model: Stores company-wide metadata.
    Lives in the 'public' schema.
    """
    name = models.CharField(max_length=100)
    created_on = models.DateField(auto_now_add=True)
    
    # --- SAAS BILLING & PROVISIONING ---
    active_modules = JSONField(
        default=default_active_modules, 
        help_text="JSON mapping of active modules for this tenant."
    )
    max_users = models.PositiveIntegerField(
        default=50,
        help_text="Maximum number of active users/employees allowed for this tenant."
    )
    
    # Required by django-tenants
    auto_create_schema = True

    def __str__(self):
        return f"{self.name} (Max Users: {self.max_users})"

class Domain(DomainMixin):
    """
    The Domain model: Maps URLs (e.g., google.agencyos.com) to Tenants.
    Lives in the 'public' schema.
    """
    pass