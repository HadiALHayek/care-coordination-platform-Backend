import os
from rest_framework import serializers
from django.contrib.auth import authenticate
from datetime import datetime
from django.db import transaction
from .models import (
    CustomUser,
    MammoScan,
    PatientProfile,
    DoctorProfile,
    PatientDoctorRelationship,
    MRIScan,
    Pharmacy,
    Prescription,
    PrescriptionItem,
)

SYRIA_GOVERNORATES_SET = {
    "Damascus",
    "Rif Dimashq",
    "Aleppo",
    "Homs",
    "Hama",
    "Latakia",
    "Tartus",
    "Idlib",
    "Deir ez-Zor",
    "Raqqa",
    "Al-Hasakah",
    "Daraa",
    "As-Suwayda",
    "Quneitra",
}
# ==========================
# USER REGISTRATION
# ==========================
class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    phone_number = serializers.CharField(required=False, allow_blank=True)
    emergency_contact_number = serializers.CharField(required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True)
    date_of_birth = serializers.DateField(required=False)
    weight_kg = serializers.FloatField(required=False)
    gender = serializers.ChoiceField(choices=[("M","Male"),("F","Female"),("O","Other")], required=False)
    privacy_setting = serializers.ChoiceField(
        choices=[("PRIVATE","Private"),("LINKED_DOCTORS","Linked Doctors"),("ALL_DOCTORS","All Doctors")],
        default="LINKED_DOCTORS"
    )

    class Meta:
        model = CustomUser
        fields = ["email", "full_name", "password",
                  "phone_number", "emergency_contact_number", "address",
                  "date_of_birth", "weight_kg", "gender", "privacy_setting"]

    def create(self, validated_data):
        password = validated_data.pop("password")

        # Extract profile fields
        profile_data = {k: validated_data.pop(k, None) for k in [
            "phone_number", "emergency_contact_number", "address",
            "date_of_birth", "weight_kg", "gender", "privacy_setting"
        ]}

        user = CustomUser(**validated_data)
        user.set_password(password)
        user.save()

        # Save patient profile with the data from registration
        PatientProfile.objects.create(
            user=user,
            phone_number=profile_data.get("phone_number", ""),
            emergency_contact_number=profile_data.get("emergency_contact_number", ""),
            address=profile_data.get("address", ""),
            date_of_birth=profile_data.get("date_of_birth"),
            weight_kg=profile_data.get("weight_kg"),
            gender=profile_data.get("gender") or "M",
            privacy_setting=profile_data.get("privacy_setting") or "LINKED_DOCTORS",
        )

        return user



# ==========================
# DOCTOR REGISTRATION
# ==========================
class DoctorRegistrationSerializer(serializers.Serializer):
    full_name = serializers.CharField()
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=6)

    specialization = serializers.CharField(required=False, allow_blank=True)

    # ✅ Same fields as admin add_doctor
    gender = serializers.ChoiceField(
        choices=[("M", "Male"), ("F", "Female"), ("O", "Other")],
        required=False,
        allow_null=True,
    )

    # ✅ DRF parses "YYYY-MM-DD" automatically
    date_of_birth = serializers.DateField(required=False, allow_null=True)

    phone_number = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    clinic_phone_number = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    # clinic_address = governorate selection
    clinic_address = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    certifications = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate_email(self, value):
        v = (value or "").strip().lower()
        if CustomUser.objects.filter(email=v).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return v

    def validate_clinic_address(self, value):
        if value in (None, "", "null"):
            return None
        v = value.strip()
        if v not in SYRIA_GOVERNORATES_SET:
            raise serializers.ValidationError("Invalid governorate selected for clinic_address.")
        return v

    def create(self, validated_data):
        full_name = (validated_data.get("full_name") or "").strip()
        email = validated_data.get("email")  # already normalized by validate_email
        password = validated_data.get("password")

        specialization = (validated_data.get("specialization") or "").strip()

        gender = validated_data.get("gender") or None
        date_of_birth = validated_data.get("date_of_birth")  # date or None

        phone_number = validated_data.get("phone_number") or None
        clinic_phone_number = validated_data.get("clinic_phone_number") or None
        clinic_address = validated_data.get("clinic_address") or None
        certifications = validated_data.get("certifications") or None

        with transaction.atomic():
            user = CustomUser.objects.create_user(
                email=email,
                password=password,
            )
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

        return user



# ==========================
# LOGIN SERIALIZER
# ==========================
class UserLoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField()

    def validate(self, data):
        user = authenticate(
            username=data["email"],
            password=data["password"]
        )
        if not user:
            raise serializers.ValidationError("Invalid email or password")

        data["user"] = user
        return data


# ==========================
# USER PROFILE SERIALIZER
# ==========================


