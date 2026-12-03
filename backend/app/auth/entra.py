"""
auth/entra.py - Who is calling the API?

DUMMY MODE (USE_DUMMY_SERVICES=true)
    No sign-in. Every request is treated as the same local user, "local-user".
    The frontend sends no token.

AZURE MODE (USE_DUMMY_SERVICES=false)
    Microsoft Entra ID sign-in is REQUIRED:
      1. The user signs in with MSAL in the Angular app and gets an access token for this API.
      2. The browser sends it:  Authorization: Bearer <token>
      3. We check the token's signature (Microsoft's public keys), issuer,
         audience and expiry.
      4. The endpoint receives a `CurrentUser`.

Endpoints get the user with:
    user: CurrentUser = Depends(get_current_user)
"""

# ---------------------------------------------------------------- imports
from dataclasses import dataclass, field

import jwt                                       # PyJWT: reads and checks tokens (JWTs)
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient                      # Downloads Microsoft's public signing keys

from app.config import Settings, get_settings

# Reads the "Authorization: Bearer <token>" header.
# auto_error=False: if the header is missing, give us None instead of failing,
# so we can decide what to do (dummy mode doesn't need it).
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    """The person calling the API."""
    object_id: str                                   # 'oid' - unique user ID in Entra ID
    name: str | None = None                          # Display name
    email: str | None = None                         # Sign-in name / email
    roles: list[str] = field(default_factory=list)   # App roles, e.g. "Admin"
    scopes: list[str] = field(default_factory=list)  # Delegated permissions ('scp' claim)


# The fixed user for dummy mode. Has the Admin role so you can try every endpoint.
LOCAL_DUMMY_USER = CurrentUser(
    object_id="local-user",
    name="Local User",
    email="local-user@localhost",
    roles=["Admin"],
)

# Cache of key downloaders, one per key URL, so keys aren't downloaded on every request.
_jwks_clients: dict[str, PyJWKClient] = {}


def _get_jwks_client(jwks_uri: str) -> PyJWKClient:
    """Returns the (cached) client that fetches Microsoft's signing keys."""
    if jwks_uri not in _jwks_clients:
        _jwks_clients[jwks_uri] = PyJWKClient(jwks_uri, cache_keys=True)
    return _jwks_clients[jwks_uri]


def validate_token(token: str, settings: Settings) -> dict:
    """Checks an Entra ID access token and returns its claims. Raises jwt.PyJWTError if invalid."""
    # The app isn't configured: this is a server problem (becomes a 500 error), not the caller's fault.
    if not settings.azure_tenant_id or not settings.azure_api_client_id:
        raise RuntimeError("AZURE_TENANT_ID and AZURE_API_CLIENT_ID must be set in Azure mode")

    # Find the public key that matches the token's "kid" (key ID) header.
    signing_key = _get_jwks_client(settings.jwks_uri).get_signing_key_from_jwt(token)

    # Check signature, expiry, audience (meant for our API) and issuer (from our tenant).
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],              # Entra ID signs tokens with RS256
        audience=settings.valid_audiences,
        issuer=settings.issuer,
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    """FastAPI dependency: returns the calling user, or stops the request with 401."""

    # ---- DUMMY MODE: no sign-in at all.
    if settings.use_dummy_services:
        return LOCAL_DUMMY_USER

    # ---- AZURE MODE: a valid Entra ID token is required.
    # This header tells the caller "you need a Bearer token".
    unauthorized = {"WWW-Authenticate": "Bearer"}

    # No Authorization header at all.
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token", headers=unauthorized)

    # A header was sent: check the token.
    try:
        claims = validate_token(credentials.credentials, settings)
    except jwt.PyJWTError as exc:
        # Bad signature, expired, wrong audience/issuer, or not a token at all.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Invalid token: {exc}", headers=unauthorized) from exc

    # Token is valid: build our user from its claims (the data inside the token).
    return CurrentUser(
        object_id=claims.get("oid") or claims.get("sub", ""),
        name=claims.get("name"),
        email=claims.get("preferred_username"),
        roles=claims.get("roles", []),
        scopes=claims.get("scp", "").split(),   # 'scp' is space-separated text
    )


def require_roles(*required_roles: str):
    """
    Restricts an endpoint to users with certain Entra ID App Roles.
        @router.get("/admin", dependencies=[Depends(require_roles("Admin"))])
    """

    # The actual check. FastAPI first runs get_current_user, then this.
    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        # Every required role must be in the user's roles, otherwise 403 Forbidden.
        if not set(required_roles).issubset(user.roles):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have the required role")
        return user

    return checker
