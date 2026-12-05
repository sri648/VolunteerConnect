import json
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from . import services as svc
from .models import Announcement, AuditLog, Event, Shift, Signup, VolunteerProfile, Zone


@login_required
@ensure_csrf_cookie
def home(request):
    return render(request, "roster/home.html", {"role": svc.role_of(request.user)})


@login_required
def audit_page(request):
    svc.require(request.user, "organizer", "admin")
    return render(request, "roster/audit.html", {"logs": AuditLog.objects.select_related("actor")[:200]})


@login_required
def api_state(request):
    """Server-side filtering: ?q=text&zone=id"""
    user, role = request.user, svc.role_of(request.user)
    qs = Shift.objects.select_related("event", "zone").annotate(
        filled=Count("signups", filter=Q(signups__status="confirmed")))
    q, zone = request.GET.get("q", "").strip(), request.GET.get("zone", "")
    if q: qs = qs.filter(Q(event__title__icontains=q) | Q(role_needed__icontains=q))
    if zone.isdigit(): qs = qs.filter(zone_id=int(zone))
    mine = {}
    prof = getattr(user, "profile", None)
    if prof:
        mine = {s.shift_id: {"id": s.id, "status": s.status} for s in prof.signups.exclude(status="withdrawn")}
    shifts = [{"id": s.id, "event": s.event.title, "zone": s.zone.name, "role": s.role_needed,
               "start": s.start.isoformat(), "end": s.end.isoformat(), "capacity": s.capacity,
               "filled": s.filled, "mine": mine.get(s.id)} for s in qs]
    pending = []
    if role in ("zonelead", "admin"):
        p = VolunteerProfile.objects.filter(is_approved=False, role="volunteer").select_related("user", "zone")
        if role == "zonelead": p = p.filter(zone_id=prof.zone_id)
        pending = [{"id": x.id, "name": x.user.username, "zone": x.zone.name if x.zone else "-"} for x in p]
    return JsonResponse({
        "server_time": timezone.now().isoformat(), "role": role, "approved": bool(prof and prof.is_approved) or role == "admin",
        "shifts": shifts, "pending": pending,
        "zones": [{"id": z.id, "name": z.name} for z in Zone.objects.all()],
        "events": [{"id": e.id, "title": e.title} for e in Event.objects.all()] if role in ("organizer", "admin") else [],
        "announcements": [{"message": a.message, "at": a.created_at.isoformat()} for a in Announcement.objects.all()[:5]],
    })


def _body(request):
    try: return json.loads(request.body or "{}")
    except ValueError: return {}


def _run(fn):
    """Maps domain errors to safe JSON responses."""
    try:
        return JsonResponse({"ok": True, "result": fn()})
    except PermissionDenied:
        return JsonResponse({"ok": False, "error": "You are not allowed to do that."}, status=403)
    except svc.ShiftFull:
        return JsonResponse({"ok": False, "error": "This shift is full."}, status=409)
    except svc.OverlapError:
        return JsonResponse({"ok": False, "error": "This clashes with a shift you already confirmed."}, status=409)
    except svc.RuleError as e:
        return JsonResponse({"ok": False, "error": str(e)}, status=400)
    except (Shift.DoesNotExist, Signup.DoesNotExist, VolunteerProfile.DoesNotExist, Event.DoesNotExist, Zone.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"ok": False, "error": "Invalid request."}, status=400)


def _api(view):
    return login_required(require_POST(view))  # login redirect for anonymous; POST only


@_api
def api_signup(request): return _run(lambda: svc.signup_for_shift(request.user, int(_body(request).get("shift"))))
@_api
def api_withdraw(request): return _run(lambda: svc.withdraw(request.user, int(_body(request).get("signup"))))
@_api
def api_capacity(request):
    b = _body(request); return _run(lambda: svc.change_capacity(request.user, int(b["shift"]), int(b["capacity"])))
@_api
def api_approve(request): return _run(lambda: svc.approve_volunteer(request.user, int(_body(request).get("profile"))) or "approved")
@_api
def api_announce(request): return _run(lambda: svc.announce(request.user, str(_body(request).get("message", ""))).pk)
@_api
def api_create_shift(request):
    b = _body(request)
    def go():
        mk = lambda k: timezone.make_aware(parse_datetime(b[k])) if timezone.is_naive(parse_datetime(b[k])) else parse_datetime(b[k])
        return svc.create_shift(request.user, Event.objects.get(pk=int(b["event"])), Zone.objects.get(pk=int(b["zone"])),
                                str(b["role"])[:50], mk("start"), mk("end"), int(b["capacity"])).pk
    return _run(go)