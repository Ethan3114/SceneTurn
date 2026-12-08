import json
import re
from pathlib import PurePath

from app.core.errors import AppError
from app.services.canvas_video_inputs import prompt_assets, requested_media
from app.services.generation import COMPOSER_REFERENCE, media_prompt_applied_context
from app.services.prompt_body_validation import check_source_references
from app.services.prompt_review import review_input_digest
from app.services.prompts.text import PER_SECOND_VIDEO_VERSIONS, STRUCTURED_VIDEO_VERSIONS, VIDEO_PROMPT_VERSION


MEDIA_PROMPT_TASKS = {"image_prompt", "video_prompt"}
GENERIC_IMAGE_TITLE = re.compile(r"(?:图片|图|参考图(?:片)?|角色图|角色设定图|道具图|场景图|分镜图|首帧|尾帧)(?:节点|结果)?\s*\d*")


def text_output_node(payload: dict) -> str | None:
    if payload["task"] in MEDIA_PROMPT_TASKS and payload["sourceNodeId"] == payload["outputNodeId"]:
        return None
    return payload["outputNodeId"]


def image_rewrite_metadata(source: dict, composition: dict) -> dict:
    references = list(dict.fromkeys(COMPOSER_REFERENCE.findall(composition["sourcePrompt"])))
    metadata = {"imagePromptAppliedContext": media_prompt_applied_context(composition["inputs"], source.get("metadata", {}))}
    if references:
        metadata["imagePromptReferences"] = references
    return metadata


def composition_options(payload: dict, accepts_images: bool = False) -> dict:
    task = payload["task"]
    if task == "video_prompt":
        options = payload.get("videoPromptInputs", {"videoInputMode": "text"})
        media = tuple(requested_media(options))
        return {"generation_mode": "video", "output_type": "text", "video_media": media,
                "canvas_video_composer": bool(payload.get("sourceNodeId") and text_output_node(payload) is None),
                "ignore_unassigned_media": options.get("videoInputMode") == "text",
                "include_connected_text": bool(options.get("videoInputMode") or media)}
    if task == "image_prompt":
        return {"generation_mode": "image", "output_type": "text"}
    return {"generation_mode": "text", "output_type": "text", "text_image_input": accepts_images or task == "translate"}


def video_prompt_mode(payload: dict) -> str:
    options = payload.get("videoPromptInputs") or {}
    return "frames" if options.get("firstFrameNodeId") else options.get("videoInputMode") or "text"


def freeze_prompt_review(payload: dict, source: dict, composition: dict, *, structured_video: bool = True) -> None:
    metadata = source.get("metadata", {})
    if payload["task"] != "video_prompt" and metadata.get("generationMode") in ("text", "image") and metadata.get("dramaTask"):
        composition["composerTask"] = metadata["dramaTask"]
    if payload["task"] not in MEDIA_PROMPT_TASKS:
        return
    composition["reviewInputDigest"] = review_input_digest(source, composition)
    if payload["task"] == "image_prompt":
        composition["imagePromptKind"] = source.get("metadata", {}).get("dramaTask")
        if payload.get("sourceNodeId") and text_output_node(payload) is None:
            if source["type"] != "config":
                raise AppError(422, "CANVAS_IMAGE_SOURCE_INVALID", "请在图片生成节点内改写提示词")
            composition["inlineImageRewrite"] = image_rewrite_metadata(source, composition)
        return
    if payload.get("sourceNodeId") and text_output_node(payload) is None:
        if source["type"] not in {"config", "video"} or metadata.get("materialVideoInput") or metadata.get("frameSequenceId") or metadata.get("dramaTask") not in {None, "clip"}:
            raise AppError(422, "CANVAS_VIDEO_SOURCE_INVALID", "请在视频生成节点内改写提示词")
        composition["inlineVideoRewrite"] = {"videoPromptAppliedContext": media_prompt_applied_context(composition["inputs"], metadata)}
    assets = prompt_assets(requested_media(payload.get("videoPromptInputs") or {}), composition["inputs"])
    composition["videoPromptAssets"] = assets
    seconds = metadata.get("seconds") or (5 if "inlineVideoRewrite" in composition else None)
    if structured_video and str(seconds).isdigit() and 1 <= int(seconds) <= 45:
        composition["videoPromptSeconds"] = int(seconds)
    check_source_references(payload["prompt"], assets)


