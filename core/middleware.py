# C:\Users\dharminder.singh\Documents\AgencyOS\core\middleware.py

"""
Standard middleware for AgencyOS. 
Routing is handled by 'django_tenants.middleware.main.TenantMainMiddleware' 
as configured in settings.py.
"""

from django.http import HttpResponseForbidden
from django.urls import resolve
import logging

logger = logging.getLogger(__name__)

class TenantModuleAccessMiddleware:
    """
    Checks if the requested URL namespace (module) is active in the Tenant's 'active_modules' JSON configuration.
    If deactivated, returns a 403 Forbidden page styled with AgencyOS Design System.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # 1. Ensure the request is within a tenant context (not public)
        if hasattr(request, 'tenant') and request.tenant.schema_name != 'public':
            try:
                # 2. Get the current URL namespace (e.g., 'payroll', 'billing')
                resolved = resolve(request.path_info)
                app_namespace = resolved.app_name
                
                # 3. Check against tenant configuration
                if app_namespace:
                    active_modules = request.tenant.active_modules or {}
                    
                    # If the app namespace is tracked and explicitly set to False, block it.
                    if app_namespace in active_modules and not active_modules.get(app_namespace, False):
                        
                        # Apply AgencyOS Strict Palette for the error message
                        html = f"""
                        <html>
                            <body style="font-family: sans-serif; background-color: #E8F0F2; color: #072942; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0;">
                                <div style="text-align: center; background: white; padding: 40px; border-radius: 8px; border-top: 6px solid #F95C15; box-shadow: 0 4px 12px rgba(0,0,0,0.1); max-width: 500px;">
                                    <h1 style="color: #F95C15; margin-bottom: 10px;">Module Locked</h1>
                                    <p style="font-size: 1.1em; margin-bottom: 20px;">The <b>{app_namespace.capitalize()}</b> module is currently deactivated for your organization.</p>
                                    <div style="background-color: #E8F0F2; padding: 15px; border-radius: 6px; margin-bottom: 25px;">
                                        <p style="color: #286070; font-size: 0.95em; margin: 0;"><strong>Want to unlock this feature?</strong><br>Contact your AgencyOS administrator to upgrade your SaaS plan.</p>
                                    </div>
                                    <a href="/" style="display: inline-block; padding: 10px 24px; background-color: #2DBFF9; color: white; text-decoration: none; border-radius: 4px; font-weight: bold; transition: background-color 0.3s;">Return to Dashboard</a>
                                </div>
                            </body>
                        </html>
                        """
                        return HttpResponseForbidden(html)
            except Exception as e:
                logger.error(f"Error checking module access: {e}")

        # 4. Continue if allowed
        response = self.get_response(request)
        return response