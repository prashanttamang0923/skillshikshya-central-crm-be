"""The workspace the current request or job works in.

Scoped models (apps.workspace.scoping) read it when a query runs. None means
no workspace is picked: queries see every workspace. Every API request has
one (the default until the signed-in user picks another, see
apps.account.authentication). Jobs and shell sessions start with None and
pick one with `use_workspace` when they make or send something.
"""
import contextvars
from contextlib import contextmanager

_current = contextvars.ContextVar('workspace_id', default=None)

HEADER = 'HTTP_X_WORKSPACE'


def current_workspace_id():
    return _current.get()


def set_workspace(workspace_id):
    """Pick a workspace for the rest of this request; returns the token to undo it."""
    return _current.set(workspace_id)


def reset_workspace(token):
    _current.reset(token)


@contextmanager
def use_workspace(workspace_id):
    token = _current.set(workspace_id)
    try:
        yield
    finally:
        _current.reset(token)


_default_id = None


def default_workspace_id():
    """The default workspace (B2C). Its id never changes, so it is kept per process."""
    global _default_id
    if _default_id is None:
        from apps.workspace.models import Workspace

        ws = Workspace.objects.filter(is_default=True).values_list('id', flat=True).first()
        if ws is None:
            ws = Workspace.objects.get_or_create(
                slug=Workspace.B2C, defaults={'name': 'B2C', 'is_default': True},
            )[0].id
        _default_id = ws
    return _default_id


def workspace_for_new_row():
    """The workspace a new row belongs to: the current one, else the default."""
    return current_workspace_id() or default_workspace_id()


def workspace_or_default():
    return current_workspace_id() or default_workspace_id()
