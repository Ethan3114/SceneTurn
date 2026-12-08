import base64
import hmac
import json
import logging
import time
from ipaddress import ip_address
from urllib.parse import urlsplit

from app.core.errors import AppError
from app.core.security import read_master_key
from app.models import Asset, Generation
from app.services.projects import require_project
from app.services.wan import HAPPYWAN


REFERENCE_PREFIX = "/api/v1/video-reference"
REFERENCE_SECONDS = 30 * 60
FETCHABLE_STATUSES = {"queued", "submitting", "submission_unknown", "processing", "query_interrupted", "downloading"}


class OmitVideoReferenceAccessLog(logging.Filter):
    def filter(self, record):
        args = record.args
        return not (isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str)
                    and args[2].startswith(REFERENCE_PREFIX + "/"))


def _public_origin(settings):
    origin = urlsplit(settings.frontend_origin)
    host = origin.hostname
    if (origin.scheme != "https" or not host or origin.username is not None or origin.password is not None
            or origin.path not in ("", "/") or origin.query or origin.fragment):
        return None
    try:
        public = ip_address(host).is_global
    except ValueError:
        public = "." in host and not host.endswith((".localhost", ".local", ".internal"))
    return f"https://{origin.netloc}" if public else None


def _unavailable():
    return AppError(404, "VIDEO_REFERENCE_UNAVAILABLE", "视频参考图地址无效或已过期")


def reference_signature(settings, generation, asset, expires: int) -> str:
    fields = ["sceneturn.video-reference.v1", generation.id, generation.owner_id, generation.project_id, generation.input_hash,
              asset.id, asset.project_id, asset.sha256, asset.mime_type, asset.bytes, expires]
    return hmac.digest(read_master_key(settings), json.dumps(fields, separators=(",", ":")).encode(), "sha256").hex()


def _attachment(generation, asset):
    if (generation.status not in FETCHABLE_STATUSES or generation.input_json.get("model") != HAPPYWAN
            or asset.owner_id != generation.owner_id):
        raise _unavailable()
    attachments = generation.input_json.get("canvasMedia") or generation.input_json.get("boundaryFrames", {}).get("frames", [])
    for item in attachments:
        if (item["type"] in {"reference_image", "first_frame", "last_frame"} and item["assetId"] == asset.id
                and item["sha256"] == asset.sha256 and item.get("assetProjectId", generation.project_id) == asset.project_id):
            return item
    raise _unavailable()


def image_media_source(settings, generation, asset, data):
    origin = _public_origin(settings) if generation is not None and generation.input_json.get("model") == HAPPYWAN else None
    if origin:
        _attachment(generation, asset)
        expires = int(time.time()) + REFERENCE_SECONDS
        signature = reference_signature(settings, generation, asset, expires)
        return {"url": f"{origin}{REFERENCE_PREFIX}/{generation.id}/{asset.id}/{expires}/{signature}"}
    return {"url": f"data:{asset.mime_type};base64,{base64.b64encode(data).decode()}"}


def resolve_reference(session, settings, generation_id, asset_id, expires, signature):
    now = int(time.time())
    if not (now < expires <= now + REFERENCE_SECONDS and len(signature) == 64 and signature.isascii()):
        raise _unavailable()
    generation = session.get(Generation, generation_id)
    asset = session.get(Asset, asset_id)
    if generation is None or asset is None:
        raise _unavailable()
    expected = reference_signature(settings, generation, asset, expires)
    if not hmac.compare_digest(expected, signature):
        raise _unavailable()
    item = _attachment(generation, asset)
    require_project(session, generation.project_id, generation.owner_id)
    if asset.project_id != generation.project_id:
        require_project(session, asset.project_id, generation.owner_id)
    return asset, item["type"]
