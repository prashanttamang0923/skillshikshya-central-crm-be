"""Call balances: each user has one per workspace (CallBalance rows).

User.call_seconds_balance reads the current workspace's balance, so most code
never sees the rows.
"""
from django.db.models import IntegerField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce

from apps.callminutes.models import CallBalance
from apps.workspace.context import workspace_or_default


def balance_of(user):
    """Seconds left for the user in the current workspace (0 when none)."""
    return CallBalance.objects.filter(user=user).values_list('seconds', flat=True).first() or 0


def locked_balance(user):
    """The user's balance row in the current workspace, locked for update.

    Call inside transaction.atomic().
    """
    CallBalance.objects.get_or_create(user_id=user.pk, workspace_id=workspace_or_default())
    return CallBalance.objects.select_for_update().get(user_id=user.pk)


def set_balance(user, seconds):
    """Set the user's balance in the current workspace (tests, admin fixes)."""
    CallBalance.objects.update_or_create(
        user_id=user.pk, workspace_id=workspace_or_default(), defaults={'seconds': seconds},
    )


def balance_subquery():
    """For annotating users with their balance in the current workspace."""
    rows = CallBalance.objects.filter(user=OuterRef('pk')).values('seconds')[:1]
    return Coalesce(Subquery(rows), Value(0), output_field=IntegerField())
