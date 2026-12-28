from dataclasses import dataclass, asdict
from typing import Callable, Literal

@dataclass
class TranscriptEvent:
    text: str
    is_final: bool
    source: Literal["whisper", "chrome"]

    def to_dict(self) -> dict:
        return asdict(self)

TranscriptCallback = Callable[[TranscriptEvent], None]