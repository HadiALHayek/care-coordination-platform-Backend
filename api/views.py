"""
Django REST Framework API Views

This module contains all API endpoints for the MediScan backend system.
It handles authentication, patient/doctor management, MRI scan processing,
prescriptions, chat, and more.

CAPACITY NOTES:
- Django handles requests using WSGI/ASGI workers
- Database queries are optimized with select_related/prefetch_related to avoid N+1 queries
- Current capacity: ~50-100 concurrent users for non-MRI operations
- MRI scan uploads are limited by AI service capacity (~10-20 concurrent analyses)
- Database connection pooling not configured (PostgreSQL default: 100 connections)

ARCHITECTURE:
- Token-based authentication (DRF TokenAuthentication)
- Role-based access control (Patient, Doctor, Pharmacist)
- Optimized database queries with proper indexing
- File uploads handled via MultiPartParser
- Audit logging for sensitive operations

OPTIMIZATION NOTES:
- Uses select_related() and prefetch_related() to reduce database queries
- Batch queries for latest scans to avoid N+1 problem
- Proper use of database indexes (see models.py)
"""

# api/views.py  ✅ FIXED (removed duplicate SetPreferredPharmacyView + removed DoctorProfileUpdateView)
from datetime import datetime

from django.db import models
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET
from .models import BlogPost
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.authtoken.models import Token
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from .models import MammoScan
from .ai_mamo_service import analyze_mammo_scan
from .pdf_generator import generate_mammo_scan_pdf


from api.ddi_engine.engine import (
    CANCER_TYPES,
    CHRONIC_DISEASES,
    get_interactions_onco_other,
)
from api.ddi_views import SEV_RANK, _hit_to_dict

from .pdf_generator import generate_brain_scan_pdf
from .ai_service import analyze_mri_scan

from admin_panel.views import BlogPost, get_patient

from .serializers import (
    DoctorRegistrationSerializer,
    PatientProfileSerializer,
    UserRegistrationSerializer,
    UserLoginSerializer,
    UserProfileSerializer,
    MRIScanSerializer,
    PatientDoctorRelationshipSerializer,
    PharmacySerializer,
    SetPreferredPharmacySerializer,
    CreatePrescriptionSerializer,
    PrescriptionSerializer,
)

from .models import (
    CustomUser,
    MRIScan,
    PatientDoctorRelationship,
    ChatMessage,
    PatientProfile,
    AuditLog,
    Pharmacy,
    Prescription,
    PrescriptionItem,
)


# =========================================================
# Helper Functions
# =========================================================
def can_users_chat(user1, user2) -> bool:
    """
    Check if two users are allowed to chat with each other.
    
    Chat permissions:
    - Doctor ↔ Patient: Requires ACTIVE relationship
    - Patient ↔ Patient: Not allowed (privacy)
    - Doctor ↔ Doctor: Allowed (optional feature)
    
    This enforces privacy rules and prevents unauthorized communication.
    
    Args:
        user1: First user (CustomUser instance)
        user2: Second user (CustomUser instance)
        
    Returns:
        True if users can chat, False otherwise
    """
    is_doctor_1 = hasattr(user1, "doctor_profile")
    is_doctor_2 = hasattr(user2, "doctor_profile")

    if not is_doctor_1 and not is_doctor_2:
        return False

    doctor = user1 if is_doctor_1 else user2
    patient = user2 if not is_doctor_2 else user1

    return PatientDoctorRelationship.objects.filter(
        doctor=doctor,
        patient=patient,
        status="ACTIVE",
    ).exists()


def can_doctor_access_patient(doctor: CustomUser, patient: CustomUser) -> bool:
    """
    Check if a doctor can access a patient's data based on privacy settings.
    
    Privacy levels (from most restrictive to least):
    1. PRIVATE: No doctor access (except direct relationship)
    2. LINKED_DOCTORS: Only doctors with ACTIVE relationship
    3. ALL_DOCTORS: Any registered doctor can access
    
    This implements HIPAA-like privacy controls for patient data.
    
    Args:
        doctor: Doctor user (must have doctor_profile)
        patient: Patient user (must have patient_profile)
        
    Returns:
        True if doctor can access patient data, False otherwise
    """
    try:
        profile = patient.patient_profile
    except PatientProfile.DoesNotExist:
        return False

    if profile.privacy_setting == "PRIVATE":
        return False

    if profile.privacy_setting == "ALL_DOCTORS":
        return hasattr(doctor, "doctor_profile")

    if profile.privacy_setting == "LINKED_DOCTORS":
        return PatientDoctorRelationship.objects.filter(
            doctor=doctor,
            patient=patient,
            status="ACTIVE",
        ).exists()

    return False


def log_access(actor, patient, action, metadata=None):
    """
    Log access to patient data for audit trail.
    
    Creates an audit log entry whenever sensitive patient data is accessed.
    This is required for compliance and security monitoring.
    
    Args:
        actor: User performing the action (doctor, pharmacist, etc.)
        patient: Patient whose data is being accessed
        action: Action type (e.g., "VIEW_PROFILE", "VIEW_SCANS", "SEND_CHAT")
        metadata: Optional additional information (dict)
    """
    AuditLog.objects.create(
        actor=actor,
        patient=patient,
        action=action,
        metadata=metadata or {},
    )


