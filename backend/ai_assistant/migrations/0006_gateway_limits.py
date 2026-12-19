from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('ai_assistant', '0005_automation_step_timeout')]
    operations = [
        migrations.AddField(
            model_name='aimodelconfig', name=name,
            field=models.PositiveSmallIntegerField(default=value, db_default=value),
        )
        for name, value in [('gateway_concurrency', 10), ('gateway_per_node', 1), ('gateway_queue', 100)]
    ]
