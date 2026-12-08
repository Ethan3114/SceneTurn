import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Prose = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20000)]
RequiredProse = Annotated[Prose, Field(min_length=1)]
Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]
_IMAGE_UNAVAILABLE = re.compile(
    r"(?:未收到|没有收到|未能读取|无法(?:读取|查看|访问)|看不到)\s*(?:实际的?|对应的?|这张|任何|上传的)?\s*(?:参考)?(?:图片|图像|图的?内容|图文件|图(?=[，。；\s]|$))"
    r"|(?:参考图|图片|图像)(?:内容|文件)?(?:未提供|未上传|不可见|不可访问)"
)


class VideoShot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    number: int = Field(ge=1)
    start: Seconds
    end: Seconds
    camera: RequiredProse
    action: RequiredProse
    sound: Prose = ""


class TimedVideoPromptResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    assets: Prose = ""
    look: Prose = ""
    shots: list[VideoShot] = Field(min_length=1)
    sound: Prose = ""

    @model_validator(mode="after")
    def continuous_timing(self):
        previous_end = 0
        previous_number = 0
        for shot in self.shots:
            if shot.start != previous_end or shot.end <= shot.start:
                raise ValueError("各段从第 0 秒起连续排列，每段结束时间须晚于开始时间")
            if shot.number < previous_number:
                raise ValueError("沿用原镜头编号，同一镜头的连续动作使用同一编号")
            previous_end = shot.end
            previous_number = shot.number
        return self

    def render(self, asset_text: str | None = None) -> str:
        sections = []
        assets = self.assets if asset_text is None else asset_text
        if assets:
            sections.append(f"【资产锁定】\n{assets}")
        if self.look:
            sections.append(f"【画面与表演】\n{self.look}")
        for shot in self.shots:
            start = format_seconds(shot.start)
            end = format_seconds(shot.end)
            lines = [f"镜头 {shot.number:02d}｜{start}–{end} 秒｜{shot.camera}", shot.action]
            if shot.sound:
                lines.append(f"声音｜{shot.sound}")
            sections.append("\n".join(lines))
        if self.sound:
            sections.append(f"【全片声音】\n{self.sound}")
        return "\n\n".join(sections)


class VideoPromptResult(TimedVideoPromptResult):
    shots: list[VideoShot] = Field(min_length=1, description="每项覆盖一秒，按 0–1、1–2 秒依次写到片段结束。")

    @model_validator(mode="after")
    def one_entry_per_second(self):
        for second, shot in enumerate(self.shots):
            if shot.start != second or shot.end != second + 1:
                raise ValueError("视频提示词每秒须独立写出机位和动作")
        return self


class VideoReferenceBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    reference: str = Field(pattern=r"^@(图片|视频)[1-9][0-9]*$")
    visible: Prose = Field(default="", description="写出在这张图片中实际观察到的对象和识别特征，同图多人分别描述。视频留空。")
    usage: RequiredProse = Field(description="写明这个编号具体影响本镜的哪些人物、物件、场景、动作或构图。人物姓名须有明确的素材对应依据。")

    @model_validator(mode="after")
    def image_observation(self):
        if self.reference.startswith("@图片") != bool(self.visible):
            raise ValueError("每张图片须写出所见内容，视频仅填写本镜用途")
        if self.visible and _IMAGE_UNAVAILABLE.search(self.visible + "\n" + self.usage):
            raise ValueError("图片参考项须描述所见内容与拍摄用途")
        return self


class VisualVideoPromptResult(VideoPromptResult):
    assets: Literal[""] = ""
    referenceBindings: list[VideoReferenceBinding] = Field(min_length=1, description="按本次素材清单的顺序，每个素材编号填写一项。")

    def asset_lines(self, selected: list[dict]) -> str:
        if [item.reference for item in self.referenceBindings] != [item["reference"] for item in selected]:
            raise ValueError("素材编号须与本次选取的素材逐项对应")
        lines = []
        for item, source in zip(self.referenceBindings, selected, strict=True):
            prefix = item.reference
            if source["role"] in {"首帧", "尾帧"}:
                prefix += f"作为{source['role']}。"
            lines.append(" ".join(part for part in (prefix, item.visible, item.usage) if part))
        return "\n".join(lines)


def format_seconds(value: float) -> str:
    return str(int(value)) if value.is_integer() else str(value)
