import base64
import hashlib
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import AppError
from app.services.canvas_video_inputs import requested_media
from app.services.sensetime import MAX_IMAGE_BYTES


def rewrite_image_ids(payload: dict, composition: dict, limit: int) -> list[str]:
    if payload["task"] not in {"video_prompt", "image_prompt"}:
        return []
    images = [item for item in composition["inputs"] if item["type"] == "image"]
    if payload["task"] == "video_prompt":
        by_node = {item["nodeId"]: item for item in images}
        media = requested_media(payload.get("videoPromptInputs") or {})
        bindings = [(by_node[node_id], description) for (kind, node_id), description
                    in zip(media, composition["videoPromptAssets"], strict=True) if kind != "reference_video"]
    else:
        descriptions = [{"reference": item["label"], "title": item["title"]} for item in images]
        composition["imagePromptAssets"] = descriptions
        bindings = zip(images, descriptions, strict=True)

    selected = []
    for item, description in bindings:
        item.pop("url", None)
        identifier = item.get("storageKey") or item.get("assetId")
        if not identifier:
            raise AppError(422, "MATERIAL_REFERENCE_ASSET_INVALID", "请先将参考图片保存到当前项目")
        if identifier not in selected:
            selected.append(identifier)
        description["previewImageNumber"] = selected.index(identifier) + 1
    if len(selected) > limit:
        raise AppError(422, "MATERIAL_REFERENCE_ASSET_LIMIT", f"当前模型单次改写支持最多{limit}张不同的参考图片，已选择{len(selected)}张")
    composition["visionInputVersion"] = 1
    return selected


def preview_url(data: bytes, expected_sha256: str, *, max_side: int = 1600, legacy: bool = False) -> str:
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise AppError(422, "MATERIAL_REFERENCE_IMAGE_TOO_LARGE", "单张参考图片须在32MiB以内")
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise AppError(409, "MATERIAL_REFERENCE_ASSET_CHANGED", "参考图片内容已经变化，请重新选择当前版本")
    try:
        with Image.open(io.BytesIO(data)) as original:
            if legacy:
                picture = ImageOps.exif_transpose(original).convert("RGB")
                picture.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            else:
                original.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                oriented = ImageOps.exif_transpose(original)
                if oriented.has_transparency_data:
                    rgba = oriented.convert("RGBA")
                    picture = Image.new("RGB", rgba.size, "white")
                    picture.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    picture = oriented.convert("RGB")
            encoded = io.BytesIO()
            picture.save(encoded, format="JPEG", quality=88)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise AppError(422, "MATERIAL_REFERENCE_IMAGE_INVALID", "参考图片文件无法完整读取") from error
    # 十张图片经 Base64 编码后合计最多 40 MiB，保留文字请求空间。
    if encoded.tell() > 3 * 1024 * 1024:
        raise AppError(422, "MATERIAL_REFERENCE_PREVIEW_TOO_LARGE", "参考图片预览超出模型请求的大小限制")
    return "data:image/jpeg;base64," + base64.b64encode(encoded.getbuffer()).decode("ascii")


def _preview_labels(composition: dict, count: int) -> list[str]:
    if composition.get("visionInputVersion") != 1:
        return []
    groups = [[] for _ in range(count)]
    descriptions = composition.get("videoPromptAssets", composition.get("imagePromptAssets", []))
    for item in descriptions:
        if item.get("role") == "参考视频":
            continue
        index = item.get("previewImageNumber")
        if type(index) is not int or not 1 <= index <= count:
            raise AppError(409, "TEXT_REFERENCE_MAPPING_INVALID", "所选素材与参考图片编号不一致，请重新改写")
        groups[index - 1].append(item["reference"])
    if not all(groups):
        raise AppError(409, "TEXT_REFERENCE_MAPPING_INVALID", "部分参考图片缺少画布编号，请重新改写")
    return [f"第{index}张实际图片，对应画布引用{'、'.join(group)}。" for index, group in enumerate(groups, 1)]


def vision_messages(messages: list[dict], composition: dict, urls: list[str]) -> list[dict]:
    labels = _preview_labels(composition, len(urls))
    if not urls:
        return messages
    parts = [{"type": "text", "text": messages[-1]["content"]}]
    for index, url in enumerate(urls):
        if labels:
            parts.append({"type": "text", "text": labels[index]})
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return [*messages[:-1], {"role": "user", "content": parts}]


def vision_token_allowance(composition: dict, count: int, *, qwen: bool = False) -> int:
    labels = _preview_labels(composition, count)
    # DeepSeek Flash 每张图片最多计入 1024 tokens。千问沿用原有预留上界。
    return (4096 if qwen else 1024) * count + sum(len(label.encode("utf-8")) + 32 for label in labels)
