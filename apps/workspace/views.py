from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.global_config.permissions import OPEN, reads
from apps.workspace.models import Workspace
from apps.workspace.serializers import WorkspaceSerializer


@api_view(['GET'])
@permission_classes([IsAuthenticated, reads(OPEN)])
def workspace_list(request):
    """Every workspace, for picking which ones a user may open (Users › Edit)."""
    return Response(WorkspaceSerializer(Workspace.objects.all(), many=True).data)
