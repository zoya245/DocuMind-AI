"""Clerk session-token authentication for the DRF API.

The frontend authenticates through Clerk and sends the short-lived Clerk
session JWT as a normal ``Authorization: Bearer <token>`` header. This class
verifies the token against Clerk's published JWKS, then maps the stable
Clerk user id (the ``sub`` claim) onto a local Django user so all existing
per-user ownership logic keeps working unchanged.

Configuration (root .env):
    CLERK_ISSUER            e.g. https://verified-mammuth-71.clerk.accounts.dev
    CLERK_PUBLISHABLE_KEY   optional fallback — the issuer domain is derived
                            from it when CLERK_ISSUER is not set.
    CLERK_ALLOWED_ORIGINS   optional comma list checked against the token's
                            ``azp`` claim (defaults to CORS_ALLOWED_ORIGINS).
"""

import base64
import logging

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework import authentication, exceptions

logger = logging.getLogger(__name__)

User = get_user_model()


def clerk_issuer() -> str:
    """Resolve the Clerk issuer URL from settings/env."""
    issuer = getattr(settings, "CLERK_ISSUER", "")
    if issuer:
        return issuer.rstrip("/")

    pk = getattr(settings, "CLERK_PUBLISHABLE_KEY", "")
    if pk.startswith("pk_test_"):
        return "https://" + _decode_pk_test(pk[len("pk_test_"):]).rstrip("$")
    if pk.startswith("pk_live_"):
        reversed_payload = pk[len("pk_live_"):][::-1]
        return "https://" + _decode_b64url(reversed_payload).rstrip("$")

    # 401 (not 500): the request is effectively unauthenticatable until the
    # server is configured, and DRF maps AuthenticationFailed to a clean,
    # client-handleable response.
    logger.error(
        "Clerk authentication is not configured: set CLERK_ISSUER or "
        "CLERK_PUBLISHABLE_KEY in the backend environment."
    )
    raise exceptions.AuthenticationFailed(
        "Server auth is not configured (missing Clerk issuer)."
    )


def _decode_b64url(payload: str) -> str:
    padded = payload + "=" * (-len(payload) % 4)
    return base64.urlsafe_b64decode(padded.encode()).decode()


# pk_test keys carry the domain as plain base64url; pk_live keys reverse it.
_decode_pk_test = _decode_b64url


class ClerkAuthentication(authentication.BaseAuthentication):
    """Authenticate requests bearing a Clerk session JWT."""

    keyword = "Bearer"

    def __init__(self):
        # PyJWKClient fetches and caches the JWKS document and resolves the
        # right signing key per token `kid`, refreshing on unknown keys.
        self._jwks_client = None
        self._jwks_issuer = None

    def authenticate(self, request):
        header = authentication.get_authorization_header(request).split()
        if not header or header[0].lower() != b"bearer":
            return None  # no credentials → AnonymousUser → permission denied

        if len(header) != 2:
            raise exceptions.AuthenticationFailed("Invalid Authorization header.")

        token = header[1].decode()
        issuer = clerk_issuer()

        try:
            payload = self._decode(token, issuer)
        except jwt.ExpiredSignatureError:
            raise exceptions.AuthenticationFailed("Token expired.")
        except jwt.InvalidTokenError as exc:
            raise exceptions.AuthenticationFailed(f"Invalid token: {exc}")

        self._check_azp(payload)

        user = self._get_or_create_user(payload)
        if user is None:
            raise exceptions.AuthenticationFailed("Could not resolve Clerk user.")
        return (user, payload)

    def _decode(self, token: str, issuer: str) -> dict:
        if self._jwks_client is None or self._jwks_issuer != issuer:
            self._jwks_client = jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json")
            self._jwks_issuer = issuer

        signing_key = self._jwks_client.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=issuer,
            options={"verify_aud": False},  # Clerk session tokens carry no aud
        )

    def _check_azp(self, payload: dict) -> None:
        """Reject tokens minted for origins we do not allow."""
        azp = payload.get("azp")
        allowed = [
            o.strip().rstrip("/")
            for o in getattr(settings, "CLERK_ALLOWED_ORIGINS", [])
            if o.strip()
        ]
        if azp and allowed and azp.rstrip("/") not in allowed:
            raise exceptions.AuthenticationFailed(f"Unauthorized origin: {azp}")

    def _get_or_create_user(self, payload: dict):
        sub = payload.get("sub")
        if not sub:
            return None

        user, created = User.objects.get_or_create(
            username=sub,
            defaults={
                "email": payload.get("email") or "",
                "first_name": payload.get("given_name") or "",
                "last_name": payload.get("family_name") or "",
            },
        )
        if created:
            logger.info("Provisioned local user %s from Clerk sub %s", user.pk, sub)
        return user
