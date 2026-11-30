from django.urls import path

from . import views

urlpatterns = [
    path('', views.project_list, name='project_list'),
    path('new/', views.project_create, name='project_create'),
    path('join/', views.project_join, name='project_join'),
    path('<int:pk>/members/', views.members, name='project_members'),
    path(
        '<int:pk>/members/<int:user_id>/remove/',
        views.member_remove,
        name='member_remove',
    ),
    path('<int:pk>/delete/', views.project_delete, name='project_delete'),
]
