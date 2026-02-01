from django.db import models
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.conf import settings
from django.utils import timezone

# ---------------- Custom User Manager ----------------
class CustomUserManager(BaseUserManager):
    def create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Email field must be set.")

        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        return self.create_user(email, password, **extra_fields)


# ---------------- File Upload Helpers ----------------
def mri_scan_upload_path(instance, filename):
    return f"mri_scans/user_{instance.patient.id}/{filename}"

def previous_test_upload_path(instance, filename):
    return f"previous_tests/user_{instance.patient.id}/{filename}"


# ---------------- Custom User Model ----------------
class CustomUser(AbstractUser):
    username = None
    email = models.EmailField(unique=True, max_length=255)
    full_name = models.CharField(max_length=255)

    objects = CustomUserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    def __str__(self):
        return self.email


# =====================================================
# Pharmacy (for patient selection + pharmacist linkage)
# =====================================================
class Pharmacy(models.Model):
    name = models.CharField(max_length=255)
    phone_number = models.CharField(max_length=20, null=True, blank=True)
    address = models.TextField(null=True, blank=True)

    # optional for "nearest pharmacy" feature on mobile
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    def __str__(self):
        return self.name


# ---------------- Patient Profile ----------------
class PatientProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        primary_key=True, related_name="patient_profile"
    )

    latest_scan = models.ForeignKey(
        "MRIScan",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+"
    )

    gender = models.CharField(max_length=1, choices=[('M','Male'),('F','Female'),('O','Other')], null=True)
    date_of_birth = models.DateField(null=True)
    phone_number = models.CharField(max_length=20, null=True)
    emergency_contact_number = models.CharField(max_length=20, null=True)
    address = models.TextField(null=True)
    weight_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    history_report_file = models.FileField(upload_to=previous_test_upload_path, null=True, blank=True)

    privacy_setting = models.CharField(
        max_length=20,
        choices=[
            ('LINKED_DOCTORS', 'Linked Doctors Only'),
            ('ALL_DOCTORS', 'All Doctors'),
            ('PRIVATE', 'Private (Me Only)')
        ],
        default='LINKED_DOCTORS'
    )

    # ✅ NEW: patient selects preferred pharmacy
    preferred_pharmacy = models.ForeignKey(
        Pharmacy,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="preferred_by_patients"
    )

    def __str__(self):
        return f"Patient Profile — {self.user.full_name}"


# ---------------- Doctor Profile ----------------
class DoctorProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        primary_key=True, related_name="doctor_profile"
    )

    gender = models.CharField(max_length=1, choices=[('M','Male'),('F','Female'),('O','Other')], null=True)
    specialization = models.CharField(max_length=100, null=True)
    date_of_birth = models.DateField(null=True)
    phone_number = models.CharField(max_length=20, null=True)
    clinic_phone_number = models.CharField(max_length=20, null=True)
    clinic_address = models.TextField(null=True)
    certifications = models.TextField(null=True)

    def __str__(self):
        return f"Doctor {self.user.full_name}"


# ---------------- Pharmacist Profile ----------------
class PharmacistProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="pharmacist_profile"
    )

    # ✅ NEW: link pharmacist to a Pharmacy
    # nullable for safe migrations (you can enforce later)
    pharmacy = models.ForeignKey(
        Pharmacy,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pharmacists"
    )

    # Keeping your old fields for compatibility (optional)
    pharmacy_name = models.CharField(max_length=255, null=True, blank=True)
    license_number = models.CharField(max_length=100, null=True, blank=True)
    phone_number = models.CharField(max_length=20, null=True, blank=True)
    address = models.TextField(null=True, blank=True)

    def __str__(self):
        return f"Pharmacist {self.user.full_name}"


# ---------------- MRI Scan Model ----------------
class MRIScan(models.Model):
    SCAN_TYPE_CHOICES = [('BRAIN','Brain Cancer'), ('BREAST','Breast Cancer')]
    SCAN_STATUS_CHOICES = [('INITIAL','Initial AI Result'), ('REVIEW','Under Review'), ('CONFIRMED','Confirmed')]

    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mri_scans")
    image = models.ImageField(upload_to=mri_scan_upload_path)
    scan_type = models.CharField(max_length=10, choices=SCAN_TYPE_CHOICES)
    scan_date = models.DateTimeField(auto_now_add=True)

    ai_result = models.CharField(max_length=50, null=True)
    ai_confidence = models.DecimalField(max_digits=5, decimal_places=4, null=True)

    status = models.CharField(max_length=10, choices=SCAN_STATUS_CHOICES, default='INITIAL')

    consulting_doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        related_name="reviewed_scans", null=True, blank=True
    )

    class Meta:
        indexes = [
            models.Index(fields=["patient", "scan_date"]),
            models.Index(fields=["status"]),
            models.Index(fields=["consulting_doctor", "status"]),
            models.Index(fields=["scan_date"]),
        ]

    doctor_diagnosis = models.TextField(null=True)
    diagnosis_date = models.DateTimeField(null=True)

    # PDF report
    pdf_file = models.FileField(upload_to="scan_reports/", null=True, blank=True)

    # ✅ FIX: keep only ONE field (you had it duplicated)
    report_sent_to_doctor = models.BooleanField(default=False)

    def __str__(self):
        return f"Scan {self.id}"


