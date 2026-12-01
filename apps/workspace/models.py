from django.db import models


class Workspace(models.Model):
    """A business line with its own leads, courses, students and integrations.

    B2C holds everything the CRM had before workspaces. Branches, users and
    the company details are shared by every workspace.
    """

    B2C = 'b2c'
    MASTERCLASS = 'masterclass'

    slug = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    # Rows made with no workspace in hand (old clients, jobs) go here.
    is_default = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['position', 'id']

    def __str__(self):
        return self.name
