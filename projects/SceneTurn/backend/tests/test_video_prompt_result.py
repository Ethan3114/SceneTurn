import json

import pytest

from app.services.media_prompt_tasks import freeze_prompt_review, model_input
from app.services.prompts.text import PER_SECOND_VIDEO_VERSION, TIMED_SHOTS_VERSION, VIDEO_PROMPT_VERSION
from app.services.text_generation import parse_text_result
from app.services.text_provider import task_instructions
from app.services.video_prompt_result import VisualVideoPromptResult


def test_frozen_timed_shots_render_continuous_shot_and_preserve_frame_bindings():
    source = {"type": "config", "metadata": {"dramaTask": "clip", "seconds": "4"}}
    options = {"firstFrameNodeId": "start", "lastFrameNodeId": "finish"}
    request = {"task": "video_prompt", "prompt": "抬手后放下。", "sourceNodeId": "v", "outputNodeId": "v", "videoPromptInputs": options}
    composition = {"sourcePrompt": request["prompt"], "inputs": [
        {"nodeId": node_id, "type": "image", "label": node_id, "title": node_id, "storageKey": node_id}
        for node_id in ("start", "finish")]}
    freeze_prompt_review(request, source, composition)
    composition["promptVersion"] = TIMED_SHOTS_VERSION
    assert composition["videoPromptSeconds"] == 4
    paragraph = {"assets": "@图片1作为首帧。@图片2作为尾帧。", "look": "逆光沿手指边缘勾出轮廓。", "shots": [
        {"number": 2, "start": 0, "end": 1.5, "camera": "侧面中近景，固定", "action": "右手从桌沿抬起。"},
        {"number": 2, "start": 1.5, "end": 4, "camera": "保持机位", "action": "手缓缓落回桌面。", "sound": "手指触桌时轻响。"}],
        "sound": "全程无背景音乐。"}
    result, text, error = parse_text_result("video_prompt", request["prompt"], json.dumps(paragraph), composition)
    assert error is None and result == {"text": text}
    assert text == ("【资产锁定】\n@图片1作为首帧。@图片2作为尾帧。\n\n【画面与表演】\n逆光沿手指边缘勾出轮廓。"
                    "\n\n镜头 02｜0–1.5 秒｜侧面中近景，固定\n右手从桌沿抬起。"
                    "\n\n镜头 02｜1.5–4 秒｜保持机位\n手缓缓落回桌面。\n声音｜手指触桌时轻响。\n\n【全片声音】\n全程无背景音乐。")
    for changed, code in [({"assets": "@图片1作为尾帧。@图片2作为首帧。"}, "VIDEO_PROMPT_FRAME_ROLE_CHANGED"),
                          ({"assets": ""}, "TEXT_REFERENCE_CHANGED"), ({"look": "参考@图片3。"}, "TEXT_REFERENCE_CHANGED")]:
        assert parse_text_result("video_prompt", "", json.dumps({**paragraph, **changed}), composition)[2][0] == code
    assert parse_text_result("video_prompt", "", json.dumps(paragraph), {**composition, "videoPromptSeconds": 6})[2][0] == "VIDEO_PROMPT_DURATION_CHANGED"
    assert parse_text_result("video_prompt", "", json.dumps(paragraph), {**composition, "promptVersion": VIDEO_PROMPT_VERSION})[2][0] == "TEXT_RESULT_INVALID"


@pytest.mark.parametrize("changes", [
    {"start": 2}, {"start": 0}, {"end": 1}, {"end": 1.9}, {"end": 3}, {"number": 1}, {"camera": "  "}, {"action": ""},
])
def test_structured_video_requires_an_ordered_camera_and_action_for_each_interval(changes):
    first = {"number": 2, "start": 0, "end": 1, "camera": "固定近景", "action": "她伸出手。"}
    second = {**first, "number": 3, "start": 1, "end": 2, **changes}
    composition = {"promptVersion": VIDEO_PROMPT_VERSION}
    result, text, error = parse_text_result("video_prompt", "", json.dumps({"shots": [first, second]}), composition)
    assert result is text is None and error[0] == "TEXT_RESULT_INVALID"


