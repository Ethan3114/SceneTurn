from functools import lru_cache
from pathlib import Path
from typing import Literal

from app.services.prompts.realistic_skin import skin_reference


VideoPromptMode = Literal["text", "frames", "reference", "edit", "extend"]
_DIRECTORY = Path(__file__).with_name("sd25-pe")
_MODES = {"text", "frames", "reference", "edit", "extend"}
EXAMPLE_START = "【示例开始】以下只展示写作方法，示例中的人物、物件、动作和素材编号只属于示例。"
EXAMPLE_END = "【示例结束】现在根据用户消息中的本镜原文和实际素材独立成稿。"


@lru_cache(maxsize=10)
def video_prompt_instruction(mode: VideoPromptMode = "text", *, include_examples: bool = True) -> str:
    if mode not in _MODES:
        raise ValueError("视频提示词任务方式无效")
    core = (_DIRECTORY / "SKILL.md").read_text(encoding="utf-8")
    rules = (_DIRECTORY / "references" / f"{mode}.md").read_text(encoding="utf-8")
    sections = ["[realistic-skin] " + skin_reference("video"), core, rules]
    if include_examples:
        example = (_DIRECTORY / "references" / "examples" / f"{mode}.md").read_text(encoding="utf-8")
        sections.extend([EXAMPLE_START, example, EXAMPLE_END])
    return "\n".join(sections)
