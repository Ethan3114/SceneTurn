import base64
import io
import json
from contextlib import closing

import pytest
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.text_generations import TextCreate
from app.core.config import Settings, sqlite_database_path
from app.core.errors import AppError
from app.models import Project
from app.services.cloudbase_text import _compose
from app.services.generation import _canvas_composition_snapshot, media_prompt_applied_context
from app.services.media_prompt_tasks import composition_options, freeze_prompt_review, model_input
from app.services.material_references import validate_reference_assets
from app.services.prompts.realistic_skin import skin_reference
from app.services.prompts.text import VIDEO_PROMPT_VERSION, text_prompt_version
from app.services.prompt_body_validation import check_source_references, media_prompt_error
from app.services.prompt_review import review_input_digest
from app.services.text_generation import _format_result, _text_image_messages, text_instruction
from app.services.text_vision import rewrite_image_ids, vision_token_allowance
from app.services.text_provider import task_instructions
from conftest import PRODUCT_ROOT
from test_api import create_project, registered_client
from test_generation_canvas import connection, node


def test_inline_image_rewrite_freezes_reference_order_without_a_text_output():
    prompt = "以 @[node:character] 为主角，在 @[node:beach] 的海边行走。"
    source = node("frame", "config", "分镜图", generationMode="image", dramaTask="shotImage", composerTask="shotImage", composerContent=prompt)
    canvas = {"nodes": [source, node("beach", "image", "海岸", storageKey="shore"), node("character", "image", "人物", storageKey="actor")],
              "connections": [connection("beach", "frame"), connection("character", "frame")]}
    context = {"canvas": canvas, "videoResources": {}, "historicalSources": {}}
    request = {"task": "image_prompt", "sourceNodeId": "frame", "outputNodeId": "frame", "prompt": prompt}
    _, _, composition = _compose(context, request, requested_task="image_prompt")
    freeze_prompt_review(request, source, composition)
    assert "outputNodeId" not in composition
    assert [item["storageKey"] for item in composition["inputs"]] == ["actor", "shore"]
    assert composition["inlineImageRewrite"] == {"imagePromptReferences": ["character", "beach"],
                                                "imagePromptAppliedContext": {"texts": {}, "filmGuidance": {}}}
    assert composition["imagePromptKind"] == "shotImage"


@pytest.mark.parametrize("kind", ["config", "video"])
def test_inline_video_rewrite_resolves_mentions_and_preserves_connected_text_once(kind):
    prompt = "根据@[node:script]跟拍人物。"
    source = node("clip", kind, "站台", generationMode="video", dramaTask="clip", composerContent=prompt,
                  filmGuidance={"lens": "35mm"})
    script = node("script", "text", "人物动作", content="两人走向站台。")
    canvas = {"nodes": [source, script], "connections": [connection("script", "clip")]}
    context = {"canvas": canvas, "videoResources": {}, "historicalSources": {}}
    request = {"task": "video_prompt", "sourceNodeId": "clip", "outputNodeId": "clip", "prompt": prompt,
               "videoPromptInputs": {"videoInputMode": "text"}}
    _, _, composition = _compose(context, request, requested_task="video_prompt")
    freeze_prompt_review(request, source, composition)
    assert "outputNodeId" not in composition and "@[node:" not in composition["prompt"]
    assert composition["prompt"].count("两人走向站台。") == 1
    source["metadata"].update(**composition["inlineVideoRewrite"], composerContent="35mm 跟拍两人走向站台。")
    current = source["metadata"]["composerContent"]

    def compose():
        return _canvas_composition_snapshot(canvas, "clip", current, None, ready_videos={}, historical_sources={},
            include_connected_text=True, ignore_unassigned_media=True, canvas_video_composer=True)[2]

    assert compose()["prompt"] == current
    script["metadata"]["content"] = "两人回头。"
    assert compose()["prompt"] == current + "\n\n【文本1】\n两人回头。"


