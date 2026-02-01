from django.urls import path
from . import views

urlpatterns = [
    path("", views.pharmacist_dashboard, name="pharmacist_home"),  # ✅ add this
    path("login/", views.pharmacist_login, name="pharmacist_login"),
    path("logout/", views.pharmacist_logout, name="pharmacist_logout"),
    path("dashboard/", views.pharmacist_dashboard, name="pharmacist_dashboard"),
    path("dispense/<int:rx_id>/", views.mark_dispensed, name="pharmacist_dispense"),
]
