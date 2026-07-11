"""Actor identity extraction.

POC LIMITATION: the actor id is whatever the caller puts in the
``X-Actor-Id`` header -- it is required (never silently defaulted, since
"identity of the individual creating/modifying/deleting the record" is an
actual rule element) but it is NOT authenticated. Production upgrade path:
derive the actor from a verified OIDC/JWT identity instead of a
client-supplied header. See README "POC limitations".
"""

from __future__ import annotations

from fastapi import Header

from app.errors import BadRequestError


def require_actor_id(x_actor_id: str | None = Header(default=None, alias="X-Actor-Id")) -> str:
    if x_actor_id is None or not x_actor_id.strip():
        raise BadRequestError(
            "X-Actor-Id header is required -- every audit event must record who acted. "
            "(POC note: this identity is not authenticated -- see README.)"
        )
    return x_actor_id.strip()