@pytest.mark.parametrize("kind,marker,script_rows", [
    ("characterImage", {}, []), ("shotImage", {"plotSpawnOf": "scene"}, []),
    ("shotImage", {}, [{"imageConfigId": "frame"}]), ("shotImage", {"composerTask": "shotImage"}, []),
])
def test_image_rewrite_uses_existing_specialized_or_selected_task(kind, marker, script_rows):
    prompt = "沿用角色外形。"
    source = node("frame", "config", "素材", generationMode="image", dramaTask=kind, composerContent=prompt, **marker)
    context = {"canvas": {"nodes": [source, node("script", "text", "剧本", scriptRows=script_rows)], "connections": []},
               "videoResources": {}, "historicalSources": {}}
    request = {"task": "image_prompt", "sourceNodeId": "frame", "outputNodeId": "frame", "prompt": prompt}
    source, _, composition = _compose(context, request, requested_task=request["task"])
    freeze_prompt_review(request, source, composition)
    assert composition["composerTask"] == kind
    assert composition["imagePromptKind"] == kind
    assert ("[toonflow/workflow]" in text_instruction(request["task"], source, prompt)) == (kind == "characterImage")


def test_writing_task_keeps_its_saved_purpose_when_frozen_as_text():
    source = node("notes", "text", "工作笔记", generationMode="text", dramaTask="writing", composerTask="writing", composerContent="组织这份笔记。")
    context = {"canvas": {"nodes": [source, node("result", "text", "结果")], "connections": [connection("notes", "result")]},
               "videoResources": {}, "historicalSources": {}}
    request = {"task": "text", "sourceNodeId": "notes", "outputNodeId": "result", "prompt": "组织这份笔记。"}
    source, _, composition = _compose(context, request, requested_task=request["task"])
    freeze_prompt_review(request, source, composition)
    assert composition["composerTask"] == "writing"
    assert "根据用户指令和参考素材完成写作" in text_instruction(request["task"], source)


def test_adopted_image_prompt_keeps_explicit_reference_order_and_complete_body():
    original = "按@[node:b]、@[node:a]和@[node:t]拍摄。"
    source = node("still", "config", "分镜图", generationMode="image", composerContent=original, filmGuidance={"lens": "35mm"})
    data = {"nodes": [source, node("draft", "text", "改写稿"), node("result", "image", "结果"),
        node("a", "image", "场地", storageKey="beach"), node("b", "image", "人物", storageKey="actor"),
        node("other", "image", "其他参考", storageKey="unused"), node("t", "text", "动作", content="面向海面")],
        "connections": [connection(key, "still") for key in ("a", "other", "b", "t")]}

    def compose(output, output_type):
        return _canvas_composition_snapshot(data, "still", source["metadata"]["composerContent"], output,
            ready_videos={}, historical_sources={}, generation_mode="image", output_type=output_type)[2]

    draft = compose("draft", "text")
    text = "人物面向海面，35mm 平视取景。"
    source["metadata"].update(composerContent=text, imagePromptReferences=["b", "a", "t"],
        imagePromptAppliedContext=media_prompt_applied_context(draft["inputs"], source["metadata"]))
    for output, kind in (("draft", "text"), ("result", "image")):
        composition = compose(output, kind)
        assert composition["prompt"] == text
        assert [item["nodeId"] for item in composition["inputs"]] == ["b", "a", "t"]
    source["metadata"]["composerContent"] = "修改光线。"
    edited = compose("result", "image")
    assert [item["nodeId"] for item in edited["inputs"]] == ["b", "a", "t"]
    assert edited["prompt"] == "修改光线。"
    data["nodes"][-1]["metadata"]["content"] = "改为坐姿"
    source["metadata"]["filmGuidance"]["camera"] = "平移"
    assert compose("result", "image")["prompt"] == "修改光线。\n\n【文本1】\n改为坐姿\n\n相机：平移"
    source["metadata"]["composerContent"] = "只采用@[node:other]。"
    assert [item["nodeId"] for item in compose("result", "image")["inputs"]] == ["other"]
    source["metadata"]["composerContent"] = text
    data["connections"] = [edge for edge in data["connections"] if edge["fromNodeId"] != "b"]
    with pytest.raises(AppError) as error:
        compose("result", "image")
    assert error.value.code == "GENERATION_REFERENCE_MISSING"
    source["metadata"]["imagePromptReferences"] = []
    assert compose("result", "image")["inputs"] == []


