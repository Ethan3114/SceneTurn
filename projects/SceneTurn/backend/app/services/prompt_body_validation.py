import re

from app.core.errors import AppError


_MEDIA_TERM = r"(?P<kind>图片|图像|图|视频|音频|images?|videos?|audios?)\s*(?P<number>[0-9]+)"
_EXPLICIT = re.compile(r"[@＠]\s*" + _MEDIA_TERM, re.IGNORECASE)
_MENTION = re.compile(r"(?:[@＠]\s*)?" + _MEDIA_TERM, re.IGNORECASE)
_FRAMES = {"首帧": r"(?:首帧|第一帧|起始帧|first\s+frame|start\s+frame)",
           "尾帧": r"(?:尾帧|末帧|最后一帧|结束帧|last\s+frame|end\s+frame|final\s+frame)"}


def _asset_kind(kind: str) -> str:
    if kind.startswith(("图", "image")):
        return "图片"
    return "视频" if kind.startswith(("视频", "video")) else "音频"


def _asset_tokens(text: str, pattern: re.Pattern) -> set[str]:
    return {f"@{_asset_kind(match['kind'].lower())}{match['number']}" for match in pattern.finditer(text)}


def check_source_references(prompt: str, assets: list[dict]) -> None:
    missing = _asset_tokens(prompt, _EXPLICIT) - {asset["reference"] for asset in assets}
    if missing:
        raise AppError(422, "VIDEO_PROMPT_REFERENCE_UNBOUND",
                       f"提示词中的{'、'.join(sorted(missing))}尚未分配给本镜头。请在视频节点选取对应素材，或移除相应编号后再编写提示词")


def _binds_frame(text: str, reference: str, role: str) -> bool:
    for match in _MENTION.finditer(text):
        if f"@{_asset_kind(match['kind'].lower())}{match['number']}" != reference:
            continue
        phrase = (r"\s*[(（：:]?\s*(?:(?:作为|用作|用为|设为|是|为|控制|定义|提供|指定为|用于|as|is)\s*)?"
                  r"(?:(?:本镜头|视频|本片)的?|the\s+)?(?:固定的?)?")
        if re.match(phrase + _FRAMES[role], text[match.end():], re.IGNORECASE):
            return True
        # 接受“首帧采用图片 1”等把用途写在前面的表达。
        if re.search(_FRAMES[role] + r"\s*(?:采用|使用|是|为|取自|来自|由|[：:]|is|uses?)\s*$", text[:match.start()], re.IGNORECASE):
            return True
    return False


def media_prompt_error(task: str, output: str, source_prompt: str, composition: dict) -> tuple[str, str] | None:
    if task not in {"image_prompt", "video_prompt"}:
        return None
    if "```" in output or "@[node:" in output:
        return "TEXT_PROMPT_BODY_INVALID", "提示词中含有代码围栏或内部节点标识，请修改正文"
    if task != "video_prompt":
        return None
    assets = composition.get("videoPromptAssets", [])
    expected = {asset["reference"] for asset in assets}
    if _asset_tokens(source_prompt, _EXPLICIT) - expected:
        return "VIDEO_PROMPT_REFERENCE_UNBOUND", "原始要求含有未分配的素材编号，请在视频节点选取素材后重新编写提示词"
    if expected != _asset_tokens(output, _MENTION):
        return "TEXT_REFERENCE_CHANGED", "请让视频提示词中的素材编号与本次分配的图片和视频逐项对应"
    for asset in assets:
        role = asset["role"]
        if role not in _FRAMES:
            continue
        opposite = "尾帧" if role == "首帧" else "首帧"
        if not _binds_frame(output, asset["reference"], role) or _binds_frame(output, asset["reference"], opposite):
            return "VIDEO_PROMPT_FRAME_ROLE_CHANGED", "请在提示词中逐张写明画布指定的首帧和尾帧"
    return None
