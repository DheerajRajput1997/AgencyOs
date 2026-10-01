from django.urls import path
from . import views

urlpatterns = [
    path('', views.resignation_list, name='offboarding_list'),
    path('initiate/', views.resignation_create, name='offboarding_create'),
    path('<int:id>/', views.resignation_detail, name='offboarding_detail'),
    path('task/toggle/<int:task_id>/', views.toggle_exit_task, name='toggle_exit_task'),
]