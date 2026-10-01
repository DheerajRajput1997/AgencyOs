# C:\Users\dharminder.singh\Documents\AgencyOS\tasks\urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('dashboard/', views.task_dashboard, name='task_dashboard'),
    path('api/search-employees/', views.search_employees, name='search_employees'),
    path('create-global/', views.create_global_task, name='create_global_task'),
    
    # Detail and Operations
    path('<int:task_id>/', views.task_detail, name='task_detail'),
    path('<int:task_id>/comment/', views.add_task_comment, name='add_task_comment'),
    path('<int:task_id>/challenge-tat/', views.challenge_tat, name='challenge_tat'),
]