class UserProfileSerializer(serializers.ModelSerializer):
    relationship_status = serializers.SerializerMethodField()
    clinic_address = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = ["id", "email", "full_name", "clinic_address", "relationship_status"]

    def get_clinic_address(self, obj):
        profile = getattr(obj, "doctor_profile", None)
        return getattr(profile, "clinic_address", None) if profile else None

    def get_relationship_status(self, doctor_obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return "NONE"

        if hasattr(request.user, "doctor_profile"):
            return "NONE"

        rel = PatientDoctorRelationship.objects.filter(
            patient=request.user,
            doctor=doctor_obj
        ).first()

        return rel.status if rel else "NONE"



# ==========================
# PATIENT PROFILE SERIALIZER
# ==========================
class PatientProfileSerializer(serializers.ModelSerializer):
    preferred_pharmacy_id = serializers.IntegerField(source="preferred_pharmacy.id", read_only=True)
    preferred_pharmacy_name = serializers.CharField(source="preferred_pharmacy.name", read_only=True)

    class Meta:
        model = PatientProfile
        fields = [
            "gender",
            "date_of_birth",
            "weight_kg",
            "privacy_setting",
            "phone_number",
            "emergency_contact_number",
            "address",
            "preferred_pharmacy_id",
            "preferred_pharmacy_name",
        ]


# ==========================
# Latest Scan Serializer
# ==========================

class LatestScanSerializer(serializers.ModelSerializer):
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = MRIScan
        fields = ["id", "scan_type", "scan_date", "ai_result", "ai_confidence", "status", "pdf_url"]

    
def get_pdf_url(self, obj):
    if obj.pdf_file:
        try:
            if not os.path.exists(obj.pdf_file.path):
                return None
        except Exception:
            return None

        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.pdf_file.url)
        return obj.pdf_file.url
    return None

# ==========================
# DOCTOR PROFILE SERIALIZER
# ==========================
class DoctorProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = DoctorProfile
        fields = "__all__"


# ==========================
# PATIENT ↔ DOCTOR RELATIONSHIP SERIALIZER
# ==========================
class PatientDoctorRelationshipSerializer(serializers.ModelSerializer):
    class Meta:
        model = PatientDoctorRelationship
        fields = "__all__"


# ==========================
# MRI SCAN SERIALIZER (fixed)
# ==========================
class MRIScanSerializer(serializers.ModelSerializer):
    patient_id = serializers.IntegerField(source="patient.id", read_only=True)
    patient_name = serializers.CharField(source="patient.full_name", read_only=True)
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = MRIScan
        fields = [
            "id",
            "scan_type",
            "scan_date",
            "ai_result",
            "ai_confidence",
            "status",
            "patient_id",
            "patient_name",
            "pdf_url",
        ]

    def get_pdf_url(self, obj):
        if obj.pdf_file:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.pdf_file.url)
            return obj.pdf_file.url
        return None



# ==========================
# Mamo Serializer 
# ==========================


class MammoScanSerializer(serializers.ModelSerializer):
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = MammoScan
        fields = ["id", "scan_date", "status", "ai_label", "ai_prob_malignant", "ai_threshold", "pdf_url"]

    def get_pdf_url(self, obj):
        if not obj.pdf_file:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.pdf_file.url) if request else obj.pdf_file.url


# ==========================
# Pharmacy Serializer 
# ==========================

class PharmacySerializer(serializers.ModelSerializer):
    class Meta:
        model = Pharmacy
        fields = ["id", "name", "phone_number", "address", "latitude", "longitude"]


class SetPreferredPharmacySerializer(serializers.Serializer):
    pharmacy_id = serializers.IntegerField()


class PrescriptionItemCreateSerializer(serializers.Serializer):
    drug_name = serializers.CharField()
    dosage = serializers.CharField(required=False, allow_blank=True)
    frequency = serializers.CharField(required=False, allow_blank=True)
    duration = serializers.CharField(required=False, allow_blank=True)


class CreatePrescriptionSerializer(serializers.Serializer):
    patient_id = serializers.IntegerField()
    notes = serializers.CharField(required=False, allow_blank=True)
    items = PrescriptionItemCreateSerializer(many=True)


class PrescriptionItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrescriptionItem
        fields = ["drug_name", "dosage", "frequency", "duration"]


class PrescriptionSerializer(serializers.ModelSerializer):
    items = PrescriptionItemSerializer(many=True, read_only=True)

    patient_name = serializers.CharField(source="patient.full_name", read_only=True)
    doctor_name = serializers.CharField(source="doctor.full_name", read_only=True)
    pharmacy_name = serializers.CharField(source="pharmacy.name", read_only=True)

    class Meta:
        model = Prescription
        fields = [
            "id",
            "patient", "patient_name",
            "doctor", "doctor_name",
            "pharmacy", "pharmacy_name",
            "notes",
            "status",
            "created_at",
            "dispensed_at",
            "items",
        ]
