from django.urls import path

from . import views

urlpatterns = [
    path('<int:project_id>/', views.board, name='board'),
    path('<int:project_id>/tasks/new/', views.task_form, name='task_create'),
    path('<int:project_id>/tasks/<int:pk>/', views.task_form, name='task_edit'),
    path(
        '<int:project_id>/tasks/<int:pk>/delete/',
        views.task_delete,
        name='task_delete',
    ),
]
