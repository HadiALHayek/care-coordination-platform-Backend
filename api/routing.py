"""
WebSocket URL Routing Configuration

Defines WebSocket URL patterns for real-time chat functionality.
"""

from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    # Chat WebSocket endpoint
    # Format: ws://host/ws/chat/{user_id}/
    # Example: ws://localhost:8000/ws/chat/123/?token=your_token_here
    re_path(r"ws/chat/(?P<user_id>\d+)/?$", consumers.ChatConsumer.as_asgi()),]

