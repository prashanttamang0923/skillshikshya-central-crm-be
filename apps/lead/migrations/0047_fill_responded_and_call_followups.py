# Fills the fields 0046 added. Kept apart from 0046 so the new indexes exist
# before rows are written (Postgres can't add an index in the same transaction
# as pending foreign key checks).
from datetime import timedelta

from django.db import migrations
from django.db.models import Min
from django.utils import timezone

REMINDER_BEFORE = timedelta(hours=1)
# An enquiry staff added this long after the lead came in is an answer to it
# (the lead form's own course enquiry is made with the lead).
SAME_TIME = timedelta(minutes=2)


def first_answers(apps, schema_editor):
    """responded_at for existing leads: their first call, follow-up set by staff, or enquiry added later."""
    Lead = apps.get_model('lead', 'Lead')
    LeadCall = apps.get_model('lead', 'LeadCall')
    FollowUp = apps.get_model('lead', 'FollowUp')
    Enquiry = apps.get_model('lead', 'LeadCourseInterest')
    for lead_id, created_at in Lead.objects.values_list('id', 'created_at'):
        times = [
            LeadCall.objects.filter(lead_id=lead_id).aggregate(t=Min('call_timestamp'))['t'],
            FollowUp.objects.filter(
                lead_id=lead_id, created_by__isnull=False, enrollment__isnull=True,
            ).aggregate(t=Min('created_at'))['t'],
            Enquiry.objects.filter(
                lead_id=lead_id, created_by__isnull=False, created_at__gt=created_at + SAME_TIME,
            ).aggregate(t=Min('created_at'))['t'],
        ]
        times = [t for t in times if t is not None]
        if times:
            Lead.objects.filter(pk=lead_id).update(responded_at=min(times))


def calls_to_followups(apps, schema_editor):
    """A follow-up for each lead whose latest call set a next follow-up."""
    Lead = apps.get_model('lead', 'Lead')
    LeadCall = apps.get_model('lead', 'LeadCall')
    FollowUp = apps.get_model('lead', 'FollowUp')
    now = timezone.now()
    for lead in Lead.objects.filter(calls__next_followup_at__isnull=False).distinct().select_related(
        'assigned_counselor',
    ):
        call = LeadCall.objects.filter(lead=lead).order_by('-call_timestamp', '-id').first()
        if call is None or call.next_followup_at is None or FollowUp.objects.filter(call=call).exists():
            continue
        counselor = lead.assigned_counselor
        owner = call.created_by_id
        if counselor is not None and counselor.is_active and (
            call.branch_id is None or counselor.branch_id in (None, call.branch_id)
        ):
            owner = counselor.pk
        when = call.next_followup_at
        FollowUp.objects.create(
            lead=lead, call=call, scheduled_at=when, reminder_at=when - REMINDER_BEFORE,
            reminder_sent=when - REMINDER_BEFORE <= now, assigned_to_id=owner,
            purpose=(call.next_action or '').strip() or None, branch_id=call.branch_id,
            created_by_id=call.created_by_id, status='pending',
        )
        nxt = FollowUp.objects.filter(lead=lead, status='pending').aggregate(t=Min('scheduled_at'))['t']
        Lead.objects.filter(pk=lead.pk).update(next_followup_at=nxt)


def drop_call_followups(apps, schema_editor):
    apps.get_model('lead', 'FollowUp').objects.filter(call__isnull=False).delete()




class Migration(migrations.Migration):

    dependencies = [
        ('lead', '0046_responded_and_call_followups'),
    ]

    operations = [
        migrations.RunPython(first_answers, migrations.RunPython.noop),
        migrations.RunPython(calls_to_followups, drop_call_followups),
    ]
