import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mediscan_backend.settings")

from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter

# ✅ This initializes Django and loads INSTALLED_APPS
django_asgi_app = get_asgi_application()

# ✅ Import AFTER apps are loaded (prevents AppRegistryNotReady)
from api.ws_token_auth import TokenAuthMiddleware
from api.routing import websocket_urlpatterns

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": TokenAuthMiddleware(
        URLRouter(websocket_urlpatterns)
    ),
})
