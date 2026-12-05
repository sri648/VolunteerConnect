from django.conf import settings
from django.db import models

ROLES = [("volunteer", "Volunteer"), ("organizer", "Organizer"), ("zonelead", "Zone Lead"), ("admin", "Administrator")]


class Zone(models.Model):
    name = models.CharField(max_length=60, unique=True)
    def __str__(self): return self.name


class Event(models.Model):
    title = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.title


class Shift(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    zone = models.ForeignKey(Zone, on_delete=models.PROTECT)
    role_needed = models.CharField(max_length=50)
    start = models.DateTimeField()
    end = models.DateTimeField()
    capacity = models.PositiveIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start", "id"]
        constraints = [models.CheckConstraint(check=models.Q(end__gt=models.F("start")), name="shift_end_after_start")]

    @property
    def confirmed_count(self): return self.signups.filter(status="confirmed").count()


class VolunteerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=12, choices=ROLES, default="volunteer")
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.SET_NULL)
    is_approved = models.BooleanField(default=False)
    def __str__(self): return f"{self.user.username} ({self.role})"


class Signup(models.Model):
    STATUS = [("confirmed", "Confirmed"), ("withdrawn", "Withdrawn"), ("waitlisted", "Waitlisted")]
    volunteer = models.ForeignKey(VolunteerProfile, on_delete=models.CASCADE, related_name="signups")
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="signups")
    status = models.CharField(max_length=12, choices=STATUS, default="confirmed")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["volunteer", "shift"], condition=models.Q(status="confirmed"),
                                               name="one_active_signup_per_shift")]


class Attendance(models.Model):
    signup = models.OneToOneField(Signup, on_delete=models.CASCADE)
    checked_in_at = models.DateTimeField(null=True, blank=True)


class Announcement(models.Model):
    message = models.CharField(max_length=240)
    shift = models.ForeignKey(Shift, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ["-created_at"]


class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=40)
    object_type = models.CharField(max_length=40)
    object_id = models.IntegerField(null=True)
    old_value = models.CharField(max_length=200, blank=True)
    new_value = models.CharField(max_length=200, blank=True)
    result = models.CharField(max_length=120)
    timestamp = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ["-timestamp", "-id"]