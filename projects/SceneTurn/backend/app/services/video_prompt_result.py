from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Prose = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20000)]
RequiredProse = Annotated[Prose, Field(min_length=1)]
Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]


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

    def render(self) -> str:
        sections = []
        if self.assets:
            sections.append(f"【资产锁定】\n{self.assets}")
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


def format_seconds(value: float) -> str:
    return str(int(value)) if value.is_integer() else str(value)
