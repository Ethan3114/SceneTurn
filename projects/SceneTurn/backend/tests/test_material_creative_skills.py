import json

import pytest

from app.services.agent import _json_messages, _native_messages
from app.services.agent_provider import MATERIAL_JSON_AGENT_PROTOCOL, MATERIAL_NATIVE_AGENT_PROTOCOL
from app.services.prompts.creative_skills import SKILL_RULES, creative_skill_prompt
from app.services.prompts.realistic_skin import skin_reference
from app.services.prompts.text import CHARACTER_SHEET_PROMPT_VERSION, PROMPT_VERSION, text_prompt_version
from app.services.text_generation import text_instruction
from test_material_reference_assets import reference_image, reference_workspace


def skill_names(prompt):
    return {name for name in SKILL_RULES if f"[{name}]" in prompt}


@pytest.mark.parametrize(("task", "instruction", "expected"), [
    ("text", "写一场重逢", {"short-drama-write"}),
    ("text", "把原著改编成分集大纲，再写第一场", {"short-drama-novel-analyze", "novel-outline", "short-drama-write"}),
    ("text", "根据原著写六集大纲", {"short-drama-novel-analyze", "novel-outline"}),
    ("summary", "归纳本集剧情", {"short-drama-novel-analyze"}),
    ("propImage", "怀表打开后的独立道具图", {"short-drama-assets", "novel-art", "short-drama-image-prompts"}),
    ("shotImage", "拍摄两个人交换怀表的一瞬间", {"short-drama-storyboard", "scenario-storyboards", "short-drama-image-prompts"}),
    ("translate", "翻译场景大纲", set()),
    ("video_prompt", "使用两张角色参考图", set()),
])
def test_canvas_task_dispatches_only_its_own_creative_rules(task, instruction, expected):
    assert skill_names(creative_skill_prompt(task, instruction, reference_count=1)) == expected


@pytest.mark.parametrize("protocol", [MATERIAL_NATIVE_AGENT_PROTOCOL, MATERIAL_JSON_AGENT_PROTOCOL])
def test_material_scene_production_and_verification_receive_different_rules(reference_workspace, protocol):
    session, _, _, _, add_image, create_run = reference_workspace
    images = [add_image("庭院参考一.png"), add_image("庭院参考二.png")]
    run, step, _ = create_run("scene_designer", selected=images)
    run.limits_json = {**run.limits_json, "providerProtocol": protocol}
    session.commit()
    if protocol == MATERIAL_JSON_AGENT_PROTOCOL:
        messages = _json_messages(run, step, step.role, {}, [], [], scene_artifact_only=True)
    else:
        messages = _native_messages(run, step, step.role, {}, [], [])
    assert skill_names(messages[0]["content"]) == {
        "short-drama-assets", "novel-art", "avd/scene", "scenario-multi-reference", "short-drama-image-prompts",
    }
    frozen = json.loads(messages[1]["content"])["materialConversation"]["referenceAssets"]
    assert [item["assetId"] for item in frozen] == [image.id for image in images]
    run.plan_json = [{**run.plan_json[0], "kind": "verify"}]
    builder = _json_messages if protocol == MATERIAL_JSON_AGENT_PROTOCOL else _native_messages
    assert not skill_names(builder(run, step, step.role, {}, [], [])[0]["content"])


def test_character_reference_uses_one_common_original_and_only_applies_to_character_design():
    prompt = creative_skill_prompt("characterImage", reference_count=1)
    assert skill_names(prompt) == {"short-drama-assets", "novel-characters", "character-refs", "toonflow/workflow", "realistic-skin", "short-drama-image-prompts"}
    assert "共同依据" in prompt
    assert "发型和服饰沿用参考图1" in prompt
    assert "发型和服饰沿用参考图1" not in creative_skill_prompt("characterImage", reference_count=0)
    assert "[character-refs]" not in creative_skill_prompt("sceneImage", reference_count=2)


def test_text_service_uses_saved_image_node_kind_and_reference_count():
    source = {"type": "config", "metadata": {"generationMode": "image", "dramaTask": "characterImage"}}
    prompt = text_instruction("image_prompt", source, "制作正面定妆照", 2)
    assert skill_names(prompt) == {
        "short-drama-assets", "novel-characters", "character-refs", "toonflow/workflow", "realistic-skin", "scenario-multi-reference", "short-drama-image-prompts",
    }
    assert "JSON Schema" in prompt
    generic = {"type": "text", "metadata": {"generationMode": "text"}}
    assert not skill_names(text_instruction("text", generic, "整理一段工作笔记", 0))
    script = {"type": "text", "metadata": {"generationMode": "text", "dramaTask": "text", "composerTask": "text"}}
    assert skill_names(text_instruction("text", script, "写一场对白", 0)) == {"short-drama-write"}
    assert not skill_names(text_instruction("translate", script, "写一场对白", 0))
    for kind in ("config", "text"):
        writing = {"type": kind, "metadata": {"generationMode": "text", "dramaTask": "writing", "composerTask": "writing"}}
        assert text_instruction("text", writing, "整理工作笔记") == text_instruction("text", generic, "整理工作笔记")


