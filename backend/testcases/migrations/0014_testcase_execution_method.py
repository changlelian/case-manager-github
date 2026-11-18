from django.db import migrations, models


def backfill_legacy_automation(apps, schema_editor):
    TestCase = apps.get_model('testcases', 'TestCase')
    TestCase.objects.filter(type='automation').update(execution_method='automated')


class Migration(migrations.Migration):
    dependencies = [('testcases', '0013_alter_testcase_type')]

    operations = [
        migrations.AddField(
            model_name='testcase',
            name='execution_method',
            field=models.CharField(
                choices=[('manual', '人工'), ('automated', '自动化')],
                default='manual', max_length=12,
            ),
        ),
        migrations.RunPython(backfill_legacy_automation, migrations.RunPython.noop),
    ]
