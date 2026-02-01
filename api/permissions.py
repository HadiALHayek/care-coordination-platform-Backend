from rest_framework.permissions import BasePermission

class IsPatientProfileComplete(BasePermission):
    """
    Blocks patient API access until required profile fields are completed.
    Doctors are always allowed.
    """
    message = "Please complete your profile first."

    def has_permission(self, request, view):
        user = request.user

        # Must be logged in
        if not user.is_authenticated:
            return False

        # Doctor accounts bypass profile completion
        if hasattr(user, "doctor_profile"):
            return True

        # Patients must have complete profile
        if hasattr(user, "patient_profile"):
            return user.patient_profile.is_profile_complete()

        return False