def test_adopted_image_group_uses_current_children_and_keeps_their_asset_bindings():
    source = node("still", "config", "分镜图", generationMode="image", composerContent="人物沿岸行走", imagePromptReferences=["cast"])
    data = {"nodes": [source, node("result", "image", "结果"), node("cast", "group", "人物参考"),
        node("a", "image", "角色原图", groupId="cast", storageKey="portrait", content="/api/v1/assets/portrait/content"),
        node("b", "text", "角色说明", groupId="cast", content="身穿白衬衫"),
        node("unused", "image", "其他项目图", storageKey="other")],
        "connections": [connection("unused", "still"), connection("cast", "still")]}
    _, _, result = _canvas_composition_snapshot(data, "still", "人物沿岸行走", "result",
        ready_videos={}, historical_sources={}, generation_mode="image", output_type="image")
    assert [item["nodeId"] for item in result["inputs"]] == ["a", "b"]
    assert result["inputs"][0]["storageKey"] == "portrait" and result["inputs"][0]["url"] == "/api/v1/assets/portrait/content"
    source["metadata"]["imagePromptAppliedContext"] = media_prompt_applied_context(result["inputs"], source["metadata"])
    data["nodes"][3]["metadata"]["content"] = "/api/v1/assets/portrait/content?version=2"
    _, _, updated = _canvas_composition_snapshot(data, "still", "人物沿岸行走", "result",
        ready_videos={}, historical_sources={}, generation_mode="image", output_type="image")
    assert updated["prompt"] == "人物沿岸行走"
    assert updated["inputs"][0]["url"].endswith("?version=2")


def test_video_draft_uses_the_same_order_and_inputs_as_the_quote():
    prompt = "让 @[node:referenceB] 中的主人公复原木匣，动作参考 @[node:move]。"
    source = node("clip", "config", "修复木匣", generationMode="video", composerContent=prompt)
    media = {"videoInputMode": "reference", "referenceImageNodeIds": ["referenceB", "referenceA"], "referenceVideoNodeId": "move"}
    payload = {"task": "video_prompt", "prompt": prompt, "videoPromptInputs": media}
    data = {"nodes": [source, node("referenceA", "image", "木匣外形", storageKey="asset-a"),
        node("referenceB", "image", "修复师", storageKey="asset-b"), node("move", "video", "修复动作", storageKey="asset-c"),
        node("script", "text", "本镜剧本", content="取下搭扣，再扶正盒盖。"), node("draft", "text", "视频提示词"), node("video", "video", "成片")],
        "connections": [connection(identifier, "clip") for identifier in ("script", "referenceA", "referenceB", "move")]}
    options = composition_options(payload)
    _, _, draft = _canvas_composition_snapshot(data, "clip", prompt, "draft", ready_videos={}, historical_sources={}, **options)
    _, _, quote = _canvas_composition_snapshot(data, "clip", prompt, "video", ready_videos={}, historical_sources={},
                                               **{**options, "output_type": "video"})
    freeze_prompt_review(payload, source, draft)
    assert draft["reviewInputDigest"] == review_input_digest(source, quote)
    assert draft["prompt"] == quote["prompt"] and "取下搭扣" in draft["prompt"]
    assert [(r["reference"], r["title"]) for r in draft["videoPromptAssets"]] == [
        ("@视频1", "修复动作"), ("@图片1", "修复师"), ("@图片2", "木匣外形")]
    instructions = model_input(payload, source, draft, 0)
    assert "@图片2" in instructions and "asset-a" not in instructions and "node:referenceB" not in instructions
    assert '"label": "文本1", "title": "本镜剧本"' in instructions
    assert "0 张可查看的图片" in instructions


def test_draft_rejects_unconnected_video_before_submitting_text():
    payload = {"task": "video_prompt", "videoPromptInputs": {"videoInputMode": "edit", "referenceVideoNodeId": "source"}}
    with pytest.raises(AppError, match="已连接"):
        freeze_prompt_review(payload, {}, {"sourcePrompt": "修改袖口", "inputs": []})


