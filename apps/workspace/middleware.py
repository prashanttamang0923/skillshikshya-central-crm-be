from apps.workspace.context import default_workspace_id, reset_workspace, set_workspace


class WorkspaceMiddleware:
    """API requests start in the default workspace.

    The sign-in step moves them to the workspace the app asks for in the
    X-Workspace header (apps.account.authentication). Other pages (Django
    admin) see every workspace.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith('/api/'):
            return self.get_response(request)
        token = set_workspace(default_workspace_id())
        try:
            return self.get_response(request)
        finally:
            reset_workspace(token)
