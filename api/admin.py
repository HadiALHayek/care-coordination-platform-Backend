from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, DoctorProfile, PatientProfile

class CustomUserAdmin(UserAdmin):
    model = CustomUser
    list_display = ("id", "email", "full_name", "is_staff")
    list_filter = ("is_staff", "is_superuser")
    search_fields = ("email", "full_name")
    ordering = ("id",)

    fieldsets = (
        (None, {"fields": ("email", "password", "full_name")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser")}),
    )

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "full_name", "password1", "password2"),
        }),
    )

admin.site.register(CustomUser, CustomUserAdmin)


@admin.register(DoctorProfile)
class DoctorProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "specialization", "phone_number", "clinic_address")
    search_fields = ("user__full_name", "specialization")

@admin.register(PatientProfile)
class PatientProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "gender", "date_of_birth", "privacy_setting")
    search_fields = ("user__full_name", "user__email")


from .models import AuditLog

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("actor", "patient", "action", "timestamp")
    list_filter = ("action", "timestamp")
    search_fields = ("actor__full_name", "patient__full_name")
