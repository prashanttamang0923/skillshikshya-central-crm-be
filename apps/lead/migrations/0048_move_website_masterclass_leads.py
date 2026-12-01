"""Move the website's master class leads from B2C to Master class.

Until the website named a workspace, its master class form made leads in the
default workspace (B2C). Those leads (source Website, and a "Type:" line in
the notes that names Masterclass) move to Master class with their rows.

Their source and courses become Master class ones of the same name, made when
missing. Status, priority, campaign and tags become Master class ones of the
same name, or are cleared. A lead tied to a student, a batch, an invoice, a
Teams licence, an Orbit chat contact or call minutes stays where it is.
"""
from django.db import migrations
from django.db.models import Q

MASTERCLASS_NOTE = r'(^|\n)Type: [^\n]*Masterclass'


def _same_name(model, workspace, name):
    return model.objects.filter(workspace=workspace, name__iexact=name).order_by('pk').first()


class _Copies:
    """Master class twins of B2C sources and courses, made once each."""

    def __init__(self, apps, workspace):
        self.apps = apps
        self.workspace = workspace
        self.sources = {}
        self.courses = {}

    def source(self, source):
        if source is None or source.workspace_id == self.workspace.pk:
            return source
        if source.pk not in self.sources:
            LeadSource = self.apps.get_model('lead', 'LeadSource')
            self.sources[source.pk] = _same_name(LeadSource, self.workspace, source.name) or LeadSource.objects.create(
                workspace=self.workspace, name=source.name, description=source.description,
                is_active=source.is_active, is_protected=source.is_protected, branch_id=source.branch_id,
            )
        return self.sources[source.pk]

    def course(self, course):
        if course is None or course.workspace_id == self.workspace.pk:
            return course
        if course.pk not in self.courses:
            Course = self.apps.get_model('course', 'Course')
            CourseCategory = self.apps.get_model('course', 'CourseCategory')
            twin = _same_name(Course, self.workspace, course.name)
            if twin is None:
                twin = Course.objects.create(
                    workspace=self.workspace, name=course.name, course_type=course.course_type,
                    full_amount=course.full_amount, one_time_payment_discount=course.one_time_payment_discount,
                    syllabus=course.syllabus, remarks=course.remarks, branch_id=course.branch_id,
                    created_by_id=course.created_by_id,
                )
                for category in course.categories.all():
                    twin.categories.add(
                        _same_name(CourseCategory, self.workspace, category.name)
                        or CourseCategory.objects.create(workspace=self.workspace, name=category.name)
                    )
            self.courses[course.pk] = twin
        return self.courses[course.pk]


def _leads_to_move(apps, default):
    Lead = apps.get_model('lead', 'Lead')
    Enrollment = apps.get_model('lead', 'Enrollment')
    TeamsLicence = apps.get_model('lead', 'TeamsLicence')
    Student = apps.get_model('student', 'Student')
    Invoice = apps.get_model('invoices', 'Invoice')
    OrbitChatContact = apps.get_model('orbitchat', 'OrbitChatContact')
    CallMinutesTransaction = apps.get_model('callminutes', 'CallMinutesTransaction')

    tied = [
        Student.objects.filter(lead__isnull=False).values('lead'),
        Enrollment.objects.filter(
            Q(student__isnull=False) | Q(batch__isnull=False) | Q(current_batch__isnull=False),
        ).values('lead'),
        TeamsLicence.objects.values('enrollment__lead'),
        Invoice.objects.values('enrollment__lead'),
        OrbitChatContact.objects.filter(lead__isnull=False).values('lead'),
        CallMinutesTransaction.objects.filter(call__isnull=False).values('call__lead'),
    ]
    leads = Lead.objects.filter(workspace=default, source__name__iexact='Website', notes__regex=MASTERCLASS_NOTE)
    for rows in tied:
        leads = leads.exclude(pk__in=rows)
    return leads.order_by('pk')


def move(apps, schema_editor):
    Workspace = apps.get_model('workspace', 'Workspace')
    LeadStatus = apps.get_model('lead', 'LeadStatus')
    LeadPriority = apps.get_model('lead', 'LeadPriority')
    Campaign = apps.get_model('lead', 'Campaign')
    LeadTag = apps.get_model('lead', 'LeadTag')
    LeadCourseInterest = apps.get_model('lead', 'LeadCourseInterest')
    Enrollment = apps.get_model('lead', 'Enrollment')
    EmailLog = apps.get_model('global_config', 'EmailLog')

    target = Workspace.objects.filter(slug='masterclass').first()
    default = Workspace.objects.filter(is_default=True).first()
    if target is None or default is None or target.pk == default.pk:
        return
    copies = _Copies(apps, target)

    def named(model, row):
        return _same_name(model, target, row.name) if row is not None else None

    for lead in _leads_to_move(apps, default):
        lead.workspace = target
        lead.source = copies.source(lead.source)
        lead.primary_course = copies.course(lead.primary_course)
        lead.status = named(LeadStatus, lead.status)
        lead.priority = named(LeadPriority, lead.priority)
        lead.campaign = named(Campaign, lead.campaign)
        lead.save(update_fields=['workspace', 'source', 'primary_course', 'status', 'priority', 'campaign'])
        lead.tags.set([tag for tag in (named(LeadTag, t) for t in lead.tags.all()) if tag is not None])

        for enquiry in LeadCourseInterest.objects.filter(lead=lead):
            enquiry.course = copies.course(enquiry.course)
            enquiry.source = copies.source(enquiry.source)
            enquiry.save(update_fields=['course', 'source'])
        for enrollment in Enrollment.objects.filter(lead=lead):
            enrollment.course = copies.course(enrollment.course)
            enrollment.save(update_fields=['course'])
        EmailLog.objects.filter(Q(lead=lead) | Q(enrollment__lead=lead)).update(workspace=target)


class Migration(migrations.Migration):

    dependencies = [
        ('lead', '0047_fill_responded_and_call_followups'),
        ('workspace', '0001_initial'),
        ('course', '0013_workspaces'),
        ('global_config', '0006_workspaces'),
        ('student', '0006_workspaces'),
        ('invoices', '0007_workspaces'),
        ('orbitchat', '0004_workspaces'),
        ('callminutes', '0003_workspaces'),
    ]

    operations = [
        migrations.RunPython(move, migrations.RunPython.noop),
    ]