@pytest.mark.parametrize("task,kind", [("character", "character"), ("image_prompt", "characterImage")])
def test_character_canvas_receives_layout_skin_and_explicit_framing_rules(task, kind):
    source = {"type": "config", "metadata": {"dramaTask": kind}}
    prompt = text_instruction(task, source, "为当前角色制作一张定妆图", 1)
    assert text_prompt_version(task, source) == CHARACTER_SHEET_PROMPT_VERSION
    assert prompt.count(skin_reference("character")) == 1
    assert skin_reference("video") not in prompt
    for feature in ("一张指输出文件数", "头肩特写", "严格90°侧面", "三个等高全身像", "颈肩或前臂", "饱和度", "冷暖", "环境反光"):
        assert feature in prompt
    assert "用户明确指定单视图" in prompt and "具体动作、局部特写或其他版式时，照其要求构图" in prompt
    without_reference = text_instruction(task, source, "设计一个新角色", 0)
    assert "原名和创作者明示的当前年龄放在【主体设定】开头" in without_reference
    assert "年龄未说明时省略" in without_reference
    assert "缺少参考和明确设定时保留肤色待定" in without_reference
    assert "不从眼色、发色或身份推断" in without_reference


@pytest.mark.parametrize("kind", ["shotImage", "propImage", "sceneImage", None])
def test_other_image_nodes_keep_their_camera_and_lighting_contract(kind):
    source = {"type": "config", "metadata": {"dramaTask": kind}}
    prompt = text_instruction("image_prompt", source, "人物抬起手", 2)
    assert text_prompt_version("image_prompt", source) == PROMPT_VERSION
    assert "[toonflow/workflow]" not in prompt
    assert "颈肩或前臂" not in prompt
    assert "[realistic-skin]" not in prompt


@pytest.mark.parametrize("protocol", [MATERIAL_NATIVE_AGENT_PROTOCOL, MATERIAL_JSON_AGENT_PROTOCOL])
def test_material_character_receives_the_same_sheet_and_actual_selected_reference(reference_workspace, protocol):
    session, _, _, _, add_image, create_run = reference_workspace
    asset = add_image("定妆参考.png")
    run, step, _ = create_run("character_designer", selected=[asset])
    run.limits_json = {**run.limits_json, "providerProtocol": protocol}
    run.goal = "一张单视图，只画右侧肩部的纹身特写"
    session.commit()
    if protocol == MATERIAL_JSON_AGENT_PROTOCOL:
        messages = _json_messages(run, step, step.role, {}, [], [], material_artifact_only=True)
    else:
        messages = _native_messages(run, step, step.role, {}, [], [])
    canvas = text_instruction("image_prompt", {"type": "config", "metadata": {"dramaTask": "characterImage"}})
    rule = "[toonflow/workflow] " + SKILL_RULES["toonflow/workflow"]
    assert rule in canvas and rule in messages[0]["content"]
    assert messages[0]["content"].count(skin_reference("character")) == 1
    request = json.loads(messages[1]["content"])
    assert request["goal"] == run.goal
    assert [item["assetId"] for item in request["materialConversation"]["referenceAssets"]] == [asset.id]


@pytest.mark.parametrize("protocol", [MATERIAL_NATIVE_AGENT_PROTOCOL, MATERIAL_JSON_AGENT_PROTOCOL])
def test_material_video_producer_uses_the_video_reference_then_the_final_writing_skill(reference_workspace, protocol):
    session, _, _, _, _, create_run = reference_workspace
    run, step, _ = create_run("media_producer")
    run.limits_json = {**run.limits_json, "providerProtocol": protocol}
    session.commit()
    builder = _json_messages if protocol == MATERIAL_JSON_AGENT_PROTOCOL else _native_messages
    system = builder(run, step, step.role, {}, [], [])[0]["content"]
    assert system.count(skin_reference("video")) == 1
    assert system.index(skin_reference("video")) < system.index("name: sd25-pe")
    assert skin_reference("character") not in system
