from django.urls import path
from . import views

urlpatterns = [
    # The Hub
    path('', views.billing_dashboard, name='billing_dashboard'),
    
    # --- MONTHLY BILLING RUN HUB ---
    path('run/', views.billing_run_list, name='billing_run_list'),
    path('run/start/<int:project_id>/<str:month_str>/', views.start_monthly_billing, name='start_monthly_billing'),
    path('run/delete/<int:worksheet_id>/', views.delete_monthly_billing, name='delete_monthly_billing'),
    
    # The Spokes (Lobbies)
    path('worksheets/', views.worksheet_list, name='worksheet_list'),
    path('configurators/', views.configurator_list, name='configurator_list'),
    
    # The Deep Dives
    path('project/<int:project_id>/config/', views.project_billing_config, name='project_billing_config'),
    path('project/<int:project_id>/create-worksheet/', views.create_worksheet, name='create_worksheet'),
    path('worksheet/<int:worksheet_id>/', views.worksheet_detail, name='worksheet_detail'),
    path('worksheet/<int:worksheet_id>/export/', views.export_worksheet_excel, name='export_worksheet_excel'),
]