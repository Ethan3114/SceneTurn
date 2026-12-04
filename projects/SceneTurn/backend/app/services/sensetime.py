import base64
import hashlib
import io
import re

import httpx
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field


MODEL = "sensenova-u1.5-fast"
BASE_URL = "https://token.sensenova.cn/v1"
MAX_IMAGE_BYTES = 32 * 1024 * 1024
IMAGE_RECEIPT_TIMEOUT_SECONDS = 180


class SenseTimeItem(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    b64_json: str = Field(min_length=1, max_length=MAX_IMAGE_BYTES * 2)


class SenseTimeResponse(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    data: list[SenseTimeItem] = Field(min_length=1, max_length=1)


def rejected_request_diagnostic(response: httpx.Response, attempt: int) -> dict:
    record = {"attempt": attempt, "httpStatus": response.status_code,
              "responseBodySHA256": hashlib.sha256(response.content).hexdigest()}
    if "sensetime_request_bytes" in response.extensions:
        record["requestBytes"] = response.extensions["sensetime_request_bytes"]
    for name in ("x-request-id", "x-trace-id", "request-id"):
        value = response.headers.get(name, "")
        if re.fullmatch(r"[a-fA-F0-9-]{16,80}", value):
            record["providerRequestId"] = value
            break
    # 原始错误可能带有用户提示词或图片，持久化范围只限错误代号与固定分类。
    body = response.content[:8192].decode("utf-8", errors="replace")
    if len(response.content) <= 65536 and response.headers.get("content-type", "").lower().startswith("application/json"):
        try:
            obj = response.json()
        except ValueError:
            obj = None
        err = obj.get("error", obj) if isinstance(obj, dict) else None
        if isinstance(err, dict):
            code = str(err.get("code") or err.get("type") or "")
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) and not code.lower().startswith(("sk-", "bearer")):
                record["providerErrorCode"] = code
    phrases = (("request_entity_too_large", ("entity too large", "payload too large", "request body too large", "body size exceeds", "请求体过大")),
               ("invalid_image", ("invalid image", "failed to decode image", "图片解码失败")),
               ("gateway_timeout", ("gateway time-out", "gateway timeout")),
               ("bad_gateway", ("bad gateway",)), ("service_unavailable", ("service unavailable",)),
               ("internal_server_error", ("internal server error",)))
    lowered = body.lower()
    for reason, markers in phrases:
        if any(marker in lowered for marker in markers):
            record["reason"] = reason
            break
    return record


def image_size(width: int, height: int) -> str:
    if not (512 <= width <= 4096 and 512 <= height <= 4096 and width % 32 == height % 32 == 0 and max(width, height) <= min(width, height) * 3):
        raise ValueError("商汤图片宽高须为512至4096之间的32倍数，长宽比不得超过3")
    return f"{width}x{height}"


def decode_image(payload: dict, width: int, height: int) -> bytes:
    response = SenseTimeResponse.model_validate(payload)
    raw = base64.b64decode(response.data[0].b64_json, validate=True)
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("商汤图片超过大小上限")
    with Image.open(io.BytesIO(raw)) as image:
        if image.format != "PNG" or image.size != (width, height):
            raise ValueError("商汤图片格式或尺寸与确认参数不一致")
        image.verify()
    return raw


async def submit_image(key: str, request: dict, references: list[tuple[str, bytes]]) -> httpx.Response:
    payload = {"model": MODEL, "prompt": request["prompt"], "n": 1,
        "size": image_size(request["width"], request["height"]), "watermark": False,
        "prompt_extend": False, "response_format": "b64_json", "output_format": "png"}
    if len(references) > 5:
        raise ValueError("商汤参考图片最多5张")
    if references:
        payload["images"] = [{"image_url": f"data:{mime};base64,{base64.b64encode(raw).decode()}"} for mime, raw in references]
    endpoint = "/images/edits" if references else "/images/generations"
    async with httpx.AsyncClient(timeout=IMAGE_RECEIPT_TIMEOUT_SECONDS, trust_env=False) as client:
        response = await client.post(BASE_URL + endpoint, headers={"Authorization": f"Bearer {key}"}, json=payload)
        length = response.request.headers.get("content-length", "")
        if length.isdecimal():
            response.extensions["sensetime_request_bytes"] = int(length)
        return response
