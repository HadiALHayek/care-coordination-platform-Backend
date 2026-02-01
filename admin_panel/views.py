from datetime import datetime

from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import user_passes_test
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction

from api.models import (
    CustomUser,
    DoctorProfile,
    PatientProfile,
    AuditLog,
    Pharmacy,
    PharmacistProfile,
    BlogPost,  # ✅ Blog model imported from api/models.py
)

# ✅ Allowed Syrian governorates (single source of truth)
SYRIA_GOVERNORATES = [
    "Damascus",
    "Rif Dimashq",
    "Aleppo",
    "Homs",
    "Hama",
    "Latakia",
    "Tartus",
    "Idlib",
    "Deir ez-Zor",
    "Al-Hasakah",
    "Raqqa",
    "Daraa",
    "As-Suwayda",
    "Quneitra",
]
SYRIA_GOVERNORATES_SET = set(SYRIA_GOVERNORATES)


def is_admin(user):
    return user.is_superuser


def admin_login(request):
    if request.method == "POST":
        email = request.POST.get("email")
        password = request.POST.get("password")
        user = authenticate(request, username=email, password=password)

        if user and user.is_superuser:
            login(request, user)
            return redirect("admin_dashboard")

        messages.error(request, "Invalid admin credentials")

    return render(request, "admin_panel/login.html")


def admin_logout(request):
    logout(request)
    return redirect("admin_login")


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def dashboard(request):
    return render(
        request,
        "admin_panel/dashboard.html",
        {
            "doctor_count": DoctorProfile.objects.count(),
            "patient_count": PatientProfile.objects.count(),
            "log_count": AuditLog.objects.count(),
            "blog_count": BlogPost.objects.count(),  # ✅ show blog count
        },
    )


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def list_doctors(request):
    doctors = DoctorProfile.objects.select_related("user").all()
    return render(request, "admin_panel/doctors.html", {"doctors": doctors})


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def list_patients(request):
    patients = PatientProfile.objects.select_related("user").all()
    return render(request, "admin_panel/patients.html", {"patients": patients})


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def activity_logs(request):
    logs = AuditLog.objects.select_related("actor", "patient").order_by("-timestamp")
    return render(request, "admin_panel/logs.html", {"logs": logs})


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def doctor_activity_logs(request, doctor_id):
    doctor = CustomUser.objects.get(id=doctor_id)

    logs = (
        AuditLog.objects.filter(actor=doctor)
        .select_related("patient")
        .order_by("-timestamp")
    )

    return render(
        request,
        "admin_panel/doctor_logs.html",
        {
            "doctor": doctor,
            "logs": logs,
        },
    )


