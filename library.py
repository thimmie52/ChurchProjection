"""Songs, slide decks, videos and themes, saved in data/library.json on this computer."""
import json
import math
import os
import re
import uuid
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

DATA = Path(os.getenv("CHURCH_DATA", Path(__file__).parent / "data"))
SONG_LINES = 4        # most lines on one song slide
SONG_THIRD_LINES = 2  # the same in the upper or lower third

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
File = Annotated[str, StringConstraints(pattern=r"^([0-9a-f]{16}\.[a-z0-9]{3,4})?$")]


class Song(BaseModel):
    title: Title
    author: str = Field("", max_length=200)
    text: str = Field("", max_length=50_000)


class Slide(BaseModel):
    title: str = Field("", max_length=300)
    body: str = Field("", max_length=5_000)
    image: File = ""


class Deck(BaseModel):
    title: Title
    slides: list[Slide] = Field(default_factory=list, max_length=300)


class Video(BaseModel):
    title: Title
    file: File
    loop: bool = False


class Theme(BaseModel):
    title: Title
    background: Colour = "#000000"
    ink: Colour = "#ffffff"
    accent: Colour = "#e9c46a"
    strip: Colour | Literal[""] = ""  # behind the text in the upper or lower third
    transparent: bool = False         # nothing behind the text, for vMix or OBS
    media: File = ""                  # image or looping video
    dim: int = Field(45, ge=0, le=85)
    font: Literal["serif", "georgia", "sans", "rounded", "condensed"] = "serif"
    size: int = Field(100, ge=50, le=150)
    align: Literal["left", "center", "right"] = "center"
    bold: bool = False
    uppercase: bool = False
    shadow: bool = True
    numbers: bool = True


MODELS = {"songs": Song, "decks": Deck, "videos": Video, "themes": Theme}
STARTER_THEMES = {
    "black": Theme(title="Black"),
    "navy": Theme(title="Navy", background="#0c1a33", ink="#f6f4ec", accent="#f0c808"),
    "paper": Theme(title="Paper", background="#f7f5ef", ink="#1b1b1b", accent="#8a2b1d", shadow=False),
    "green": Theme(title="Green screen (OBS)", background="#00b140", accent="#e9c46a", strip="#111111"),
    "transparent": Theme(title="Transparent (vMix, OBS)", transparent=True, dim=60),
}
VERSION = 2  # 2 added the transparent theme


class Library:
    def __init__(self, path: Path = DATA / "library.json"):
        self.path = path
        saved = {}
        if path.exists():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:  # never block a service on a damaged file, but keep it
                path.replace(path.with_suffix(".damaged.json"))
                print(f"[LIBRARY] {path} was damaged. It was kept as {path.with_suffix('.damaged.json')}")
        self.songs = saved.get("songs", {})
        self.decks = saved.get("decks", {})
        self.videos = saved.get("videos", {})
        self.themes = {k: Theme(**t).model_dump() for k, t in saved.get("themes", {}).items()}
        if not self.themes:
            self.themes = {k: t.model_dump() for k, t in STARTER_THEMES.items()}
        elif saved.get("version", 1) < 2:
            self.themes.setdefault("transparent", STARTER_THEMES["transparent"].model_dump())
        self.desk = saved.get("desk", {})  # the queue and settings, so a restart keeps them

    def write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"version": VERSION, "songs": self.songs, "decks": self.decks, "videos": self.videos,
                                         "themes": self.themes,
                                         "desk": self.desk}, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(self.path)

    def save(self, kind: str, item, item_id: str | None = None) -> str:
        items = getattr(self, kind)
        if item_id is not None and item_id not in items:
            raise KeyError(item_id)
        item_id = item_id or uuid.uuid4().hex[:12]
        items[item_id] = item.model_dump()
        self.write()
        return item_id

    def delete(self, kind: str, item_id: str):
        items = getattr(self, kind)
        if item_id not in items:
            raise KeyError(item_id)
        if kind == "themes" and len(items) == 1:
            raise ValueError("Keep at least one theme")
        del items[item_id]
        self.write()

    def message(self):
        def listed(items):
            return sorted(({"id": k, **v} for k, v in items.items()), key=lambda i: i["title"].lower())
        return {"type": "library", "songs": listed(self.songs), "decks": listed(self.decks),
                "videos": listed(self.videos), "themes": listed(self.themes)}


HEADER = re.compile(r"\[(.+)]|((?:verse|chorus|pre-?chorus|bridge|intro|outro|tag|refrain|ending|hook)\s*\d*)\s*:?",
                    re.IGNORECASE)


def song_sections(text: str) -> list[tuple[str, list[list[str]]]]:
    """Split lyrics into (name, blocks of lines). A heading with nothing under it repeats that section."""
    sections, block = [], None
    for line in [*text.splitlines(), ""]:
        line = line.strip()
        if match := HEADER.fullmatch(line):
            sections.append(((match[1] or match[2]).strip(), []))
            block = None
        elif not line:
            block = None
        else:
            if block is None:
                block = []
                if sections and not sections[-1][0].isdigit():
                    sections[-1][1].append(block)
                else:  # no headings: every block is its own section
                    sections.append((str(len(sections) + 1), [block]))
            block.append(line)
    known = {}
    for name, blocks in sections:
        if blocks:
            known.setdefault(name.lower(), blocks)
    return [(name, blocks or known[name.lower()]) for name, blocks in sections if blocks or name.lower() in known]


def build_song(song_id: str, song: dict, third: bool = False) -> dict | None:
    limit, slides = SONG_THIRD_LINES if third else SONG_LINES, []
    for at, (name, blocks) in enumerate(song_sections(song["text"])):
        for block in blocks:
            size = math.ceil(len(block) / math.ceil(len(block) / limit))  # 6 lines become 3 + 3, not 4 + 2
            for start in range(0, len(block), size):
                slides.append({"at": at, "label": name, "text": "\n".join(block[start:start + size]), "footer": ""})
    if not slides:
        return None
    slides[0]["footer"] = " · ".join(filter(None, (song["title"], song["author"])))
    return {"key": f"song:{song_id}", "kind": "song", "title": song["title"],
            "text": slides[0]["text"].split("\n")[0], "slides": slides, "index": 0, "third": third}


def build_deck(deck_id: str, deck: dict, third: bool = False) -> dict | None:
    if not deck["slides"]:
        return None
    slides = [{"at": i, "label": str(i + 1), "heading": s["title"], "text": s["body"], "image": s["image"], "footer": ""}
              for i, s in enumerate(deck["slides"])]
    count = len(slides)
    return {"key": f"deck:{deck_id}", "kind": "deck", "title": deck["title"],
            "text": f"{count} slide{'' if count == 1 else 's'}", "slides": slides, "index": 0, "third": third}


def build_video(video_id: str, video: dict, third: bool = False) -> dict | None:
    if not video["file"]:
        return None
    slide = {"at": 0, "label": video["title"], "footer": "", "video": video["file"], "loop": video["loop"]}
    return {"key": f"video:{video_id}", "kind": "video", "title": video["title"], "text": "Video",
            "slides": [slide], "index": 0, "third": third}
