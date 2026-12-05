from django.urls import path
from . import views as v
urlpatterns = [
    path("", v.home, name="home"),
    path("audit/", v.audit_page, name="audit"),
    path("api/state/", v.api_state, name="api_state"),
    path("api/signup/", v.api_signup, name="api_signup"),
    path("api/withdraw/", v.api_withdraw, name="api_withdraw"),
    path("api/shift/", v.api_create_shift, name="api_create_shift"),
    path("api/capacity/", v.api_capacity, name="api_capacity"),
    path("api/approve/", v.api_approve, name="api_approve"),
    path("api/announce/", v.api_announce, name="api_announce"),
]