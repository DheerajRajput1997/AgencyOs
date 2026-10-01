# C:\Users\dharminder.singh\Documents\AgencyOS\employees\urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('list/', views.employee_list, name='employee_list'),
    path('add/', views.employee_form, name='employee_add'),
    path('edit/<int:id>/', views.employee_form, name='employee_edit'),
    path('view/<int:id>/', views.employee_detail, name='employee_detail'),

    path('compensation/<int:id>/', views.employee_compensation_edit, name='employee_compensation_edit'),

    # --- MASTER APPRAISAL ENGINE ---
    path('appraisals/', views.appraisal_dashboard, name='appraisal_dashboard'),
    path('appraisal/delete/<int:id>/', views.delete_appraisal, name='delete_appraisal'),
    path('api/appraisal-data/<int:id>/', views.get_employee_appraisal_data, name='api_appraisal_data'),
    
    path('bulk/appraisal/export/', views.bulk_appraisal_export, name='bulk_appraisal_export'),
    path('bulk/appraisal/import/', views.bulk_appraisal_import, name='bulk_appraisal_import'),
    
    path('bulk/employee/export/', views.bulk_employee_export, name='bulk_employee_export'),
    path('bulk/employee/import/', views.bulk_employee_import, name='bulk_employee_import'),
]