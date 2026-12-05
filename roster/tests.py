import json, threading
from datetime import timedelta
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import TestCase, TransactionTestCase, Client
from django.utils import timezone
from . import services as svc
from .models import AuditLog, Event, Shift, Signup, VolunteerProfile, Zone

T0 = timezone.now().replace(minute=0, second=0, microsecond=0) + timedelta(days=1)


def mkuser(name, role="volunteer", zone=None, ok=True):
    u = User.objects.create_user(name, password="pw12345678")
    VolunteerProfile.objects.create(user=u, role=role, zone=zone, is_approved=ok)
    return u


class Base(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name="Gate"); self.other = Zone.objects.create(name="Food")
        self.ev = Event.objects.create(title="Fair")
        self.a, self.b = mkuser("a", zone=self.zone), mkuser("b", zone=self.zone)
        self.org = mkuser("org", "organizer"); self.lead = mkuser("lead", "zonelead", self.zone)
        self.s1 = self.shift(0, 3, 1)

    def shift(self, h0, h1, cap):
        return Shift.objects.create(event=self.ev, zone=self.zone, role_needed="x",
                                    start=T0 + timedelta(hours=h0), end=T0 + timedelta(hours=h1), capacity=cap)

    def post(self, user, url, data):
        c = Client(); c.force_login(user)
        return c.post(url, json.dumps(data), content_type="application/json")


class RuleTests(Base):
    def test_01_signup_ok(self):
        self.assertEqual(svc.signup_for_shift(self.a, self.s1.id), "created"); self.assertEqual(self.s1.confirmed_count, 1)
    def test_02_unapproved_rejected(self):
        u = mkuser("n", ok=False)
        with self.assertRaises(PermissionDenied): svc.signup_for_shift(u, self.s1.id)
    def test_03_full_rejected(self):
        svc.signup_for_shift(self.a, self.s1.id)
        with self.assertRaises(svc.ShiftFull): svc.signup_for_shift(self.b, self.s1.id)
    def test_04_overlap_rejected(self):
        svc.signup_for_shift(self.a, self.s1.id); s2 = self.shift(2, 5, 3)
        with self.assertRaises(svc.OverlapError): svc.signup_for_shift(self.a, s2.id)
    def test_05_adjacent_allowed(self):
        svc.signup_for_shift(self.a, self.s1.id); s2 = self.shift(3, 6, 3)
        self.assertEqual(svc.signup_for_shift(self.a, s2.id), "created")
    def test_06_duplicate_idempotent(self):
        svc.signup_for_shift(self.a, self.s1.id)
        self.assertEqual(svc.signup_for_shift(self.a, self.s1.id), "already"); self.assertEqual(self.s1.confirmed_count, 1)
    def test_07_withdraw_frees_seat(self):
        svc.signup_for_shift(self.a, self.s1.id); s = Signup.objects.get()
        svc.withdraw(self.a, s.id); self.assertEqual(svc.signup_for_shift(self.b, self.s1.id), "created")
    def test_08_withdraw_other_denied(self):
        svc.signup_for_shift(self.a, self.s1.id); s = Signup.objects.get()
        with self.assertRaises(PermissionDenied): svc.withdraw(self.b, s.id)
    def test_09_capacity_cut_waitlists_latest_and_keeps_history(self):
        s = self.shift(10, 12, 2); svc.signup_for_shift(self.a, s.id); svc.signup_for_shift(self.b, s.id)
        self.assertEqual(svc.change_capacity(self.org, s.id, 1), 1)
        self.assertEqual(Signup.objects.get(volunteer=self.b.profile, shift=s).status, "waitlisted")
        self.assertEqual(Signup.objects.get(volunteer=self.a.profile, shift=s).status, "confirmed")
        self.assertTrue(AuditLog.objects.filter(action="auto_waitlist").exists())
    def test_10_audit_for_accept_and_reject(self):
        svc.signup_for_shift(self.a, self.s1.id)
        with self.assertRaises(svc.ShiftFull): svc.signup_for_shift(self.b, self.s1.id)
        res = set(AuditLog.objects.filter(action="signup").values_list("result", flat=True))
        self.assertEqual(res, {"accepted", "rejected: full"})
    def test_11_zone_lead_cannot_approve_other_zone(self):
        o = User.objects.create_user("o"); p = VolunteerProfile.objects.create(user=o, zone=self.other)
        with self.assertRaises(PermissionDenied): svc.approve_volunteer(self.lead, p.id)
    def test_12_zone_lead_approves_own_zone(self):
        o = User.objects.create_user("o"); p = VolunteerProfile.objects.create(user=o, zone=self.zone)
        svc.approve_volunteer(self.lead, p.id); p.refresh_from_db(); self.assertTrue(p.is_approved)


class ApiTests(Base):
    def test_13_state_requires_login(self):
        self.assertEqual(Client().get("/api/state/").status_code, 302)
    def test_14_volunteer_cannot_create_shift(self):
        r = self.post(self.a, "/api/shift/", {"event": self.ev.id, "zone": self.zone.id, "role": "x",
                      "start": "2030-01-01T10:00", "end": "2030-01-01T12:00", "capacity": 2})
        self.assertEqual(r.status_code, 403)
    def test_15_organizer_creates_shift(self):
        r = self.post(self.org, "/api/shift/", {"event": self.ev.id, "zone": self.zone.id, "role": "x",
                      "start": "2030-01-01T10:00", "end": "2030-01-01T12:00", "capacity": 2})
        self.assertEqual(r.status_code, 200); self.assertEqual(Shift.objects.count(), 2)
    def test_16_volunteer_cannot_change_capacity(self):
        self.assertEqual(self.post(self.a, "/api/capacity/", {"shift": self.s1.id, "capacity": 9}).status_code, 403)
    def test_17_api_signup_full_gives_409(self):
        self.post(self.a, "/api/signup/", {"shift": self.s1.id})
        self.assertEqual(self.post(self.b, "/api/signup/", {"shift": self.s1.id}).status_code, 409)
    def test_18_get_on_post_endpoint_blocked(self):
        c = Client(); c.force_login(self.a); self.assertEqual(c.get("/api/signup/").status_code, 405)
    def test_19_state_filter(self):
        c = Client(); c.force_login(self.a)
        self.assertEqual(len(c.get("/api/state/?q=nomatch").json()["shifts"]), 0)
    def test_20_db_constraint_blocks_duplicate_confirmed(self):
        from django.db import IntegrityError, transaction
        Signup.objects.create(volunteer=self.a.profile, shift=self.s1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Signup.objects.create(volunteer=self.a.profile, shift=self.s1)


class RaceTest(TransactionTestCase):
    """Last-seat race. Uses threads; on SQLite writes serialise, PostgreSQL gives true row locks."""
    def test_last_seat_only_one_wins(self):
        z = Zone.objects.create(name="G"); ev = Event.objects.create(title="E")
        s = Shift.objects.create(event=ev, zone=z, role_needed="x", start=T0, end=T0 + timedelta(hours=2), capacity=1)
        users = [mkuser(f"u{i}", zone=z) for i in range(4)]; wins = []
        def go(u):
            try: svc.signup_for_shift(u, s.id); wins.append(u.username)
            except Exception: pass
            finally: connection.close()
        ts = [threading.Thread(target=go, args=(u,)) for u in users]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertLessEqual(Signup.objects.filter(shift=s, status="confirmed").count(), 1)