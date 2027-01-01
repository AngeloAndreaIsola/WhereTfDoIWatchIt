"""Endpoints under /api/importers/personal/. Refusals return {"error": code}."""
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import APIException
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from .services import personal_import
from .services.entitlement_selections import viewer_id
from .services.personal_import import PersonalImportError
from .services.watch_intention_preview import MAX_BYTES
from .views import _active_country

# Room for the multipart boundaries and headers around the file itself.
_MULTIPART_OVERHEAD = 16_384
_HISTORY_BYTES = 2 * 1024 * 1024


def _refused(code: str, status: int = 400) -> Response:
    return Response({"error": code}, status=status)


def _json_body(request) -> dict:
    try:
        data = request.data
    except APIException:
        data = None
    if not isinstance(data, dict):
        raise PersonalImportError("invalid_request")
    return data


@api_view(["POST"])
@parser_classes([MultiPartParser])
def preview(request):
    """Preview a list or dated CSV. Looks nothing up and stores nothing."""
    # Checked before the upload is touched, so a large file is never read.
    declared = request.META.get("CONTENT_LENGTH") or "0"
    if not declared.isdecimal() or int(declared) > _HISTORY_BYTES + _MULTIPART_OVERHEAD:
        return _refused("file_too_large", 413)
    try:
        upload, kind = request.FILES.get("file"), request.data.get("kind")
    except APIException:
        return _refused("invalid_request")
    if kind not in ("list", "history"):
        return _refused("unsupported_kind")
    if upload is None:
        return _refused("file_required")
    if upload.size > (_HISTORY_BYTES if kind == "history" else MAX_BYTES):
        return _refused("file_too_large", 413)
    try:
        if kind == "history":
            return Response(personal_import.preview_history(upload.read()))
        return Response(personal_import.preview_list(upload.read()))
    except PersonalImportError as exc:
        return _refused(exc.code)


@api_view(["POST"])
@parser_classes([JSONParser])
def match(request):
    """Search TMDb for at most ten titles. Stores only the number of requests."""
    try:
        data = _json_body(request)
        return Response(personal_import.match_rows(
            data.get("rows"), data.get("content_type"), user_id=viewer_id(request),
        ))
    except PersonalImportError as exc:
        return _refused(exc.code)


@api_view(["POST"])
@parser_classes([JSONParser])
def confirm(request):
    """Add at most ten chosen titles to the watchlist or watched history."""
    try:
        data = _json_body(request)
        return Response(personal_import.confirm_items(
            data.get("kind"), data.get("items"),
            user_id=viewer_id(request), country=_active_country(request),
        ))
    except PersonalImportError as exc:
        return _refused(exc.code)


@api_view(["POST"])
@parser_classes([JSONParser])
def undo(request):
    """Remove what one confirmed group added."""
    try:
        data = _json_body(request)
        return Response(personal_import.undo_import(
            data.get("undo_receipt"), user_id=viewer_id(request),
        ))
    except PersonalImportError as exc:
        return _refused(exc.code)
