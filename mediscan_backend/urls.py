from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),                      # Django admin
    path('api/', include('api.urls')),                    # API routes
    path('admin-panel/', include('admin_panel.urls')),
    path("pharmacist_panel/", include("pharmacist_panel.urls")),    # ⭐ Custom Admin Dashboard
    path("favicon.ico", lambda request: HttpResponse(status=204)),
]

# Serve media files (PDFs, images, etc.)
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
