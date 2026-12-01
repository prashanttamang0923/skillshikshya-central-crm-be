from celery import shared_task


@shared_task
def poll_orbitchat_leads_task(days=None):
    """New Orbit chat contacts with a phone number become leads (see services.py).

    Runs every 5 minutes over the last 2 days, and nightly over the last 30,
    for each workspace with its own Orbit chat account. Does nothing for a
    workspace while its switch on Settings › Orbit chat is off.
    """
    from apps.orbitchat.services import RECENT_DAYS, run_sync
    from apps.workspace.context import use_workspace
    from apps.workspace.models import Workspace

    results = {}
    for workspace in Workspace.objects.all():
        with use_workspace(workspace.id):
            results[workspace.slug] = run_sync(days=days or RECENT_DAYS)
    return results
