"""All business rules live here, never only in the frontend."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from .models import Announcement, AuditLog, Shift, Signup, VolunteerProfile


class ShiftFull(Exception): pass
class OverlapError(Exception): pass
class RuleError(Exception): pass


def role_of(user):
    if user.is_superuser: return "admin"
    p = getattr(user, "profile", None)
    return p.role if p else None


def log(user, action, obj, old="", new="", result="accepted"):
    AuditLog.objects.create(actor=user if getattr(user, "pk", None) else None, action=action,
                            object_type=type(obj).__name__, object_id=obj.pk, old_value=old, new_value=new, result=result)


def require(user, *roles):
    if role_of(user) not in roles:
        log(user, "forbidden", user.profile if hasattr(user, "profile") else user, result="denied: role")
        raise PermissionDenied


def signup_for_shift(user, shift_id):
    """Returns 'created' or 'already'. Raises PermissionDenied / ShiftFull / OverlapError."""
    require(user, "volunteer", "admin")
    outcome, error = None, None
    with transaction.atomic():
        shift = Shift.objects.select_for_update().get(pk=shift_id)  # row lock on PostgreSQL/MySQL
        vol = user.profile
        if not vol.is_approved:
            error = PermissionDenied; res = "denied: role not approved"
        elif Signup.objects.filter(volunteer=vol, shift=shift, status="confirmed").exists():
            outcome = "already"
        elif shift.signups.filter(status="confirmed").count() >= shift.capacity:
            error = ShiftFull; res = "rejected: full"
        elif Signup.objects.filter(volunteer=vol, status="confirmed",
                                   shift__start__lt=shift.end, shift__end__gt=shift.start).exists():
            error = OverlapError; res = "rejected: overlap"
        else:
            Signup.objects.create(volunteer=vol, shift=shift, status="confirmed")
            outcome = "created"; res = "accepted"
        if outcome != "already":
            log(user, "signup", shift, "", "confirmed" if outcome else "", res)
    if error: raise error(res)
    return outcome


def withdraw(user, signup_id):
    with transaction.atomic():
        s = Signup.objects.select_for_update().select_related("shift").get(pk=signup_id)
        if s.volunteer.user_id != user.id and role_of(user) != "admin":
            log(user, "withdraw", s.shift, result="denied: not owner"); raise PermissionDenied
        if s.status == "withdrawn": return "already"
        old = s.status; s.status = "withdrawn"; s.save()
        log(user, "withdraw", s.shift, old, "withdrawn")
    return "withdrawn"


def create_shift(user, event, zone, role_needed, start, end, capacity):
    require(user, "organizer", "admin")
    if end <= start or capacity < 1:
        log(user, "publish_shift", event, result="rejected: invalid input"); raise RuleError("End must be after start; capacity at least 1.")
    s = Shift.objects.create(event=event, zone=zone, role_needed=role_needed, start=start, end=end, capacity=capacity)
    log(user, "publish_shift", s, "", f"cap={capacity}")
    return s


def change_capacity(user, shift_id, new_cap):
    """Rule: reducing below confirmed count moves the LATEST signups to waitlist (history kept) and posts an announcement."""
    require(user, "organizer", "admin")
    if new_cap < 1: raise RuleError("Capacity must be at least 1.")
    with transaction.atomic():
        shift = Shift.objects.select_for_update().get(pk=shift_id)
        old = shift.capacity; shift.capacity = new_cap; shift.save()
        moved = 0
        confirmed = list(shift.signups.filter(status="confirmed").order_by("-created_at", "-id"))
        for s in confirmed[: max(0, len(confirmed) - new_cap)]:
            s.status = "waitlisted"; s.save(); moved += 1
            log(user, "auto_waitlist", s, "confirmed", "waitlisted", f"capacity {old}->{new_cap}")
        log(user, "change_capacity", shift, f"cap={old}", f"cap={new_cap}", f"accepted; {moved} waitlisted")
        msg = f"{shift.event.title} / {shift.role_needed}: capacity {old} -> {new_cap}."
        if moved: msg += f" {moved} volunteer(s) moved to the waitlist."
        Announcement.objects.create(message=msg, shift=shift)
    return moved


def approve_volunteer(user, profile_id):
    require(user, "zonelead", "admin")
    p = VolunteerProfile.objects.get(pk=profile_id)
    if role_of(user) == "zonelead" and p.zone_id != user.profile.zone_id:
        log(user, "approve", p, result="denied: other zone"); raise PermissionDenied
    log(user, "approve", p, "is_approved=False", "is_approved=True")
    p.is_approved = True; p.save()


def announce(user, message):
    require(user, "organizer", "admin")
    a = Announcement.objects.create(message=message[:240]); log(user, "announce", a, "", message[:100]); return a