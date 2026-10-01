# C:\Users\dharminder.singh\Documents\AgencyOS\contracts\urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('', views.contract_dashboard, name='contract_dashboard'),
    path('renew/<int:id>/', views.renew_contract, name='renew_contract'),
    path('export/', views.export_contracts, name='export_contracts'),
    
    # --- NEW ENDPOINTS: Document Lineage, Edit, & Deletion ---
    path('edit/<int:id>/', views.edit_contract, name='edit_contract'),
    path('delete/<int:id>/', views.delete_contract, name='delete_contract'),
    path('journey/<int:id>/', views.contract_journey_api, name='contract_journey_api'),
]