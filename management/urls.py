from django.urls import path
from . import views

urlpatterns = [
    # 1. Dashboard & Core
    path('', views.dashboard, name='dashboard'),
    path('add/', views.add_request, name='add_request'),
    path('edit/<int:id>/', views.edit_request, name='edit_request'),

    # 2. Workflow Stages
    path('approve/<int:id>/', views.approval_view, name='approval_view'),
    path('docs/<int:id>/', views.doc_process_view, name='doc_process_view'),
    path('it-provisioning/<int:id>/', views.it_provisioning_view, name='it_provisioning_view'),
    path('final-onboarding/<int:id>/', views.final_onboarding_view, name='final_onboarding_view'),

    # 3. Documents & Extras
    path('sow/<int:id>/', views.sow_pdf, name='sow_pdf'),

    # 4. NEW: Sync to Employee Master
    path('sync-employee/<int:request_id>/', views.sync_to_employee_master, name='sync_employee'),
]