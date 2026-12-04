from functools import lru_cache
from pathlib import Path
from typing import Literal


@lru_cache(maxsize=2)
def skin_reference(kind: Literal["character", "video"]) -> str:
    directory = Path(__file__).with_name("realistic-skin") / "references"
    return (directory / f"{kind}.md").read_text(encoding="utf-8").strip()
