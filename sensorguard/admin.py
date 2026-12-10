"""Django admin registrations for SensorGuard."""

from django.contrib import admin

from sensorguard.models import Alert, InjectedEvent, Reading, Result, Rule, Run, Sensor

admin.site.register(Sensor)
admin.site.register(Run)
admin.site.register(Reading)
admin.site.register(InjectedEvent)
admin.site.register(Rule)
admin.site.register(Alert)
admin.site.register(Result)
