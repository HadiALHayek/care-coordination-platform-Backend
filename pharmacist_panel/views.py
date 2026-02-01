from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.utils import timezone
from django.views.decorators.http import require_POST

from api.models import Pharmacy, Prescription


def is_pharmacist(user):
    # must be authenticated AND have pharmacist_profile
    return user.is_authenticated and hasattr(user, "pharmacist_profile")


def pharmacist_login(request):
    # if already logged in as pharmacist, go dashboard directly
    if request.user.is_authenticated and is_pharmacist(request.user):
        return redirect("pharmacist_dashboard")

    if request.method == "POST":
        email = (request.POST.get("email") or "").strip().lower()
        password = request.POST.get("password") or ""

        # NOTE: CustomUser uses email as username, so username=email is OK
        user = authenticate(request, username=email, password=password)

        if user and is_pharmacist(user):
            login(request, user)
            next_url = request.GET.get("next")
            return redirect(next_url or "pharmacist_dashboard")

        messages.error(request, "Invalid pharmacist credentials")

    return render(request, "pharmacist_panel/login.html")


def pharmacist_logout(request):
    logout(request)
    return redirect("pharmacist_login")


def _ensure_pharmacy(profile, user):
    """
    Helper: auto-create pharmacy if missing and attach it to pharmacist profile.
    """
    if not profile.pharmacy:
        pharmacy_name = getattr(user, "full_name", "") or user.email

        pharmacy, _ = Pharmacy.objects.get_or_create(
            name=pharmacy_name,
            defaults={"address": "", "phone_number": ""},
        )

        profile.pharmacy = pharmacy
        profile.save(update_fields=["pharmacy"])

    return profile.pharmacy


@user_passes_test(is_pharmacist, login_url="/pharmacist_panel/login/")
def pharmacist_dashboard(request):
    profile = request.user.pharmacist_profile
    pharmacy = _ensure_pharmacy(profile, request.user)

    pending_prescriptions = (
        Prescription.objects
        .filter(pharmacy=pharmacy, status="PENDING")
        .select_related("patient", "doctor", "pharmacy")
        .prefetch_related("items")
        .order_by("-created_at")
    )

    dispensed_prescriptions = (
        Prescription.objects
        .filter(pharmacy=pharmacy, status="DISPENSED")
        .select_related("patient", "doctor", "pharmacy", "dispensed_by")
        .prefetch_related("items")
        .order_by("-dispensed_at")
    )[:50]  # "log": latest 50; adjust as desired

    return render(
        request,
        "pharmacist_panel/dashboard.html",
        {
            "pharmacy": pharmacy,
            # keep your template variable name for pending list
            "prescriptions": pending_prescriptions,
            # new variable for completed log
            "dispensed_prescriptions": dispensed_prescriptions,
        },
    )


@require_POST
@user_passes_test(is_pharmacist, login_url="/pharmacist_panel/login/")
def mark_dispensed(request, rx_id):
    profile = request.user.pharmacist_profile
    pharmacy = _ensure_pharmacy(profile, request.user)

    rx = Prescription.objects.filter(id=rx_id, pharmacy=pharmacy).first()
    if not rx:
        return render(
            request,
            "pharmacist_panel/error.html",
            {"message": "Prescription not found"},
            status=404,
        )

    if rx.status == "DISPENSED":
        messages.info(request, f"Rx #{rx.id} is already DISPENSED.")
        return redirect("pharmacist_dashboard")

    rx.status = "DISPENSED"
    rx.dispensed_at = timezone.now()
    rx.dispensed_by = request.user
    rx.save(update_fields=["status", "dispensed_at", "dispensed_by"])

    messages.success(request, f"Marked Rx #{rx.id} as DISPENSED.")
    return redirect("pharmacist_dashboard")
