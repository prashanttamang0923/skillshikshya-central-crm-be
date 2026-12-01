from django.db import migrations, models


def create_workspaces(apps, schema_editor):
    Workspace = apps.get_model('workspace', 'Workspace')
    Workspace.objects.get_or_create(slug='b2c', defaults={'name': 'B2C', 'is_default': True, 'position': 0})
    Workspace.objects.get_or_create(slug='masterclass', defaults={'name': 'Master class', 'position': 1})


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='Workspace',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('slug', models.SlugField(unique=True)),
                ('name', models.CharField(max_length=100)),
                ('is_default', models.BooleanField(default=False)),
                ('position', models.PositiveSmallIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'ordering': ['position', 'id']},
        ),
        migrations.RunPython(create_workspaces, migrations.RunPython.noop),
    ]
