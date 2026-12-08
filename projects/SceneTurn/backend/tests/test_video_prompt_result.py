import json

import pytest

from app.services.media_prompt_tasks import freeze_prompt_review, model_input
from app.services.prompts.text import TIMED_SHOTS_VERSION, VIDEO_PROMPT_VERSION
from app.services.text_generation import parse_text_result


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
