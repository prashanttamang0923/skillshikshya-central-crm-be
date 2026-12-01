from rest_framework import serializers

from apps.workspace.models import Workspace


class WorkspaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Workspace
        fields = ['id', 'slug', 'name', 'is_default']
