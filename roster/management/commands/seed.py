from datetime import timedelta
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone
from roster.models import Event, Shift, VolunteerProfile, Zone

PW = "demo12345"  # synthetic demo accounts only


class Command(BaseCommand):
    help = "Create synthetic demo data"

    def handle(self, *a, **k):
        gate, food = Zone.objects.get_or_create(name="Gate")[0], Zone.objects.get_or_create(name="Food Court")[0]
        def user(name, role, zone=None, ok=True, su=False):
            u, new = User.objects.get_or_create(username=name, defaults={"is_superuser": su, "is_staff": su})
            if new: u.set_password(PW); u.save()
            VolunteerProfile.objects.get_or_create(user=u, defaults={"role": role, "zone": zone, "is_approved": ok})
        user("admin", "admin", su=True); user("olivia", "organizer"); user("zara", "zonelead", gate)
        for n in ("asha", "ben", "chitra"): user(n, "volunteer", gate)
        user("newbie", "volunteer", gate, ok=False)
        ev, _ = Event.objects.get_or_create(title="Chennai Book Fair")
        t = (timezone.now() + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
        if not Shift.objects.exists():
            Shift.objects.create(event=ev, zone=gate, role_needed="Entry desk", start=t, end=t + timedelta(hours=3), capacity=2)
            Shift.objects.create(event=ev, zone=gate, role_needed="Queue marshal", start=t + timedelta(hours=2), end=t + timedelta(hours=5), capacity=3)
            Shift.objects.create(event=ev, zone=food, role_needed="Water stall", start=t + timedelta(hours=3), end=t + timedelta(hours=6), capacity=1)
        self.stdout.write(f"Seeded. Log in as admin/olivia/zara/asha/ben/chitra/newbie, password {PW}")
        