def get_patient(user1, user2):
    """
    Return whichever user is the patient.
    """
    if hasattr(user1, "patient_profile"):
        return user1
    if hasattr(user2, "patient_profile"):
        return user2
    return None  # doctor ↔ doctor


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def audit_logs_full(request):
    logs = AuditLog.objects.select_related("actor", "patient").order_by("-timestamp")
    action_choices = AuditLog.ACTION_TYPES

    # Filters
    q = request.GET.get("q")
    action = request.GET.get("action")
    doctor_id = request.GET.get("doctor_id")
    patient_id = request.GET.get("patient_id")

    if q:
        logs = logs.filter(metadata__icontains=q)

    if action:
        logs = logs.filter(action=action)

    if doctor_id:
        logs = logs.filter(actor__id=doctor_id)

    if patient_id:
        logs = logs.filter(patient__id=patient_id)

    # Pagination
    paginator = Paginator(logs, 25)  # 25 logs per page
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    # Keep filters in pagination links
    query_params = "".join(
        f"&{key}={value}" for key, value in request.GET.items() if key != "page"
    )

    return render(
        request,
        "admin_panel/logs_full.html",
        {
            "logs": page_obj.object_list,
            "page_obj": page_obj,
            "action_choices": action_choices,
            "query_params": query_params,
        },
    )


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def patient_activity_logs(request, patient_id):
    patient = (
        PatientProfile.objects.select_related("user")
        .filter(user_id=patient_id)
        .first()
    )

    if not patient:
        return render(
            request,
            "admin_panel/error.html",
            {"message": "Patient not found."},
            status=404,
        )

    logs = AuditLog.objects.filter(patient_id=patient.user.id).order_by("-timestamp")

    return render(
        request,
        "admin_panel/patient_logs.html",
        {"patient": patient, "logs": logs},
    )


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def add_doctor(request):
    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        specialization = request.POST.get("specialization", "").strip()

        # ✅ NEW fields
        gender = request.POST.get("gender", "").strip() or None
        date_of_birth_str = request.POST.get("date_of_birth", "").strip() or None
        phone_number = request.POST.get("phone_number", "").strip() or None
        clinic_phone_number = request.POST.get("clinic_phone_number", "").strip() or None
        clinic_address = request.POST.get("clinic_address", "").strip() or None
        certifications = request.POST.get("certifications", "").strip() or None

        # basic validation
        if not full_name or not email or not password:
            messages.error(request, "Full name, email, and password are required.")
            return render(request, "admin_panel/add_doctor.html")

        if CustomUser.objects.filter(email=email).exists():
            messages.error(request, "A user with this email already exists.")
            return render(request, "admin_panel/add_doctor.html")

        # ✅ validate governorate (if set)
        if clinic_address and clinic_address not in SYRIA_GOVERNORATES_SET:
            messages.error(
                request, "Invalid governorate selected for clinic address."
            )
            return render(request, "admin_panel/add_doctor.html")

        # parse DOB safely (expects YYYY-MM-DD from <input type="date">)
        date_of_birth = None
        if date_of_birth_str:
            try:
                date_of_birth = datetime.strptime(date_of_birth_str, "%Y-%m-%d").date()
            except ValueError:
                messages.error(request, "Invalid date of birth format.")
                return render(request, "admin_panel/add_doctor.html")

        try:
            with transaction.atomic():
                user = CustomUser.objects.create_user(email=email, password=password)
                user.full_name = full_name
                user.save(update_fields=["full_name"])

                DoctorProfile.objects.create(
                    user=user,
                    specialization=specialization,
                    gender=gender,
                    date_of_birth=date_of_birth,
                    phone_number=phone_number,
                    clinic_phone_number=clinic_phone_number,
                    clinic_address=clinic_address,
                    certifications=certifications,
                )

            messages.success(request, "Doctor created successfully.")
            return redirect("admin_doctors")

        except Exception as e:
            messages.error(request, f"Failed to create doctor: {str(e)}")

    return render(request, "admin_panel/add_doctor.html")


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def add_pharmacist(request):
    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")

        pharmacy_name = request.POST.get("pharmacy_name", "").strip()
        phone_number = request.POST.get("phone_number", "").strip()
        address = request.POST.get("address", "").strip()

        if not full_name or not email or not password or not pharmacy_name:
            messages.error(
                request,
                "Full name, email, password, and pharmacy name are required.",
            )
            return render(request, "admin_panel/add_pharmacist.html")

        if CustomUser.objects.filter(email=email).exists():
            messages.error(request, "A user with this email already exists.")
            return render(request, "admin_panel/add_pharmacist.html")

        try:
            with transaction.atomic():
                user = CustomUser.objects.create_user(email=email, password=password)
                user.full_name = full_name
                user.save(update_fields=["full_name"])

                pharmacy, _ = Pharmacy.objects.get_or_create(
                    name=pharmacy_name,
                    defaults={"address": address, "phone_number": phone_number},
                )

                PharmacistProfile.objects.create(user=user, pharmacy=pharmacy)

            messages.success(request, "Pharmacist created successfully.")
            return redirect("admin_dashboard")

        except Exception as e:
            messages.error(request, f"Failed to create pharmacist: {str(e)}")

    return render(request, "admin_panel/add_pharmacist.html")


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def edit_doctor(request, doctor_id):
    user = get_object_or_404(CustomUser, id=doctor_id)
    profile = getattr(user, "doctor_profile", None)

    if not profile:
        messages.error(request, "Doctor profile not found.")
        return redirect("admin_doctors")

    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        specialization = request.POST.get("specialization", "").strip()

        gender = request.POST.get("gender", "").strip() or None
        dob_str = request.POST.get("date_of_birth", "").strip() or None
        phone_number = request.POST.get("phone_number", "").strip() or None
        clinic_phone_number = request.POST.get("clinic_phone_number", "").strip() or None
        clinic_address = request.POST.get("clinic_address", "").strip() or None
        certifications = request.POST.get("certifications", "").strip() or None

        # unique email check excluding this doctor
        if CustomUser.objects.filter(email=email).exclude(id=user.id).exists():
            messages.error(request, "Another user already uses this email.")
            return render(
                request, "admin_panel/edit_doctor.html", {"u": user, "p": profile}
            )

        # ✅ validate governorate (if set)
        if clinic_address and clinic_address not in SYRIA_GOVERNORATES_SET:
            messages.error(
                request, "Invalid governorate selected for clinic address."
            )
            return render(
                request, "admin_panel/edit_doctor.html", {"u": user, "p": profile}
            )

        # parse date
        date_of_birth = None
        if dob_str:
            try:
                date_of_birth = datetime.strptime(dob_str, "%Y-%m-%d").date()
            except ValueError:
                messages.error(request, "Invalid date format (use YYYY-MM-DD).")
                return render(
                    request, "admin_panel/edit_doctor.html", {"u": user, "p": profile}
                )

        try:
            with transaction.atomic():
                user.full_name = full_name or user.full_name
                user.email = email or user.email
                user.save(update_fields=["full_name", "email"])

                profile.specialization = specialization
                profile.gender = gender
                profile.date_of_birth = date_of_birth
                profile.phone_number = phone_number
                profile.clinic_phone_number = clinic_phone_number
                profile.clinic_address = clinic_address
                profile.certifications = certifications
                profile.save()

            messages.success(request, "Doctor updated successfully.")
            return redirect("admin_doctors")

        except Exception as e:
            messages.error(request, f"Failed to update doctor: {str(e)}")

    return render(request, "admin_panel/edit_doctor.html", {"u": user, "p": profile})


