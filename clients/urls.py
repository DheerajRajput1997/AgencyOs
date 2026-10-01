from django.urls import path
from . import views

urlpatterns = [
    # Clients
    path('clients/', views.client_list, name='client_list'),
    path('clients/add/', views.client_form, name='client_add'),
    path('clients/edit/<int:id>/', views.client_form, name='client_edit'),

    # Projects
    path('projects/', views.project_list, name='project_list'),
    path('projects/add/', views.project_form, name='project_add'),
    path('projects/edit/<int:id>/', views.project_form, name='project_edit'),
    
    # Resources
    path('projects/view/<int:id>/', views.project_detail, name='project_detail'),
]