# ---------------- Patient-Doctor Relationship ----------------
class PatientDoctorRelationship(models.Model):
    STATUS_CHOICES = (
        ("PENDING", "Pending"),
        ("ACTIVE", "Active"),
        ("REJECTED", "Rejected"),
    )

    patient = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="doctor_requests"
    )
    doctor = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="patient_requests"
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default="PENDING"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("patient", "doctor")
        indexes = [
            models.Index(fields=["doctor", "status"]),
            models.Index(fields=["patient", "status"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.patient.full_name} -> {self.doctor.full_name} ({self.status})"


# ---------------- Chat System ----------------
class ChatMessage(models.Model):
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_messages")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="received_messages")
    message = models.TextField(null=True, blank=True)
    pdf_file = models.FileField(upload_to="chat_reports/", null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["timestamp"]
        indexes = [
            models.Index(fields=["sender", "recipient", "timestamp"]),
            models.Index(fields=["recipient", "timestamp"]),
        ]

    def __str__(self):
        return f"Msg {self.id}"


# =====================================================
# Prescription (Doctor -> Patient's preferred Pharmacy)
# =====================================================
class Prescription(models.Model):
    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("DISPENSED", "Dispensed"),
    ]

    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="prescriptions"
    )
    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="issued_prescriptions"
    )
    pharmacy = models.ForeignKey(
        Pharmacy,
        on_delete=models.CASCADE,
        related_name="prescriptions"
    )

    notes = models.TextField(null=True, blank=True)

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="PENDING")
    created_at = models.DateTimeField(auto_now_add=True)

    dispensed_at = models.DateTimeField(null=True, blank=True)
    dispensed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="dispensed_prescriptions"
    )

    class Meta:
        indexes = [
            models.Index(fields=["pharmacy", "status"]),
            models.Index(fields=["patient", "created_at"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"Rx #{self.id} - {self.patient.full_name} ({self.status})"


class PrescriptionItem(models.Model):
    prescription = models.ForeignKey(
        Prescription,
        on_delete=models.CASCADE,
        related_name="items"
    )
    drug_name = models.CharField(max_length=255)
    dosage = models.CharField(max_length=100, null=True, blank=True)
    frequency = models.CharField(max_length=100, null=True, blank=True)
    duration = models.CharField(max_length=100, null=True, blank=True)

    def __str__(self):
        return self.drug_name




# ---------------- Mamo Scan    ----------------

def mammo_scan_upload_path(instance, filename):
    return f"mammo_scans/user_{instance.patient.id}/{filename}"

class MammoScan(models.Model):
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="mammo_scans",
    )


    pdf_file = models.FileField(upload_to="mammo_reports/", null=True, blank=True)
    image = models.ImageField(upload_to=mammo_scan_upload_path,null=True, blank=True   )
    ai_result = models.CharField(max_length=50, null=True, blank=True)         # "positive"/"negative"/"needs_review"
    ai_confidence = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    report_sent_to_doctor = models.BooleanField(default=False)


    status = models.CharField(
        max_length=20,
        default="INITIAL",
        choices=[
            ("INITIAL", "Initial"),
            ("REVIEW", "Under Review"),
            ("CONFIRMED", "Confirmed"),
            ("FAILED", "Failed"),
        ],
    )

    ai_label = models.CharField(max_length=32, null=True, blank=True)
    ai_prob_malignant = models.FloatField(null=True, blank=True)
    ai_threshold = models.FloatField(null=True, blank=True)
    ai_latency_ms = models.IntegerField(null=True, blank=True)
    ai_report = models.JSONField(null=True, blank=True)

    scan_date = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"MammoScan {self.id}"



# ---------------- Audit Log ----------------
class AuditLog(models.Model):
    ACTION_TYPES = [
        ("VIEW_PROFILE", "Viewed patient profile"),
        ("VIEW_SCANS", "Viewed patient scans"),
        ("VIEW_SCAN_PDF", "Opened scan PDF"),
        ("VIEW_CHAT", "Viewed chat messages"),
        ("SEND_CHAT", "Sent chat message"),
        # Optional future:
        # ("SEND_PRESCRIPTION", "Sent prescription to pharmacy"),
        # ("DISPENSE_DRUG", "Pharmacist dispensed prescription"),
    ]

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="audit_logs"
    )
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="audit_patient_logs"
    )
    action = models.CharField(max_length=50, choices=ACTION_TYPES)
    timestamp = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["patient", "timestamp"]),
            models.Index(fields=["actor", "timestamp"]),
            models.Index(fields=["action", "timestamp"]),
        ]

    def __str__(self):
        return f"{self.actor.full_name} → {self.action} → {self.patient.full_name}"







class BlogPost(models.Model):
    title = models.CharField(max_length=255)
    preview = models.TextField(blank=True, default="")
    body = models.TextField()
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title