@pytest.mark.parametrize("seconds", [1, 5, 15, 30])
def test_each_second_is_rendered_once_and_does_not_require_a_cut(seconds):
    clock = {"number": 7, "camera": "固定拍摄表盘特写"}
    shots = [{**clock, "start": start, "end": start + 1, "action": f"秒针走到第 {start + 1} 格。"} for start in range(seconds)]
    shots[0]["action"] = "秒针在 0.5 秒时跳到第一格。"
    raw = json.dumps({"shots": shots})
    composition = {"promptVersion": VIDEO_PROMPT_VERSION, "videoPromptSeconds": seconds}
    result, body, error = parse_text_result("video_prompt", "", raw, composition)
    assert error is None and result == {"text": body}
    assert body.split("\n\n") == [
        f"镜头 07｜{start}–{start + 1} 秒｜{clock['camera']}\n{shot['action']}" for start, shot in enumerate(shots)
    ]
    assert parse_text_result("video_prompt", "", raw, {**composition, "videoPromptSeconds": seconds + 1})[2][0] == "VIDEO_PROMPT_DURATION_CHANGED"


def test_frozen_video_result_versions_and_inline_default_duration():
    source = {"type": "config", "metadata": {"dramaTask": "clip"}}
    request = {"task": "video_prompt", "prompt": "跟拍", "sourceNodeId": "clip", "outputNodeId": "clip"}
    composition = {"sourcePrompt": "跟拍", "prompt": "跟拍", "inputs": []}
    freeze_prompt_review(request, source, composition)
    assert composition["videoPromptSeconds"] == 5
    assert "shots 须有 5 项" in model_input(request, source, composition, 0)
    assert "本段时长为 5 秒，供安排动作密度。" in model_input(request, source, composition, 0, video_version=TIMED_SHOTS_VERSION)
    separate = {"sourcePrompt": "跟拍", "prompt": "跟拍", "inputs": []}
    freeze_prompt_review({**request, "outputNodeId": "text-node"}, source, separate)
    assert "videoPromptSeconds" not in separate
    plain = json.dumps({"text": "固定机位跟拍。"})
    result, body, error = parse_text_result("video_prompt", "", plain, {"promptVersion": "sceneturn-text-2026-12-04-sd25-skin"})
    assert result == {"text": body} and body == "固定机位跟拍。" and error is None
    assert parse_text_result("video_prompt", "", plain, {"promptVersion": VIDEO_PROMPT_VERSION})[2][0] == "TEXT_RESULT_INVALID"


def test_mixed_references_preserve_per_image_observations_and_character_scope():
    references = [
        {"reference": "@视频1", "role": "参考视频", "title": "步速示范"},
        {"reference": "@图片1", "role": "参考图", "title": "图片节点"},
        {"reference": "@图片2", "role": "参考图", "title": "阿禾角色设定"},
        {"reference": "@图片3", "role": "参考图", "title": "合照"},
    ]
    bindings = [
        {"reference": "@视频1", "usage": "采用创作者指定的步速。"},
        {"reference": "@图片1", "visible": "空旷的站台上有一排木椅。", "usage": "站台作为本镜地点。"},
        {"reference": "@图片2", "visible": "同一位戴眼镜的人有肩部特写和三个全身视角。", "usage": "阿禾沿用圆框眼镜和短外套。"},
        {"reference": "@图片3", "visible": "左侧的人提着纸袋，右侧的人拎着雨伞。", "usage": "两人保持左右站位。"},
    ]
    shot = {"number": 1, "start": 0, "end": 1, "camera": "平视中景", "action": "阿禾走向木椅，提纸袋的人侧身让路。"}
    composition = {"promptVersion": VIDEO_PROMPT_VERSION, "videoPromptAssets": references}
    result, body, error = parse_text_result("video_prompt", "", json.dumps({"shots": [shot], "referenceBindings": bindings}), composition)
    assert error is None and result == {"text": body}
    assert body.splitlines()[1:5] == [" ".join(filter(None, (item["reference"], item.get("visible"), item["usage"]))) for item in bindings]
    assert body.endswith(shot["action"])