def test_image_draft_passes_the_selected_canvas_dimensions_to_the_text_model():
    prompt = "生成一张横幅海岸环境照片。"
    payload = {"task": "image_prompt", "prompt": prompt}
    source = node("still", "config", "环境图", generationMode="image", composerContent=prompt, imageWidth=2048, imageHeight=1152)
    data = {"nodes": [source, node("draft", "text", "图片提示词")], "connections": [connection("still", "draft")]}
    _, _, draft = _canvas_composition_snapshot(data, "still", prompt, "draft", ready_videos={}, historical_sources={},
                                               **composition_options(payload))
    assert "2048×1152 像素（宽×高）" in model_input(payload, source, draft, 0)
    del source["metadata"]["imageHeight"]
    assert "像素（宽×高）" not in model_input(payload, source, draft, 0)
    data["nodes"].append(node("actor", "image", "角色原图", storageKey="role-asset"))
    data["connections"].append(connection("actor", "still"))
    _, _, with_image = _canvas_composition_snapshot(data, "still", prompt, "draft", ready_videos={}, historical_sources={},
                                                    **composition_options(payload))
    assert "未获文字证实的外观" in model_input(payload, source, with_image, 0)
    assert "未获文字证实的外观" not in model_input(payload, source, with_image, 1)


@pytest.mark.parametrize("task,kind,visible_images,expected", [
    ("image_prompt", "characterImage", 0, True), ("image_prompt", "characterImage", 1, False),
    ("image_prompt", "sceneImage", 0, False), ("image_prompt", "shotImage", 0, False),
    ("image_prompt", "propImage", 0, False), ("character", "characterImage", 0, False),
    ("video_prompt", "characterImage", 0, False),
])
def test_skin_colour_reminder_only_applies_to_a_character_image_without_visible_references(task, kind, visible_images, expected):
    prompt = "采用用户提供的设定。"
    payload = {"task": task, "prompt": prompt}
    source = node("source", "config", "人物设定", dramaTask=kind)
    inputs = [{"nodeId": "optional-picture", "label": "图片1", "title": "已连接的图片", "type": "image"}]
    composition = {"inputs": inputs, "prompt": prompt}
    assert ("本次肤色以文字为依据" in model_input(payload, source, composition, visible_images)) == expected


def test_reference_and_frame_validation():
    assets = {"videoPromptAssets": [{"reference": "@图片1", "role": "首帧"}, {"reference": "@图片2", "role": "尾帧"}]}
    text = "@图片1作为首帧。手臂将信封向前送出。@图片2作为尾帧。"
    assert media_prompt_error("video_prompt", text, "", assets) is None
    assert media_prompt_error("video_prompt", text.replace("作为首帧。", "参考外形。"), "", assets)[0] == "VIDEO_PROMPT_FRAME_ROLE_CHANGED"
    assert media_prompt_error("video_prompt", text + "@音频1提供配乐。", "", assets)[0] == "TEXT_REFERENCE_CHANGED"
    assert media_prompt_error("video_prompt", text.replace("@图片2", "@图片3"), "", assets)[0] == "TEXT_REFERENCE_CHANGED"
    assert media_prompt_error("video_prompt", "首帧采用图片 1。@Image 2 as the last frame.", "", assets) is None
    assert media_prompt_error("video_prompt", "@视频 4规定运动轨迹。", "采用@视频 4的运动轨迹", {})[0] == "VIDEO_PROMPT_REFERENCE_UNBOUND"
    with pytest.raises(AppError, match="尚未分配"):
        check_source_references("按照@图 3和@视频1提供的演示运动。", assets["videoPromptAssets"])
    assert media_prompt_error("image_prompt", "@[node:referenceA]", "", {})[0] == "TEXT_PROMPT_BODY_INVALID"
    assert _format_result("video_prompt", {"text": text}) == text


@pytest.mark.parametrize("with_end", [False, True])
def test_video_user_message_contains_only_the_selected_frame_bindings(with_end):
    prompt = "窗前的人抬起下巴望向屋外，随后停在窗边。"
    source = node("clip", "config", "窗前", generationMode="video", composerContent=prompt)
    options = {"firstFrameNodeId": "begin"}
    frames = [node("begin", "image", "窗前起点", storageKey="begin-image")]
    if with_end:
        options["lastFrameNodeId"] = "end"
        frames.append(node("end", "image", "窗前落点", storageKey="end-image"))
    payload = {"task": "video_prompt", "prompt": prompt, "videoPromptInputs": options}
    data = {"nodes": [source, *frames, node("draft", "text", "提示词")],
            "connections": [connection(frame["id"], "clip") for frame in frames] + [connection("clip", "draft")]}
    _, _, draft = _canvas_composition_snapshot(data, "clip", prompt, "draft", ready_videos={}, historical_sources={},
                                               **composition_options(payload))
    freeze_prompt_review(payload, source, draft)
    message = model_input(payload, source, draft, 0)
    assert prompt in message and message.count("@图片1作为首帧。") == 1
    assert ("@图片2作为尾帧。" in message) == with_end
    assert ("尾帧" in message) == with_end
    assert "从本镜原文与已连接资料中确定实际出场的人物、道具、地点和动作" in message


