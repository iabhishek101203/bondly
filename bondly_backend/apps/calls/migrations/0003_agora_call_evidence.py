from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('calls', '0002_callsession_billing_status_callsession_connected_at_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='callsession',
            name='caller_joined_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='callsession',
            name='callee_joined_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='AgoraCallEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('notice_id', models.CharField(db_index=True, max_length=128, unique=True)),
                ('event_type', models.IntegerField()),
                ('sid', models.CharField(blank=True, default='', max_length=128)),
                ('notify_ms', models.BigIntegerField(blank=True, null=True)),
                ('payload', models.JSONField(blank=True, default=dict)),
                ('processed', models.BooleanField(default=False)),
                ('received_at', models.DateTimeField(auto_now_add=True)),
                ('session', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='agora_events', to='calls.callsession')),
            ],
            options={
                'db_table': 'agora_call_events',
                'ordering': ['-received_at'],
            },
        ),
    ]
