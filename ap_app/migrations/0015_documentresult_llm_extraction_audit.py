from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('ap_app', '0014_due_report_payment_reference_number')]

    operations = [
        migrations.AddField(
            model_name='documentresult',
            name='llm_extraction_audit',
            field=models.JSONField(blank=True, null=True),
        ),
    ]