@pytest.mark.parametrize("task", ["video_prompt", "image_prompt"])
def test_model_receives_selected_project_images_in_canvas_reference_order(live_service, sample_input_media, task):
    client, _ = registered_client(live_service)
    paths = [sample_input_media["image"][0], PRODUCT_ROOT / "frontend/public/sceneturn/icon.png"]
    with closing(client):
        project_id = create_project(client)["project"]["id"]
        assets = []
        for path in paths:
            response = client.post(f"/projects/{project_id}/assets", files={"file": (path.name, path.read_bytes(), "image/png")})
            response.raise_for_status()
            assets.append(response.json()["asset"]["id"])
    payload = {"task": task, "prompt": "先展示纹样，再依次展示配色。", "videoPromptInputs": {
        "videoInputMode": "reference", "referenceImageNodeIds": ["b", "a", "c"]}}
    composition = {"sourcePrompt": payload["prompt"], "prompt": payload["prompt"], "inputs": [
        {"nodeId": node_id, "storageKey": asset_id, "type": "image", "label": f"参考图{index}", "title": "图片节点" if index == 1 else "分镜图结果"}
        for index, (node_id, asset_id) in enumerate(zip("abc", [assets[0], assets[1], assets[0]]), 1)]}
    freeze_prompt_review(payload, {}, composition)
    with pytest.raises(AppError, match="最多1张"):
        rewrite_image_ids(payload, composition, 1)
    selected = rewrite_image_ids(payload, composition, 10)
    order = [1, 0] if task == "video_prompt" else [0, 1]
    assert selected == [assets[index] for index in order]
    descriptions = composition["videoPromptAssets" if task == "video_prompt" else "imagePromptAssets"]
    assert [item["previewImageNumber"] for item in descriptions] == ([1, 2, 2] if task == "video_prompt" else [1, 2, 1])
    settings = Settings(data_dir=live_service.data_dir)
    engine = create_engine("sqlite:///" + str(sqlite_database_path(live_service.data_dir)))
    with Session(engine) as session:
        project = session.get(Project, project_id)
        composition["imageReferences"] = validate_reference_assets(session, project, selected, settings, limit=10)
        composition["messages"] = [{"role": "user", "content": model_input(payload, {}, composition, len(selected))}]
        outgoing = _text_image_messages(session, project, composition, settings, qwen=False)
    engine.dispose()
    assert "data:image" not in json.dumps(composition)
    parts = outgoing[-1]["content"]
    assert all(f'"currentFileName": "{path.name}"' in parts[0]["text"] for path in paths)
    assert [part["type"] for part in parts] == ["text", "text", "image_url", "text", "image_url"]
    for number, original_index in enumerate(order, 1):
        label = parts[number * 2 - 1]["text"]
        for item in descriptions:
            assert (item["reference"] in label) == (item["previewImageNumber"] == number)
        data = base64.b64decode(parts[number * 2]["image_url"]["url"].removeprefix("data:image/jpeg;base64,"), validate=True)
        with Image.open(io.BytesIO(data)) as attached, Image.open(paths[original_index]) as original:
            assert attached.format == "JPEG" and attached.size == original.size
            displayed = Image.new("RGBA", original.size, "white")
            displayed.alpha_composite(original.convert("RGBA"))
            assert attached.resize((1, 1)).getpixel((0, 0)) == pytest.approx(displayed.convert("RGB").resize((1, 1)).getpixel((0, 0)), abs=2)
    assert vision_token_allowance(composition, len(selected)) >= 2048 + sum(len(parts[index]["text"].encode()) for index in (1, 3))


