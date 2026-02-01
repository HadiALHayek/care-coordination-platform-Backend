from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="admin_dashboard"),
    path("login/", views.admin_login, name="admin_login"),
    path("logout/", views.admin_logout, name="admin_logout"),

    path("doctors/", views.list_doctors, name="admin_doctors"),
    path("doctors/<int:doctor_id>/logs/", views.doctor_activity_logs, name="doctor_activity_logs"),

    path("patients/", views.list_patients, name="admin_patients"),

    # NEW IMPROVED LOG VIEWER
    path("logs/all/", views.audit_logs_full, name="audit_logs_full"),
    path("patients/<int:patient_id>/logs/", views.patient_activity_logs, name="patient_activity_logs"),

    path("doctors/add/", views.add_doctor, name="admin_add_doctor"),
    path("pharmacists/add/", views.add_pharmacist, name="admin_add_pharmacist"),
    path("doctors/<int:doctor_id>/edit/", views.edit_doctor, name="admin_edit_doctor"),



    path("blogs/", views.list_blogs, name="admin_blogs"),
    path("blogs/add/", views.add_blog, name="admin_add_blog"),
    path("blogs/<int:blog_id>/edit/", views.edit_blog, name="admin_edit_blog"),
    path("blogs/<int:blog_id>/toggle/", views.toggle_blog_publish, name="admin_toggle_blog"),
    path("blogs/<int:blog_id>/delete/", views.delete_blog, name="admin_delete_blog"),
]

