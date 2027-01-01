"""Whose data work uses when no signed-in person asked for it (#96)."""
from django.conf import settings


def legacy_owner_id() -> int:
    """The owner of this single-person installation: ``WTDW_LEGACY_OWNER_ID`` or 1.

    Only for anonymous requests and for shared work that has no person, such as
    the title refresh queue. Code that acts for a person must pass their id.
    """
    configured = getattr(settings, "WTDW_LEGACY_OWNER_ID", None)
    return int(configured) if configured is not None else 1
