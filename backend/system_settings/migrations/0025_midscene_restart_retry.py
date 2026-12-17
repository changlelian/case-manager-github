from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('system_settings', '0024_case_failure_strategy')]

    operations = [
        migrations.AlterField(
            model_name=name,
            name='failure_strategy',
            field=models.CharField(
                max_length=12, default='continue',
                choices=[('continue', '保留当前环境'), ('restart', '重启软件后继续'),
                         ('retry', '重启后重试本条'), ('stop', '停止执行任务')],
            ),
        )
        for name in ('automationplan', 'automationtask')
    ]
