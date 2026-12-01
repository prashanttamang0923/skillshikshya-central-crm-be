from django.urls import path

from apps.workspace.views import workspace_list

urlpatterns = [
    path('workspaces/', workspace_list, name='workspace_list'),
]
