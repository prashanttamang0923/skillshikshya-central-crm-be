"""The Digital Marketing role, and the Branches page right for the other roles.

Digital Marketing sees the Sales pages (leads, follow-ups, online counseling,
calls) and the Students pages (enrollments, students, batches, Teams licences),
read only. It has no money, report or setup rights, so those pages stay hidden.
Like 0010, a role that already exists (any capitalisation) is left alone.

The Branches page now needs branch.view_branch. The default roles that showed
it without that right get it here, so they still see the page.
"""

from django.contrib.auth.management import create_permissions
from django.db import migrations
from django.db.models import Q

VIEW = ['view']

NAME = 'Digital Marketing'

# "app.model" -> actions
DIGITAL_MARKETING = {
    'lead.lead': VIEW,
    'lead.leadcourseinterest': VIEW,
    'lead.leadactivity': VIEW,
    'lead.followup': VIEW,
    'lead.leadcall': VIEW,
    'lead.voicenote': VIEW,
    'lead.leadsource': VIEW,
    'lead.campaign': VIEW,
    'lead.enrollment': VIEW,
    'lead.teamsaccount': VIEW,
    'lead.teamslicence': VIEW,
    'student.student': VIEW,
    'course.coursebatch': VIEW,
    'course.batch': VIEW,
}

# role name -> branch rights this migration adds to it
ROLE_RIGHTS = {
    'Counselor': ['view_branch'],
    'Accountant': ['view_branch'],
    'Front Desk': ['view_branch'],
    'Trainer': ['view_branch'],
}


def _make_permissions(apps):
    for app_config in apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, apps=apps, verbosity=0)
        app_config.models_module = None


def add_digital_marketing(apps, schema_editor):
    _make_permissions(apps)
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')

    if not Group.objects.filter(name__iexact=NAME).exists():
        wanted = Q(pk__in=[])
        for label, actions in DIGITAL_MARKETING.items():
            app_label, model = label.split('.')
            wanted |= Q(
                content_type__app_label=app_label,
                codename__in=[f'{action}_{model}' for action in actions],
            )
        Group.objects.create(name=NAME).permissions.set(Permission.objects.filter(wanted))

    for name, codenames in ROLE_RIGHTS.items():
        group = Group.objects.filter(name__iexact=name).first()
        if group is not None:
            group.permissions.add(*Permission.objects.filter(
                content_type__app_label='branch', codename__in=codenames,
            ))


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0011_email_verified'),
        ('branch', '0001_initial'),
        ('course', '0012_batch_close_checklist'),
        ('lead', '0044_lead_visited_office'),
        ('student', '0005_branch_moves'),
    ]

    operations = [
        migrations.RunPython(add_digital_marketing, migrations.RunPython.noop),
    ]