# ========================= BLOG MANAGEMENT =========================

@user_passes_test(is_admin, login_url="/admin-panel/login/")
def list_blogs(request):
    blogs = BlogPost.objects.order_by("-created_at")
    return render(request, "admin_panel/blogs.html", {"blogs": blogs})


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def add_blog(request):
    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()
        preview = (request.POST.get("preview") or "").strip()
        body = (request.POST.get("body") or "").strip()
        is_published = request.POST.get("is_published") == "on"

        if not title or not body:
            messages.error(request, "Title and Body are required.")
            return render(request, "admin_panel/add_blog.html")

        BlogPost.objects.create(
            title=title,
            preview=preview,
            body=body,
            is_published=is_published,
        )

        messages.success(request, "Blog post created successfully.")
        return redirect("admin_blogs")

    return render(request, "admin_panel/add_blog.html")


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def edit_blog(request, blog_id):
    blog = get_object_or_404(BlogPost, id=blog_id)

    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()
        preview = (request.POST.get("preview") or "").strip()
        body = (request.POST.get("body") or "").strip()
        is_published = request.POST.get("is_published") == "on"

        if not title or not body:
            messages.error(request, "Title and Body are required.")
            return render(request, "admin_panel/edit_blog.html", {"blog": blog})

        blog.title = title
        blog.preview = preview
        blog.body = body
        blog.is_published = is_published
        blog.save()

        messages.success(request, "Blog post updated successfully.")
        return redirect("admin_blogs")

    return render(request, "admin_panel/edit_blog.html", {"blog": blog})


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def toggle_blog_publish(request, blog_id):
    blog = get_object_or_404(BlogPost, id=blog_id)
    blog.is_published = not blog.is_published
    blog.save(update_fields=["is_published"])
    messages.success(request, "Blog publish status updated.")
    return redirect("admin_blogs")


@user_passes_test(is_admin, login_url="/admin-panel/login/")
def delete_blog(request, blog_id):
    blog = get_object_or_404(BlogPost, id=blog_id)

    if request.method == "POST":
        blog.delete()
        messages.success(request, "Blog deleted successfully.")
        return redirect("admin_blogs")

    return render(request, "admin_panel/delete_blog_confirm.html", {"blog": blog})