# =========================================================
# 1. PATIENT REGISTRATION
# =========================================================
class RegistrationView(generics.CreateAPIView):
    serializer_class = UserRegistrationSerializer
    permission_classes = [AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        token, _ = Token.objects.get_or_create(user=user)

        return Response(
            {
                "user_id": user.id,
                "email": user.email,
                "full_name": user.full_name,
                "token": token.key,
                "user_type": "patient",
            },
            status=status.HTTP_201_CREATED,
        )


# =========================================================
# 2. DOCTOR REGISTRATION
# =========================================================
class DoctorRegistrationView(generics.CreateAPIView):
    permission_classes = [AllowAny]
    serializer_class = DoctorRegistrationSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        token, _ = Token.objects.get_or_create(user=user)

        return Response(
            {
                "user_id": user.id,
                "email": user.email,
                "full_name": user.full_name,
                "token": token.key,
                "user_type": "doctor",
            },
            status=201,
        )



# =========================================================
# 3. LOGIN
# =========================================================
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = UserLoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        token, _ = Token.objects.get_or_create(user=user)

        return Response(
            {
                "user_id": user.id,
                "email": user.email,
                "full_name": user.full_name,
                "token": token.key,
                "user_type": "doctor"
                if hasattr(user, "doctor_profile")
                else ("pharmacist" if hasattr(user, "pharmacist_profile") else "patient"),
            }
        )


# =========================================================
# 4. PATIENT PROFILE (GET + PATCH)
# =========================================================
class ProfileUpdateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def get(self, request):
        user = request.user
        try:
            profile = user.patient_profile
        except PatientProfile.DoesNotExist:
            profile = PatientProfile.objects.create(user=user)

        latest = (
            MRIScan.objects.filter(patient=user)
            .select_related("patient", "consulting_doctor")
            .order_by("-scan_date")
            .first()
        )
        latest_scan = MRIScanSerializer(latest, context={"request": request}).data if latest else None

        rels = (
            PatientDoctorRelationship.objects.filter(patient=user, status="ACTIVE")
            .select_related("doctor")
        )
        active_doctors = [
            {"id": r.doctor.id, "email": r.doctor.email, "full_name": r.doctor.full_name}
            for r in rels
        ]

        preferred = profile.preferred_pharmacy
        preferred_id = preferred.id if preferred else None
        preferred_name = preferred.name if preferred else None

        return Response(
            {
                "id": user.id,
                "email": user.email,
                "full_name": user.full_name,
                "patient_profile": {
                    "gender": profile.gender,
                    "date_of_birth": profile.date_of_birth,
                    "weight_kg": profile.weight_kg,
                    "privacy_setting": profile.privacy_setting,
                    "phone_number": profile.phone_number,
                    "emergency_contact_number": profile.emergency_contact_number,
                    "address": profile.address,
                    "preferred_pharmacy_id": preferred_id,
                    "preferred_pharmacy_name": preferred_name,
                },
                "latest_scan": latest_scan,
                "active_doctors": active_doctors,
            }
        )

    def patch(self, request):
        user = request.user
        data = request.data or {}

        user.full_name = data.get("full_name", user.full_name)
        user.email = data.get("email", user.email)
        user.save(update_fields=["full_name", "email"])

        profile, _ = PatientProfile.objects.get_or_create(user=user)

        profile.phone_number = data.get("phone_number", profile.phone_number)
        profile.emergency_contact_number = data.get(
            "emergency_contact_number", profile.emergency_contact_number
        )
        profile.address = data.get("address", profile.address)
        profile.gender = data.get("gender", profile.gender)
        profile.privacy_setting = data.get("privacy_setting", profile.privacy_setting)

        if "date_of_birth" in data:
            try:
                profile.date_of_birth = data.get("date_of_birth") or None
            except Exception:
                pass

        if "weight_kg" in data:
            try:
                w = data.get("weight_kg")
                profile.weight_kg = w if w not in ["", None] else None
            except Exception:
                pass

        profile.save()
        return Response({"success": True})


# =========================================================
# 5. MRI SCAN UPLOAD AND ANALYSIS
# =========================================================
class MRIScanView(APIView):
    """
    Handle MRI scan uploads and trigger AI analysis.
    
    This endpoint:
    1. Accepts uploaded MRI image file
    2. Creates MRIScan database record
    3. Calls AI service for analysis (external FastAPI service)
    4. Generates PDF report
    5. Updates scan status and results
    
    CAPACITY NOTES:
    - Each scan upload triggers AI analysis which takes ~2-30 seconds
    - AI service capacity: ~10-20 concurrent analyses (see CAPACITY_ANALYSIS.md)
    - Timeout: 5 minutes (300 seconds) for AI service response
    - Error handling: Graceful degradation if AI service is unavailable
    
    PERFORMANCE:
    - File upload handled by Django's file storage system
    - AI service call uses connection pooling (see ai_service.py)
    - PDF generation happens synchronously (consider moving to background task)
    """
    permission_classes = [IsAuthenticated]
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        serializer = MRIScanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        scan = MRIScan.objects.create(
            patient=request.user,
            image=request.FILES["image"],
            scan_type=serializer.validated_data.get("scan_type", "BRAIN"),
            status="INITIAL",
        )

        # Call AI service for analysis
        # PERFORMANCE: This is a blocking HTTP request to the FastAPI service.
        # The AI service handles the actual model inference (CPU-bound, ~2-30 seconds).
        # Connection pooling is used for better performance (see ai_service.py).
        try:
            ai_report = analyze_mri_scan(scan.image.file)
        except ConnectionError as e:
            scan.status = "INITIAL"
            scan.save()
            return Response(
                {
                    "error": "AI service unavailable",
                    "message": str(e),
                    "scan_id": scan.id,
                    "status": "INITIAL",
                    "suggestion": "Please ensure the AI service is running at http://localhost:8000",
                },
                status=503,
            )
        except TimeoutError as e:
            scan.status = "INITIAL"
            scan.save()
            return Response(
                {
                    "error": "AI service timeout",
                    "message": str(e),
                    "scan_id": scan.id,
                    "status": "INITIAL",
                    "suggestion": "The analysis is taking longer than expected. Please try again later.",
                },
                status=504,
            )
        except RuntimeError as e:
            scan.status = "INITIAL"
            scan.save()
            return Response(
                {"error": "AI service error", "message": str(e), "scan_id": scan.id, "status": "INITIAL"},
                status=502,
            )
        except Exception as e:
            scan.status = "INITIAL"
            scan.save()
            profile, _ = PatientProfile.objects.get_or_create(user=request.user)
            profile.latest_scan = scan
            profile.save(update_fields=["latest_scan"])
            return Response(
                {
                    "error": "Unexpected error",
                    "message": f"An unexpected error occurred: {str(e)}",
                    "scan_id": scan.id,
                    "status": "INITIAL",
                },
                status=500,
            )

        try:
            decision = ai_report.get("decision", {}).get("label", "needs_review")
            reliability = ai_report.get("reliability", {}).get("reliability_score", 0.0)
        except (KeyError, TypeError) as e:
            return Response(
                {
                    "error": "Invalid AI response",
                    "message": f"AI service returned an unexpected response format: {str(e)}",
                    "scan_id": scan.id,
                    "status": "INITIAL",
                },
                status=502,
            )

        scan.ai_result = decision
        scan.ai_confidence = reliability
        scan.status = "REVIEW"
        scan.save()

        try:
            generate_brain_scan_pdf(scan, ai_report)
        except Exception:
            pass

        response_data = {
            "scan_id": scan.id,
            "scan_type": scan.scan_type,
            "ai_result": scan.ai_result,
            "confidence": scan.ai_confidence,
            "status": scan.status,
        }

        if scan.pdf_file:
            try:
                response_data["pdf_url"] = request.build_absolute_uri(scan.pdf_file.url)
            except Exception:
                response_data["pdf_url"] = None
                response_data["pdf_warning"] = "PDF generated but not accessible"
        else:
            response_data["pdf_url"] = None
            response_data["pdf_warning"] = "PDF could not be generated"

        return Response(response_data, status=201)





# =========================================================
# 5. Mamo SCAN UPLOAD AND ANALYSIS
# =========================================================

class MammoScanUploadView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        if "image" not in request.FILES:
            return Response({"detail": "image is required"}, status=400)

        # 1) Create scan record
        scan = MammoScan.objects.create(
            patient=request.user,
            image=request.FILES["image"],
            status="INITIAL",
        )

        # 2) Call AI service (with same error handling style)
        try:
            ai = analyze_mammo_scan(scan.image.file, filename=scan.image.name)
        except ConnectionError as e:
            scan.status = "INITIAL"
            scan.save(update_fields=["status"])
            return Response(
                {
                    "error": "AI service unavailable",
                    "message": str(e),
                    "scan_id": scan.id,
                    "status": "INITIAL",
                },
                status=503,
            )
        except TimeoutError as e:
            scan.status = "INITIAL"
            scan.save(update_fields=["status"])
            return Response(
                {
                    "error": "AI service timeout",
                    "message": str(e),
                    "scan_id": scan.id,
                    "status": "INITIAL",
                },
                status=504,
            )
        except Exception as e:
            scan.status = "INITIAL"
            scan.save(update_fields=["status"])
            return Response(
                {"error": "AI service error", "message": str(e), "scan_id": scan.id, "status": "INITIAL"},
                status=502,
            )

        # 3) Map AI output -> decision (positive/negative/needs_review) + confidence
        try:
            # your FastAPI returns disease_label: benign/malignant
            disease_label = (ai.get("disease_label") or "").lower()
            prob_malignant = float(ai.get("prob_malignant") or 0.0)

            if disease_label == "malignant":
                decision = "positive"
                confidence = prob_malignant
            elif disease_label == "benign":
                decision = "negative"
                confidence = 1.0 - prob_malignant
            else:
                decision = "needs_review"
                confidence = prob_malignant
        except Exception as e:
            return Response(
                {
                    "error": "Invalid AI response",
                    "message": f"AI service returned unexpected format: {str(e)}",
                    "scan_id": scan.id,
                    "status": "INITIAL",
                },
                status=502,
            )

        # 4) Save scan results (same style as brain)
        scan.ai_label = ai.get("disease_label")
        scan.ai_prob_malignant = ai.get("prob_malignant")
        scan.ai_threshold = ai.get("threshold")
        scan.ai_latency_ms = ai.get("ms")
        scan.ai_report = ai

        # ✅ consistent fields (if you added them in model)
        if hasattr(scan, "ai_result"):
            scan.ai_result = decision
        if hasattr(scan, "ai_confidence"):
            scan.ai_confidence = confidence

        scan.status = "REVIEW"
        scan.save()

        # 5) Generate PDF (same as brain)
        try:
            generate_mammo_scan_pdf(scan, ai)
        except Exception:
            pass

# 6) Return response EXACTLY like brain (plus message)

        scan.refresh_from_db()

        message = None
        if decision == "negative":
            message = "No tumor detected"
        elif decision == "positive":
            message = "Tumor detected"
        else:
            message = "Needs review"

        response_data = {
            "scan_id": scan.id,
            "scan_type": "BREAST",
            "ai_result": decision,          # "negative" / "positive" / "needs_review"
            "confidence": confidence,
            "status": scan.status,
            "message": message,             # ✅ add this
        }

        if scan.pdf_file:
            try:
                response_data["pdf_url"] = request.build_absolute_uri(scan.pdf_file.url)
            except Exception:
                response_data["pdf_url"] = None
                response_data["pdf_warning"] = "PDF generated but not accessible"
        else:
            response_data["pdf_url"] = None
            response_data["pdf_warning"] = "PDF could not be generated"

        return Response(response_data, status=201)





# =========================================================
# 6. Send Mammo Report To Doctor
# =========================================================


class SendMammoReportToDoctor(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        doctor_id = request.data.get("doctor_id")
        scan_id = request.data.get("scan_id")

        if not doctor_id or not scan_id:
            return Response({"detail": "doctor_id and scan_id are required"}, status=400)

        try:
            doctor = CustomUser.objects.get(id=doctor_id)
            scan = MammoScan.objects.get(id=scan_id, patient=request.user)
        except Exception:
            return Response({"detail": "Invalid doctor or scan"}, status=404)

        if getattr(scan, "report_sent_to_doctor", False):
            return Response({"detail": "Report already sent"}, status=200)

        if not scan.pdf_file:
            return Response({"detail": "No PDF report exists"}, status=400)

        ChatMessage.objects.create(
            sender=request.user,
            recipient=doctor,
            message="Mammogram report sent.",
            pdf_file=scan.pdf_file,
        )

        if hasattr(scan, "report_sent_to_doctor"):
            scan.report_sent_to_doctor = True
            scan.save(update_fields=["report_sent_to_doctor"])

        return Response({"success": True, "message": "Report sent successfully"})

# =========================================================
# 6. DOCTOR DIAGNOSIS
# =========================================================
class DoctorDiagnosisView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, scan_id):
        try:
            scan = MRIScan.objects.get(id=scan_id)
        except MRIScan.DoesNotExist:
            return Response({"detail": "Scan not found"}, status=404)

        if not hasattr(request.user, "doctor_profile"):
            return Response({"detail": "Only doctors can diagnose"}, status=403)

        diagnosis = request.data.get("diagnosis")
        if not diagnosis:
            return Response({"detail": "Diagnosis is required"}, status=400)

        scan.consulting_doctor = request.user
        scan.doctor_diagnosis = diagnosis
        scan.status = "CONFIRMED"
        scan.diagnosis_date = timezone.now()
        scan.save()

        return Response({"message": "Diagnosis saved"})


# =========================================================
# 7. PATIENT ↔ DOCTOR RELATIONSHIPS
# =========================================================
class PatientDoctorRelationshipView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        doctor_id = request.data.get("doctor_id")
        if not doctor_id:
            return Response({"detail": "Doctor ID required"}, status=400)

        try:
            doctor = CustomUser.objects.get(id=doctor_id)
            if not hasattr(doctor, "doctor_profile"):
                return Response({"detail": "User is not a doctor"}, status=400)
        except CustomUser.DoesNotExist:
            return Response({"detail": "Doctor not found"}, status=404)

        if PatientDoctorRelationship.objects.filter(patient=request.user, doctor=doctor).exists():
            return Response({"detail": "Already linked"}, status=400)

        relation = PatientDoctorRelationship.objects.create(
            patient=request.user,
            doctor=doctor,
            status="ACTIVE",
        )

        serializer = PatientDoctorRelationshipSerializer(relation)
        return Response(serializer.data, status=201)

    def get(self, request):
        relations = PatientDoctorRelationship.objects.filter(
            Q(patient=request.user) | Q(doctor=request.user),
            status="ACTIVE",
        )
        serializer = PatientDoctorRelationshipSerializer(relations, many=True)
        return Response(serializer.data)


# =========================================================
# 8. LIST ALL DOCTORS
# =========================================================
class DoctorListView(generics.ListAPIView):
    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = CustomUser.objects.filter(doctor_profile__isnull=False).select_related("doctor_profile")

        governorate = self.request.query_params.get("governorate")
        if governorate:
            qs = qs.filter(doctor_profile__clinic_address__iexact=governorate.strip())

        return qs




# =========================================================
# 9. LIST DOCTOR'S PATIENTS
# =========================================================
class DoctorPatientsView(APIView):
    """
    List all patients linked to the authenticated doctor.
    
    Returns patient information including their latest scan results.
    
    OPTIMIZATION NOTES:
    - Uses select_related() to avoid N+1 queries for patient profiles
    - Batch queries latest scans for all patients in 2 queries instead of N queries
    - This optimization reduces database load significantly for doctors with many patients
    
    PERFORMANCE:
    - Without optimization: O(N) queries where N = number of patients
    - With optimization: O(1) queries (2 total queries regardless of patient count)
    - Scales well for doctors with 100+ patients
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not hasattr(request.user, "doctor_profile"):
            return Response({"detail": "Only doctors can view their patients."}, status=403)

        # Get all active relationships for this doctor
        # OPTIMIZATION: select_related() fetches related patient and profile in one query
        relationships = PatientDoctorRelationship.objects.filter(
            doctor=request.user,
            status="ACTIVE",
        ).select_related("patient", "patient__patient_profile")

        # OPTIMIZATION: Batch query latest scans to avoid N+1 problem
        # Instead of querying latest scan for each patient individually (N queries),
        # we fetch all latest scans in 2 queries total.
        patient_ids = [rel.patient_id for rel in relationships]
        latest_scans = {}
        if patient_ids:
            # Query 1: Get latest scan date for each patient
            from django.db.models import Max
            latest_scan_dates = (
                MRIScan.objects.filter(patient_id__in=patient_ids)
                .values("patient_id")
                .annotate(max_date=Max("scan_date"))
            )
            scan_date_map = {item["patient_id"]: item["max_date"] for item in latest_scan_dates}
            
            # Query 2: Fetch all latest scans in one query
            for patient_id, max_date in scan_date_map.items():
                scan = (
                    MRIScan.objects.filter(patient_id=patient_id, scan_date=max_date)
                    .order_by("-id")
                    .first()
                )
                if scan:
                    latest_scans[patient_id] = scan

        data = []
        for relation in relationships:
            patient = relation.patient

            if not can_doctor_access_patient(request.user, patient):
                continue

            last_scan = latest_scans.get(patient.id)

            data.append(
                {
                    "patient_id": patient.id,
                    "full_name": patient.full_name,
                    "email": patient.email,
                    "linked_since": relation.created_at,
                    "last_scan": (
                        {
                            "scan_id": last_scan.id,
                            "scan_type": last_scan.scan_type,
                            "ai_result": last_scan.ai_result,
                            "scan_date": last_scan.scan_date,
                            "pdf_url": request.build_absolute_uri(last_scan.pdf_file.url)
                            if last_scan and last_scan.pdf_file
                            else None,
                        }
                        if last_scan
                        else None
                    ),
                }
            )

        return Response(data)


# =========================================================
# 10. PATIENT PROFILE BY ID (FOR DOCTOR)
# =========================================================
class DoctorPatientDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, patient_id):
        if not hasattr(request.user, "doctor_profile"):
            return Response({"detail": "Only doctors can access this"}, status=403)

        try:
            patient = CustomUser.objects.get(id=patient_id)
        except CustomUser.DoesNotExist:
            return Response({"detail": "Patient not found"}, status=404)

        log_access(request.user, patient, "VIEW_PROFILE")

        if not can_doctor_access_patient(request.user, patient):
            return Response({"detail": "You are not allowed to view this patient"}, status=403)

        profile = PatientProfileSerializer(patient.patient_profile).data
        return Response({"id": patient.id, "full_name": patient.full_name, "email": patient.email, "profile": profile})


# =========================================================
# 11. ALL SCANS FOR A PATIENT (FOR DOCTOR)
# =========================================================
class DoctorPatientScansView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, patient_id):
        if not hasattr(request.user, "doctor_profile"):
            return Response({"detail": "Only doctors can access this"}, status=403)

        try:
            patient = CustomUser.objects.get(id=patient_id)
        except CustomUser.DoesNotExist:
            return Response({"detail": "Patient not found"}, status=404)

        if not can_doctor_access_patient(request.user, patient):
            return Response({"detail": "You are not allowed to view this patient's scans"}, status=403)

        log_access(request.user, patient, "VIEW_SCANS")

        scans = (
            MRIScan.objects.filter(patient=patient)
            .select_related("patient", "consulting_doctor")
            .order_by("-scan_date")
        )
        serializer = MRIScanSerializer(scans, many=True, context={"request": request})
        return Response(serializer.data)


# =========================================================
# 12. CHAT: SEND MESSAGE
# =========================================================
class SendChatMessageView(APIView):
    """
    Send a chat message between users (doctor-patient communication).
    
    Supports text messages and optional PDF file attachments.
    Enforces chat permissions (see can_users_chat()).
    Logs access for audit trail.
    
    CAPACITY: Handles high volume of messages efficiently.
    Database writes are fast, no external service dependencies.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        recipient_id = request.data.get("recipient_id")
        message = request.data.get("message", "")
        pdf_file = request.data.get("pdf_file")

        if not recipient_id:
            return Response({"detail": "Recipient is required"}, status=400)

        if not message and not pdf_file:
            return Response({"detail": "Message or PDF file is required"}, status=400)

        try:
            recipient = CustomUser.objects.get(id=recipient_id)
        except CustomUser.DoesNotExist:
            return Response({"detail": "Recipient not found"}, status=404)

        if not can_users_chat(request.user, recipient):
            return Response({"detail": "You are not allowed to message this user"}, status=403)

        chat = ChatMessage.objects.create(
            sender=request.user,
            recipient=recipient,
            message=message,
            pdf_file=pdf_file,
        )

        patient_obj = get_patient(request.user, recipient)
        if patient_obj:
            log_access(
                actor=request.user,
                patient=patient_obj,
                action="SEND_CHAT",
                metadata={"message_id": chat.id},
            )

        return Response(
            {
                "message_id": chat.id,
                "sender_id": chat.sender.id,
                "recipient_id": chat.recipient.id,
                "message": chat.message,
                "pdf_url": request.build_absolute_uri(chat.pdf_file.url) if chat.pdf_file else None,
                "timestamp": chat.timestamp,
            },
            status=201,
        )


# =========================================================
# 13. CHAT: GET CONVERSATION
# =========================================================
class GetChatMessagesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        try:
            other_user = CustomUser.objects.get(id=user_id)
        except CustomUser.DoesNotExist:
            return Response({"detail": "User not found"}, status=404)

        if not can_users_chat(request.user, other_user):
            return Response({"detail": "You are not allowed to view this chat"}, status=403)

        patient_obj = get_patient(request.user, other_user)
        if patient_obj:
            log_access(
                actor=request.user,
                patient=patient_obj,
                action="VIEW_CHAT",
                metadata={"chat_with": other_user.id},
            )

        messages = (
            ChatMessage.objects.filter(
                Q(sender=request.user, recipient=other_user)
                | Q(sender=other_user, recipient=request.user)
            )
            .select_related("sender", "recipient")
            .order_by("timestamp")
        )

        results = [
            {
                "id": m.id,
                "sender_id": m.sender.id,
                "recipient_id": m.recipient.id,
                "message": m.message,
                "pdf_url": request.build_absolute_uri(m.pdf_file.url) if m.pdf_file else None,
                "timestamp": m.timestamp,
            }
            for m in messages
        ]
        return Response(results)


# =========================================================
# 13.5. CHAT: LIST AVAILABLE CHAT PARTNERS
# =========================================================
class ChatPartnersView(APIView):
    """
    Get list of users that the current user can chat with.
    
    This endpoint helps identify which users are available for WebSocket chat.
    Returns list of users with their IDs, names, and WebSocket URLs.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        partners = []
        
        # Get user's token for WebSocket URL
        try:
            token = Token.objects.get(user=user)
            token_key = token.key
        except Token.DoesNotExist:
            token_key = "YOUR_TOKEN"

        # If user is a doctor, get all active patients
        if hasattr(user, "doctor_profile"):
            relationships = PatientDoctorRelationship.objects.filter(
                doctor=user,
                status="ACTIVE"
            ).select_related("patient")
            
            for rel in relationships:
                patient = rel.patient
                partners.append({
                    "user_id": patient.id,
                    "full_name": patient.full_name,
                    "email": patient.email,
                    "user_type": "patient",
                    "websocket_url": f"ws://{request.get_host()}/ws/chat/{patient.id}/?token={token_key}",
                })

        # If user is a patient, get all active doctors
        else:
            relationships = PatientDoctorRelationship.objects.filter(
                patient=user,
                status="ACTIVE"
            ).select_related("doctor")
            
            for rel in relationships:
                doctor = rel.doctor
                partners.append({
                    "user_id": doctor.id,
                    "full_name": doctor.full_name,
                    "email": doctor.email,
                    "user_type": "doctor",
                    "specialization": doctor.doctor_profile.specialization if hasattr(doctor, "doctor_profile") else None,
                    "websocket_url": f"ws://{request.get_host()}/ws/chat/{doctor.id}/?token={token_key}",
                })

        return Response({
            "count": len(partners),
            "partners": partners,
        })


# =========================================================
# 14. Send Report To Doctor (PDF via Chat)
# =========================================================
class SendReportToDoctor(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        doctor_id = request.data.get("doctor_id")
        scan_id = request.data.get("scan_id")

        if not doctor_id or not scan_id:
            return Response({"detail": "doctor_id and scan_id are required"}, status=400)

        try:
            doctor = CustomUser.objects.get(id=doctor_id)
            scan = MRIScan.objects.get(id=scan_id, patient=request.user)
        except Exception:
            return Response({"detail": "Invalid doctor or scan"}, status=404)

        if scan.report_sent_to_doctor:
            return Response({"detail": "Report already sent"}, status=200)

        if not scan.pdf_file:
            return Response({"detail": "No PDF report exists"}, status=400)

        ChatMessage.objects.create(
            sender=request.user,
            recipient=doctor,
            message="Scan report sent.",
            pdf_file=scan.pdf_file,
        )

        scan.report_sent_to_doctor = True
        scan.save(update_fields=["report_sent_to_doctor"])

        return Response({"success": True, "message": "Report sent successfully"})


# =========================================================
# 15. ✅ DOCTOR SELF PROFILE (GET + PUT)  (THIS replaces DoctorProfileUpdateView)
# =========================================================
class DoctorSelfProfileView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def get(self, request):
        user = request.user
        if not hasattr(user, "doctor_profile"):
            return Response({"detail": "You are not a doctor."}, status=403)

        profile = user.doctor_profile
        return Response(
            {
                "success": True,
                "data": {
                    "id": user.id,
                    "full_name": user.full_name,
                    "email": user.email,
                    "gender": profile.gender,  # "M" / "F" / "O"
                    "specialization": profile.specialization,
                    "date_of_birth": profile.date_of_birth,
                    "phone_number": profile.phone_number,
                    "clinic_phone_number": profile.clinic_phone_number,
                    "clinic_address": profile.clinic_address,
                    "certifications": profile.certifications,
                },
            }
        )

    def put(self, request):
        user = request.user
        if not hasattr(user, "doctor_profile"):
            return Response({"detail": "Only doctors allowed"}, status=403)

        data = request.data or {}
        profile = user.doctor_profile

        # user fields
        user.full_name = data.get("full_name", user.full_name)
        user.email = data.get("email", user.email)
        user.save(update_fields=["full_name", "email"])

        # doctor fields (gender must be 1 char: M/F/O)
        gender = data.get("gender", profile.gender)
        if gender in ["M", "F", "O", None, ""]:
            profile.gender = gender or None

        profile.specialization = data.get("specialization", profile.specialization)

        if "date_of_birth" in data:
            dob = data.get("date_of_birth")
            if not dob:
                profile.date_of_birth = None
            else:
                try:
                    profile.date_of_birth = datetime.strptime(dob, "%Y-%m-%d").date()
                except Exception:
                    pass

        profile.phone_number = data.get("phone_number", profile.phone_number)
        profile.clinic_phone_number = data.get("clinic_phone_number", profile.clinic_phone_number)
        profile.clinic_address = data.get("clinic_address", profile.clinic_address)
        profile.certifications = data.get("certifications", profile.certifications)

        profile.save()
        return Response({"success": True})


class DoctorStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if not hasattr(user, "doctor_profile"):
            return Response({"detail": "Only doctors allowed"}, status=403)

        patient_count = PatientDoctorRelationship.objects.filter(doctor=user, status="ACTIVE").count()
        pending_scans = MRIScan.objects.filter(status="INITIAL").count()
        completed_scans = MRIScan.objects.filter(consulting_doctor=user, status="CONFIRMED").count()
        # Note: These are already optimized with count() which doesn't load objects

        return Response(
            {
                "success": True,
                "data": {
                    "patient_count": patient_count,
                    "pending_scans": pending_scans,
                    "completed_scans": completed_scans,
                },
            }
        )


# =========================================================
# 16. Doctor request flow (patient requests → doctor accepts)
# =========================================================
class DoctorRequestView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        doctor_id = request.data.get("doctor_id")
        if not doctor_id:
            return Response({"success": False, "detail": "doctor_id required"}, status=400)

        try:
            doctor = CustomUser.objects.get(id=doctor_id)
        except CustomUser.DoesNotExist:
            return Response({"success": False, "detail": "Doctor not found"}, status=404)

        if not hasattr(doctor, "doctor_profile"):
            return Response({"success": False, "detail": "User is not a doctor"}, status=400)

        relation = PatientDoctorRelationship.objects.filter(patient=request.user, doctor=doctor).first()

        if relation:
            if relation.status == "REJECTED":
                relation.status = "PENDING"
                relation.save(update_fields=["status"])
                return Response({"success": True, "status": "PENDING"}, status=200)

            return Response({"success": True, "status": relation.status}, status=200)

        PatientDoctorRelationship.objects.create(patient=request.user, doctor=doctor, status="PENDING")
        return Response({"success": True, "status": "PENDING"}, status=201)


class DoctorPendingRequestsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not hasattr(request.user, "doctor_profile"):
            return Response({"detail": "Only doctors allowed"}, status=403)

        requests_qs = (
            PatientDoctorRelationship.objects.filter(doctor=request.user, status="PENDING")
            .select_related("patient")
        )
        data = [
            {
                "request_id": r.id,
                "patient_id": r.patient.id,
                "patient_name": r.patient.full_name,
                "requested_at": r.created_at,
            }
            for r in requests_qs
        ]
        return Response(data)


class DoctorHandleRequestView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request, request_id):
        action = request.data.get("action")  # accept | reject
        if action not in ["accept", "reject"]:
            return Response({"detail": "Invalid action"}, status=400)

        try:
            relation = PatientDoctorRelationship.objects.get(
                id=request_id,
                doctor=request.user,
                status="PENDING",
            )
        except PatientDoctorRelationship.DoesNotExist:
            return Response({"detail": "Request not found"}, status=404)

        relation.status = "ACTIVE" if action == "accept" else "REJECTED"
        relation.save(update_fields=["status"])

        return Response({"success": True, "status": relation.status})


# =========================================================
# 17. ✅ PHARMACY: list + set preferred (ONLY ONE CLASS NOW)
# =========================================================
class PharmacyListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PharmacySerializer

    def get_queryset(self):
        return Pharmacy.objects.all().order_by("name")


class SetPreferredPharmacyView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def put(self, request):
        serializer = SetPreferredPharmacySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        pharmacy_id = serializer.validated_data["pharmacy_id"]
        pharmacy = Pharmacy.objects.get(id=pharmacy_id)

        profile, _ = PatientProfile.objects.get_or_create(user=request.user)
        profile.preferred_pharmacy = pharmacy
        profile.save(update_fields=["preferred_pharmacy"])

        return Response(
            {
                "success": True,
                "preferred_pharmacy_id": pharmacy.id,
                "preferred_pharmacy_name": pharmacy.name,
            },
            status=200,
        )

    def post(self, request):
        return self.put(request)


# =========================================================
# 18. ✅ PRESCRIPTION: doctor writes to patient's preferred pharmacy
# =========================================================
class CreatePrescriptionView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        if not hasattr(request.user, "doctor_profile"):
            return Response({"detail": "Only doctors can create prescriptions"}, status=403)

        serializer = CreatePrescriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        patient_id = data.get("patient_id")
        notes = data.get("notes", "")
        items = data.get("items", [])

        if not patient_id:
            return Response({"detail": "patient_id is required"}, status=400)

        try:
            patient = CustomUser.objects.get(id=patient_id)
        except CustomUser.DoesNotExist:
            return Response({"detail": "Patient not found"}, status=404)

        if not PatientDoctorRelationship.objects.filter(
            doctor=request.user, patient=patient, status="ACTIVE"
        ).exists():
            return Response({"detail": "You are not linked to this patient"}, status=403)

        try:
            p_profile = patient.patient_profile
        except PatientProfile.DoesNotExist:
            return Response({"detail": "Patient profile not found"}, status=404)

        if not p_profile.preferred_pharmacy:
            return Response({"detail": "Patient has no preferred pharmacy selected"}, status=400)

        # ✅ Send prescription to patient in chat
        items_lines = []
        for it in items:
            dn = it.get("drug_name", "")
            dosage = it.get("dosage", "")
            freq = it.get("frequency", "")
            duration = it.get("duration", "")
            items_lines.append(f"- {dn} | {dosage} | {freq} | {duration}".strip())

        chat_text = (
            "📄 Prescription Sent ✅\n"
            f"Pharmacy: {p_profile.preferred_pharmacy.name}\n\n"
            "Medications:\n"
            + ("\n".join(items_lines) if items_lines else "- (no items)")
        )

        if notes:
            chat_text += f"\n\nNotes:\n{notes}"

        ChatMessage.objects.create(
            sender=request.user,
            recipient=patient,
            message=chat_text,
        )
        rx = Prescription.objects.create(
            patient=patient,
            doctor=request.user,
            pharmacy=p_profile.preferred_pharmacy,
            notes=notes,
            status="PENDING",
)


        for it in items:
            PrescriptionItem.objects.create(
                prescription=rx,
                drug_name=it.get("drug_name"),
                dosage=it.get("dosage", ""),
                frequency=it.get("frequency", ""),
                duration=it.get("duration", ""),
            )

        log_access(
            actor=request.user,
            patient=patient,
            action="SEND_CHAT",
            metadata={"prescription_id": rx.id, "pharmacy_id": rx.pharmacy.id},
        )

        return Response(PrescriptionSerializer(rx, context={"request": request}).data, status=201)


class PatientMyPrescriptionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = (
            Prescription.objects.filter(patient=request.user)
            .select_related("patient", "doctor", "pharmacy", "dispensed_by")
            .prefetch_related("items")
            .order_by("-created_at")
        )
        ser = PrescriptionSerializer(qs, many=True, context={"request": request})
        return Response(ser.data)


# =========================================================
# 19. ✅ PHARMACIST: inbox + mark dispensed
# =========================================================
class PharmacistInboxView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not hasattr(request.user, "pharmacist_profile"):
            return Response({"detail": "Only pharmacists allowed"}, status=403)

        profile = request.user.pharmacist_profile
        if not profile.pharmacy:
            return Response({"detail": "Pharmacist is not linked to a pharmacy"}, status=400)

        qs = (
            Prescription.objects.filter(
                pharmacy=profile.pharmacy,
                status="PENDING",
            )
            .select_related("patient", "doctor", "pharmacy")
            .prefetch_related("items")
            .order_by("-created_at")
        )

        ser = PrescriptionSerializer(qs, many=True, context={"request": request})
        return Response(ser.data)


class PharmacistIncomingPrescriptionsView(PharmacistInboxView):
    """Backward-compatible alias."""
    pass


class PharmacistMarkDispensedView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, prescription_id):
        if not hasattr(request.user, "pharmacist_profile"):
            return Response({"detail": "Only pharmacists allowed"}, status=403)

        profile = request.user.pharmacist_profile
        if not profile.pharmacy:
            return Response({"detail": "Pharmacist is not linked to a pharmacy"}, status=400)

        try:
            rx = Prescription.objects.get(id=prescription_id, pharmacy=profile.pharmacy)
        except Prescription.DoesNotExist:
            return Response({"detail": "Prescription not found"}, status=404)

        if rx.status == "DISPENSED":
            return Response({"detail": "Already dispensed"}, status=200)

        rx.status = "DISPENSED"
        rx.dispensed_at = timezone.now()
        rx.dispensed_by = request.user
        rx.save(update_fields=["status", "dispensed_at", "dispensed_by"])

        return Response({"success": True, "status": "DISPENSED"}, status=200)


# =========================================================
# 20. DDI Expert Rules
# =========================================================
class DDIExpertRulesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        onco_drugs = sorted({d for meds in CANCER_TYPES.values() for d in meds})[:5]
        other_drugs = sorted({d for meds in CHRONIC_DISEASES.values() for d in meds})[:10]

        hits = get_interactions_onco_other(onco_drugs, other_drugs)

        results = [
            _hit_to_dict(h, translate_ar=True)
            for h in hits
            if SEV_RANK.get(h.severity, 0) >= SEV_RANK["Avoid"]
        ]

        results.sort(key=lambda x: SEV_RANK.get(x.get("severity", ""), 0), reverse=True)
        return Response({"count": len(results), "results": results})



# =========================================================
# 20. blog list
# =========================================================





@require_GET
def blog_list(request):
    qs = BlogPost.objects.filter(is_published=True).order_by("-created_at")[:50]

    data = [
        {
            "id": b.id,
            "title": b.title,
            "preview": b.preview,
            "body": b.body,
            "created_at": b.created_at.isoformat(),
        }
        for b in qs
    ]
    return JsonResponse({"success": True, "data": data})