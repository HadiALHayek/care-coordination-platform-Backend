# api/ws_token_auth.py
from urllib.parse import parse_qs
from channels.db import database_sync_to_async

@database_sync_to_async
def get_user_from_token(token_key):
    # Import inside the function (after Django apps are ready)
    from rest_framework.authtoken.models import Token
    try:
        return Token.objects.select_related("user").get(key=token_key).user
    except Token.DoesNotExist:
        return None

class TokenAuthMiddleware:
    """
    Token auth middleware for Channels.
    Usage: TokenAuthMiddleware(URLRouter(...))
    """
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        query_string = scope.get("query_string", b"").decode()
        params = parse_qs(query_string)
        token_key = params.get("token", [None])[0]

        user = await get_user_from_token(token_key) if token_key else None
        scope["user"] = user  # None if not authenticated

        return await self.inner(scope, receive, send)
