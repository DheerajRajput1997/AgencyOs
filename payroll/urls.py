# C:\Users\dharminder.singh\Documents\AgencyOS\payroll\urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('dashboard/', views.payroll_dashboard, name='payroll_dashboard'),
    path('run/<int:run_id>/', views.payroll_run_detail, name='payroll_run_detail'),
    path('run/<int:run_id>/export/', views.export_payroll_excel, name='export_payroll_excel'), 
    
    # --- Global Configuration ---
    path('settings/', views.payroll_settings, name='payroll_settings'),
    
    # --- Smart Components Engine ---
    path('smart-components/', views.smart_components_dashboard, name='smart_components_dashboard'),
    path('smart-components/manage/', views.smart_template_management, name='smart_template_management'),
    path('smart-components/<int:template_id>/edit/', views.smart_template_edit, name='smart_template_edit'),
    path('smart-components/<int:template_id>/delete/', views.smart_template_delete, name='smart_template_delete'),
]