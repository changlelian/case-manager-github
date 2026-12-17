from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('system_settings', '0023_report_deletion')]

    operations = [
        migrations.AddField(
            model_name=name,
            name='failure_strategy',
            field=models.CharField(
                max_length=12, default='continue',
                choices=[('continue', '保留当前环境'), ('restart', '重启软件后继续'), ('stop', '停止执行任务')],
            ),
        )
        for name in ('automationplan', 'automationtask')
    ]