def test_deepseek_delivers_ten_selected_images_and_rejects_changed_or_foreign_assets(live_service):
    client, _ = registered_client(live_service)
    with closing(client):
        project_id = create_project(client)["project"]["id"]
        other_id = create_project(client)["project"]["id"]
        images = []
        for index in range(10):
            path = PRODUCT_ROOT / f"frontend/public/sceneturn/canvas/guidance/color-{index}.webp"
            response = client.post(f"/projects/{project_id}/assets", files={"file": (path.name, path.read_bytes(), "image/webp")})
            response.raise_for_status()
            images.append({"nodeId": str(index), "type": "image", "storageKey": response.json()["asset"]["id"],
                           "title": f"色彩样片{index}", "label": f"图{index + 1}"})
    payload = {"task": "video_prompt", "prompt": "沿用这些素材中的颜色。", "videoPromptInputs": {
        "videoInputMode": "reference", "referenceImageNodeIds": [item["nodeId"] for item in reversed(images)]}}
    composition = {"sourcePrompt": payload["prompt"], "prompt": payload["prompt"], "inputs": images}
    freeze_prompt_review(payload, {}, composition)
    selected = rewrite_image_ids(payload, composition, 10)
    assert selected == [item["storageKey"] for item in reversed(images)]
    settings = Settings(data_dir=live_service.data_dir)
    engine = create_engine("sqlite:///" + str(sqlite_database_path(live_service.data_dir)))
    with Session(engine) as session:
        project = session.get(Project, project_id)
        composition["imageReferences"] = validate_reference_assets(session, project, selected, settings, limit=10)
        composition["messages"] = [{"role": "user", "content": model_input(payload, {}, composition, len(selected))}]
        parts = _text_image_messages(session, project, composition, settings, qwen=False)[-1]["content"]
        assert [part["type"] for part in parts[1:]] == ["text", "image_url"] * 10
        assert [part["text"] for part in parts[1::2]] == [f"第{index}张实际图片，对应画布引用@图片{index}。" for index in range(1, 11)]
        with pytest.raises(AppError, match="不属于当前用户与项目"):
            _text_image_messages(session, session.get(Project, other_id), composition, settings, qwen=False)
        composition["imageReferences"][0]["sha256"] = composition["imageReferences"][1]["sha256"]
        with pytest.raises(AppError, match="内容已经变化"):
            _text_image_messages(session, project, composition, settings, qwen=False)
    engine.dispose()


@pytest.mark.parametrize("mode,rule", [("text", "滴答"), ("frames", "作为尾帧"), ("reference", "格线"), ("edit", "遮挡"), ("extend", "往后延长")])
def test_selected_mode_receives_its_own_directing_example(mode, rule):
    instructions = text_instruction("video_prompt", {}, video_mode=mode)
    assert text_prompt_version("video_prompt", {}) == VIDEO_PROMPT_VERSION
    assert instructions.count(skin_reference("video")) == 1
    assert instructions.index(skin_reference("video")) < instructions.index("name: sd25-pe")
    assert skin_reference("character") not in instructions
    assert "sd25-pe" in instructions and rule in instructions
    assert ("只让靠窗椅背" in instructions) == (mode == "edit")
    assert "只用于制作那张静帧" in instructions and "都延续到剪切点" in instructions


def test_only_video_task_accepts_media_roles():
    with pytest.raises(ValidationError):
        TextCreate.model_validate({"sceneId": "s", "sourceNodeId": "i", "outputNodeId": "o", "prompt": "修复", "task": "text",
                                   "operationId": "op", "expectedRevision": 1, "videoPromptInputs": {"videoInputMode": "edit"}})


@pytest.mark.parametrize("mode", ["text", "frames", "reference", "edit", "extend"])
def test_example_comparison_changes_only_the_selected_example(mode):
    from app.services.prompts.sd25_pe import EXAMPLE_END, EXAMPLE_START, _DIRECTORY

    production = task_instructions("video_prompt", video_mode=mode)
    comparison = task_instructions("video_prompt", video_mode=mode, include_video_examples=False)
    example = (_DIRECTORY / "references" / "examples" / f"{mode}.md").read_text(encoding="utf-8")
    assert production.count(example) == 1
    assert production.replace("\n" + "\n".join((EXAMPLE_START, example, EXAMPLE_END)), "") == comparison
    with pytest.raises(ValidationError):
        TextCreate.model_validate({"sceneId": "s", "sourceNodeId": "i", "outputNodeId": "o", "prompt": "修复",
            "task": "video_prompt", "operationId": "op", "expectedRevision": 1, "includeVideoExamples": False})