def model_input(payload: dict, source: dict, composition: dict, image_count: int, *, apply_current_material_guidance: bool = True, video_version: str = VIDEO_PROMPT_VERSION) -> str:
    if payload["task"] == "translate":
        return payload["prompt"]
    if payload["task"] not in MEDIA_PROMPT_TASKS:
        return composition["prompt"]
    references = composition.get("videoPromptAssets", composition.get("imagePromptAssets"))
    if references is None:
        references = [{"reference": item["label"], "title": item["title"]}
                      for item in composition["inputs"] if item["type"] == "image"]
    labels = {item["nodeId"]: item["label"] for item in composition["inputs"]}

    def reference_label(match):
        node_id = match.group(1)
        if node_id not in labels:
            raise AppError(422, "GENERATION_REFERENCE_MISSING", "提示词提到的节点尚未作为本次素材传入，请核对画布连线与素材用途")
        return f"【{labels[node_id]}】"

    prompt = composition["prompt"]
    raw = payload["prompt"].strip()
    if raw and prompt.startswith(raw):
        prompt = COMPOSER_REFERENCE.sub(reference_label, raw) + prompt[len(raw):]
    instructions = [prompt]
    if payload["task"] == "video_prompt":
        text_sources = [{"label": item["label"], "title": item["title"]}
                        for item in composition["inputs"] if item["type"] == "text"]
        if text_sources:
            instructions.append("下列名称对应已连接的文字节点，可用于区分上游剧本、分镜及静帧制作要求。\n"
                                + json.dumps(text_sources, ensure_ascii=False))
    if references:
        visible_references = references
        if composition.get("visionInputVersion") == 1:
            visible_references = []
            frozen_images = composition.get("imageReferences", [])
            for item in references:
                description = dict(item)
                number = item.get("previewImageNumber")
                if number and number <= len(frozen_images) and GENERIC_IMAGE_TITLE.fullmatch(item["title"].strip()):
                    name = frozen_images[number - 1]["name"]
                    if not GENERIC_IMAGE_TITLE.fullmatch(PurePath(name).stem):
                        description["currentFileName"] = name[:96]
                visible_references.append(description)
        instructions.append("本次按实际投递顺序分配的素材。reference 是成片提示词使用的编号，title 是用户提供的名称。\n"
                            + json.dumps(visible_references, ensure_ascii=False))
    visual_reference = bool(composition.get("visionInputVersion") == 1 and image_count)
    if visual_reference:
        instructions.append("previewImageNumber 指向随本条消息附上的实际图片，紧邻图片的文字标明对应的画布引用。逐张查看可见的人物、服装、场景、道具及空间关系。"
                            "一张图中可能有多个人、同一人物的多视图，或只有环境与道具。只在图像证据与创作资料能够对应时使用角色姓名。"
                            "角色人数、身份和主次均须根据图片内容及用户明示的绑定确定，图片次序只表示引用编号。"
                            "currentFileName 如存在，是当前素材的文件名，仅供辨认，角色身份仍需剧情或用户指令佐证。")
    elif payload["task"] == "video_prompt" and image_count:
        instructions.append("previewImageNumber 指明本次文字模型收到的第几张图片。只读取带这个字段的预览图，按对应的 reference 编号写入成片提示词。")
    instructions.append(f"本次文字模型收到 {image_count} 张可查看的图片，未收到视频和音频文件。"
                        "未提供的画面和声音细节只按用户描述编写。画布标签【文本N】指向创作资料，请把其中相关内容写进正文。")
    if payload["task"] == "image_prompt":
        if references and image_count == 0:
            instructions.append("这些参考图将提供给出图模型。本次写作可用的是参考图编号、名称和已提供的文字要求。"
                                "提示词中未获文字证实的外观直接写为沿用对应参考图，用户明示的变化逐项写入。")
        metadata = source.get("metadata", {})
        width, height = metadata.get("imageWidth"), metadata.get("imageHeight")
        if type(width) is int and type(height) is int and min(width, height) > 0:
            instructions.append(f"画布已确定本次出图尺寸为 {width}×{height} 像素（宽×高），输出规格使用这个确切尺寸。")
        if apply_current_material_guidance and image_count == 0 and metadata.get("dramaTask") == "characterImage":
            instructions.append("本次肤色以文字为依据：已明确指定的颜色保留在对应部位，未给出肤色时只写可见的皮肤表面、纹理与反光。")
    if payload["task"] == "video_prompt":
        structured_video = video_version in STRUCTURED_VIDEO_VERSIONS
        duration = source.get("metadata", {}).get("seconds")
        if structured_video:
            duration = composition.get("videoPromptSeconds", duration)
        if str(duration).isdigit() and 1 <= int(duration) <= (45 if "videoPromptSeconds" in composition else 30):
            if video_version in PER_SECOND_VIDEO_VERSIONS:
                instructions.append(f"当前画布中本段时长为 {duration} 秒。shots 须有 {duration} 项，每项只覆盖一秒，最后一项为 {int(duration)-1}–{duration} 秒。")
            else:
                instructions.append(f"当前画布中本段时长为 {duration} 秒，供安排动作密度。")
        if apply_current_material_guidance:
            bindings = [f"{item['reference']}作为{item['role']}。" for item in references if item.get("role") in {"首帧", "尾帧"}]
            if bindings:
                if visual_reference and video_version == VIDEO_PROMPT_VERSION:
                    binding_instruction = "在 referenceBindings 中对应素材项的 usage 写明以下画布指定用途。\n"
                else:
                    binding_instruction = ("在 assets 字段逐项保留下列绑定句：\n" if structured_video else
                                           "成片正文以画布已确定的素材用途开头，完整保留下列绑定句：\n")
                instructions.append(binding_instruction + "".join(bindings))
            instructions.append("从本镜原文与已连接资料中确定实际出场的人物、道具、地点和动作，依照本镜的起点和结束状态写完整正文。"
                                "交稿时逐句核对物件和剧情的来源，示例只供参考描述方法。")
    return "\n\n".join(instructions)


