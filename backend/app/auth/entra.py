"""
auth/entra.py - Who is calling the API? (Microsoft Entra ID)

  1. The user signs in with MSAL in the Angular app and gets an access token for this API.
  2. The browser sends it on every request:  Authorization: Bearer <token>
  3. We check the token's signature (Microsoft's public keys), issuer,
     audience and expiry.
  4. The endpoint receives a `CurrentUser`.

Endpoints get the user with:
    user: CurrentUser = Depends(get_current_user)
and restrict by App Role with:
    dependencies=[Depends(require_roles("Admin"))]
"""

from dataclasses import dataclass, field

import jwt                                   # PyJWT: reads and checks tokens
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient                  # Downloads Microsoft's signing keys

from app.config import Settings, get_settings

# Reads "Authorization: Bearer <token>". auto_error=False lets us return our own 401 message.
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    object_id: str                                   # 'oid' - unique user ID in Entra ID
    name: str | None = None
    email: str | None = None
    roles: list[str] = field(default_factory=list)   # App roles, e.g. "Admin"
    scopes: list[str] = field(default_factory=list)  # Delegated permissions ('scp')


# One key downloader per key URL; keys are cached, not fetched on every request.
_jwks_clients: dict[str, PyJWKClient] = {}


def _get_jwks_client(jwks_uri: str) -> PyJWKClient:
    if jwks_uri not in _jwks_clients:
        _jwks_clients[jwks_uri] = PyJWKClient(jwks_uri, cache_keys=True, lifespan=3600)
    return _jwks_clients[jwks_uri]


def validate_token(token: str, settings: Settings) -> dict:
    """Checks an Entra ID access token and returns its claims. Raises jwt.PyJWTError if invalid."""
    signing_key = _get_jwks_client(settings.jwks_uri).get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],              # Entra ID signs tokens with RS256
        audience=settings.valid_audiences, # Meant for THIS API
        issuer=settings.issuer,            # Issued by OUR tenant
        leeway=60,                         # Allow 60 s of clock difference between servers
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    """FastAPI dependency: returns the calling user, or stops the request with 401."""
    unauthorized = {"WWW-Authenticate": "Bearer"}

    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token", headers=unauthorized)

    try:
        claims = validate_token(credentials.credentials, settings)
    except jwt.PyJWTError as exc:
        # Don't echo the exact reason to the caller; it helps attackers. Log it instead if needed.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token", headers=unauthorized) from exc

    return CurrentUser(
        object_id=claims.get("oid") or claims.get("sub", ""),
        name=claims.get("name"),
        email=claims.get("preferred_username"),
        roles=claims.get("roles", []),
        scopes=claims.get("scp", "").split(),   # 'scp' is space-separated text
    )


def require_roles(*required_roles: str):
    """Restricts an endpoint to users who have ALL the given App Roles (else 403)."""

    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not set(required_roles).issubset(user.roles):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have the required role")
        return user

    return checker
