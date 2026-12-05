from django.contrib import admin
from . import models
for m in (models.Zone, models.Event, models.Shift, models.VolunteerProfile, models.Signup,
          models.Announcement, models.AuditLog):
    admin.site.register(m)