# C:\Users\dharminder.singh\Documents\AgencyOS\communications\urls.py

from django.urls import path
from . import views

urlpatterns = [
    # The Unified Dashboard
    path('inbox/', views.unified_inbox, name='unified_inbox'),
    
    # OAuth Gateways
    path('connect/google/', views.oauth_connect_google, name='oauth_connect_google'),
    path('callback/google/', views.oauth_callback_google, name='oauth_callback_google'),
    
    path('connect/microsoft/', views.oauth_connect_microsoft, name='oauth_connect_microsoft'),
    path('callback/microsoft/', views.oauth_callback_microsoft, name='oauth_callback_microsoft'),
    
    # Account Management
    path('disconnect/<int:account_id>/', views.disconnect_account, name='disconnect_account'),
]