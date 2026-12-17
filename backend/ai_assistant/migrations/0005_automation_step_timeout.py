from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('ai_assistant', '0004_midscene_model')]

    operations = [
        migrations.AddField(
            model_name='aimodelconfig',
            name='step_timeout_seconds',
            field=models.PositiveIntegerField(default=300),
        ),
    ]
