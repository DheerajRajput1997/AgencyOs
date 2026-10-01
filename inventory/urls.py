# C:\Users\dharminder.singh\Documents\AgencyOS\inventory\urls.py

from django.urls import path
from . import views

app_name = 'inventory'

urlpatterns = [
    path('', views.asset_dashboard, name='dashboard'),
    path('setup/', views.setup_asset_type, name='setup_type'),
    path('edit-type/<int:type_id>/', views.edit_asset_type, name='edit_type'),
    path('delete-type/<int:type_id>/', views.delete_type, name='delete_type'),
    path('add/<int:type_id>/', views.add_dynamic_asset, name='add_asset'),
    
    path('bulk-action/', views.bulk_asset_action, name='bulk_action'),
    path('advanced-bulk/', views.advanced_bulk_action, name='advanced_bulk_action'), # 📌 Paste Tags
    
    path('assign/<int:asset_id>/', views.assign_asset, name='assign_asset'),
    path('return/<int:asset_id>/', views.return_asset, name='return_asset'),
    path('asset/<int:asset_id>/journey/', views.asset_journey, name='asset_journey'), # 📌 History Page
]