from django.urls import path

from api.ddi_views import DDICatalogView, DDIInteractionsView

from .views import (
    MammoScanUploadView,
    RegistrationView,
    DoctorRegistrationView,
    LoginView,

    ProfileUpdateView,
    MRIScanView,
    DoctorDiagnosisView,

    PatientDoctorRelationshipView,
    DoctorListView,
    DoctorPatientsView,
    DoctorPatientDetailView,
    DoctorPatientScansView,

    DoctorRequestView,
    DoctorPendingRequestsView,
    DoctorHandleRequestView,

    SendChatMessageView,
    GetChatMessagesView,
    ChatPartnersView,
    SendReportToDoctor,

    DoctorSelfProfileView,
    DoctorStatsView,

    PharmacyListView,
    SetPreferredPharmacyView,
    CreatePrescriptionView,
    PatientMyPrescriptionsView,

    PharmacistInboxView,
    PharmacistMarkDispensedView,

    DDIExpertRulesView,

    blog_list,  # ✅ ADD THIS
)

urlpatterns = [
    # AUTH
    path("register/", RegistrationView.as_view(), name="register"),
    path("register/doctor/", DoctorRegistrationView.as_view(), name="register-doctor"),
    path("login/", LoginView.as_view(), name="login"),

    # PROFILE
    path("profile/", ProfileUpdateView.as_view(), name="profile"),

    # MRI SCANS
    path("scan/", MRIScanView.as_view(), name="scan"),
    path("scan/<int:scan_id>/diagnose/", DoctorDiagnosisView.as_view(), name="diagnose"),
    path("mammo/upload/", MammoScanUploadView.as_view(), name="mammo_upload"),

    # DOCTOR / PATIENT RELATIONSHIPS
    path("doctor/link/", PatientDoctorRelationshipView.as_view(), name="link-doctor"),
    path("doctor/list/", DoctorListView.as_view(), name="doctor-list"),
    path("doctor/patients/", DoctorPatientsView.as_view(), name="doctor-patients"),
    path("doctor/patient/<int:patient_id>/", DoctorPatientDetailView.as_view(), name="doctor-patient-detail"),
    path("doctor/patient/<int:patient_id>/scans/", DoctorPatientScansView.as_view(), name="doctor-patient-scans"),

    # REQUEST FLOW
    path("doctor/requests/", DoctorRequestView.as_view(), name="doctor-request-create"),
    path("doctor/requests/pending/", DoctorPendingRequestsView.as_view(), name="doctor-requests-pending"),
    path("doctor/requests/<int:request_id>/handle/", DoctorHandleRequestView.as_view(), name="doctor-requests-handle"),

    # CHAT
    path("chat/partners/", ChatPartnersView.as_view(), name="chat-partners"),
    path("chat/send/", SendChatMessageView.as_view(), name="chat-send"),
    path("chat/<int:user_id>/", GetChatMessagesView.as_view(), name="chat-history"),
    path("send-report/", SendReportToDoctor.as_view(), name="send-report"),

    # ✅ DOCTOR PROFILE (GET + PUT in same endpoint)
    path("doctor/profile/", DoctorSelfProfileView.as_view(), name="doctor-profile-self"),

    # DOCTOR STATS
    path("doctor/stats/", DoctorStatsView.as_view(), name="doctor-stats"),

    # PHARMACIES
    path("pharmacies/", PharmacyListView.as_view(), name="pharmacy-list"),
    path("pharmacies/preferred/", SetPreferredPharmacyView.as_view(), name="pharmacy-set-preferred"),

    # PRESCRIPTIONS
    path("prescriptions/create/", CreatePrescriptionView.as_view(), name="prescription-create"),
    path("prescriptions/mine/", PatientMyPrescriptionsView.as_view(), name="prescription-mine"),

    # PHARMACIST
    path("pharmacist/prescriptions/", PharmacistInboxView.as_view(), name="pharmacist-inbox"),
    path("pharmacist/prescriptions/<int:prescription_id>/dispense/", PharmacistMarkDispensedView.as_view(), name="pharmacist-dispense"),

    # DDI
    path("ddi/catalog/", DDICatalogView.as_view()),
    path("ddi/interactions/", DDIInteractionsView.as_view()),
    path("ddi/expert-rules/", DDIExpertRulesView.as_view()),

    # ✅ BLOGS API (function view)
    path("blogs/", blog_list, name="blog_list"),
]
