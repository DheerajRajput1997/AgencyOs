# C:\Users\dharminder.singh\Documents\AgencyOS\core\urls.py

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from . import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    
    # --- Authentication (Login/Logout) ---
    path('accounts/', include('django.contrib.auth.urls')),
    
    # --- System Admin Tools ---
    path('permissions/', views.manage_permissions, name='manage_permissions'),
    
    # --- Existing Apps ---
    path('employees/', include('employees.urls')),
    path('clients/', include('clients.urls')),
    path('management/', include('management.urls')),
    
    # --- Finance & Expenses Module ---
    path('finance/', include('finance.urls')), 
    
    # --- Report Export ---
    path('export-report/', views.export_report, name='export_report'),

    # --- Attendance Module ---
    path('attendance/', include('attendance.urls')), 
    
    # --- PAYROLL MODULE ---
    path('payroll/', include('payroll.urls')),

    path('contracts/', include('contracts.urls')),

    # --- BILLING ENGINE ---
    path('billing/', include('billing.urls')),

    # --- OFFBOARDING ENGINE ---
    path('offboarding/', include('offboarding.urls')),
    
    # --- INVENTORY ENGINE ---
    path('inventory/', include('inventory.urls')),

    # --- GRAND OPERATIONAL SUITE ---
    path('communications/', include('communications.urls')),
    
    # 🚀 MUST BE PRESENT: This registers the entire Smart Task Engine
    path('tasks/', include('tasks.urls')),
]

# Media URL routing for document uploads
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)