@pytest.mark.parametrize("mode", ["reference", "frames", "edit", "extend"])
def test_image_guided_modes_use_per_reference_schema_and_grounded_naming_rules(mode):
    instruction = task_instructions("video_prompt", reference_count=3, video_mode=mode)
    assert json.dumps(VisualVideoPromptResult.model_json_schema(), ensure_ascii=False) in instruction
    assert "角色姓名需要能指向这张图中的具体人物" in instruction
    assert "同一个人可以由多张素材分别提供" in instruction
    assert "多个视角" in instruction and "多人合照" in instruction
    assert "左侧戴眼镜的人" in instruction
    assert "草稿中的身份推测不能作为创作者明示的角色绑定" in instruction


@pytest.mark.parametrize(("change", "error_code"), [
    ("missing", "TEXT_REFERENCE_CHANGED"), ("duplicate", "TEXT_REFERENCE_CHANGED"), ("reversed", "TEXT_REFERENCE_CHANGED"),
    ("unbound", "TEXT_REFERENCE_CHANGED"), ("empty", "TEXT_RESULT_INVALID"), ("unseen", "TEXT_RESULT_INVALID"),
    ("videoPixels", "TEXT_RESULT_INVALID"), ("freeform", "TEXT_RESULT_INVALID"),
])
def test_image_guided_rewrite_rejects_unobserved_or_misnumbered_references(change, error_code):
    references = [{"reference": "@视频1", "role": "参考视频"}, {"reference": "@图片1", "role": "参考图"}]
    video = {"reference": "@视频1", "usage": "沿用原片时长。"}
    image = {"reference": "@图片1", "visible": "长椅上放着雨伞。", "usage": "伞柄沿用弯钩形状。"}
    variants = {
        "missing": [video], "duplicate": [video, image, image], "reversed": [image, video],
        "unbound": [video, {**image, "reference": "@图片2"}], "empty": [video, {**image, "visible": ""}],
        "unseen": [video, {**image, "visible": "没有收到参考图内容。"}],
        "videoPixels": [{**video, "visible": "车门关上了。"}, image], "freeform": [video, image],
    }
    shot = {"number": 1, "start": 0, "end": 1, "camera": "固定近景", "action": "雨滴滑下伞柄。"}
    raw = {"shots": [shot], "referenceBindings": variants[change]}
    if change == "freeform":
        raw["assets"] = "@图片1定义本片所有角色。"
    result, body, error = parse_text_result("video_prompt", "", json.dumps(raw), {"promptVersion": VIDEO_PROMPT_VERSION, "videoPromptAssets": references})
    assert result is body is None and error[0] == error_code


def test_visual_frame_bindings_and_older_per_second_result():
    references = [{"reference": "@图片1", "role": "首帧"}, {"reference": "@图片2", "role": "尾帧"}]
    bindings = [{"reference": "@图片1", "visible": "杯口朝上。", "usage": "起始时杯底贴在桌面。"},
                {"reference": "@图片2", "visible": "杯口转向左。", "usage": "结束时杯子横卧。"}]
    shot = {"number": 3, "start": 0, "end": 1, "camera": "固定近景", "action": "杯子向左倾倒。"}
    composition = {"promptVersion": VIDEO_PROMPT_VERSION, "videoPromptAssets": references}
    _, text, error = parse_text_result("video_prompt", "", json.dumps({"referenceBindings": bindings, "shots": [shot]}), composition)
    assert error is None
    assert "@图片1作为首帧。 杯口朝上。" in text and "@图片2作为尾帧。 杯口转向左。" in text
    old = {"assets": "@图片1作为首帧。@图片2作为尾帧。", "shots": [shot]}
    legacy = {**composition, "promptVersion": PER_SECOND_VIDEO_VERSION}
    assert parse_text_result("video_prompt", "", json.dumps(old), legacy)[2] is None
    assert parse_text_result("video_prompt", "", json.dumps(old), composition)[2][0] == "TEXT_RESULT_INVALID"
