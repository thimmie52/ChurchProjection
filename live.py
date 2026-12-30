"""What is on the projector and the operator desk, shared by every connected screen."""
import asyncio
import math
import re
import time
from pathlib import Path

from bible import BOOKS, DISPLAY, LAST_VERSE, VERSES, find_book, get_verse
from detector import Detector

SLIDE_CHARS = 260         # verses are grouped onto a slide up to this length
THIRD_CHARS = 150         # the same for the upper and lower third, where long verses are also split
POSITIONS = ("full", "upper", "lower")
AUTO_HOLD_SECONDS = 6     # in Auto, a verse stays up at least this long
MAX_DETECTIONS = 30
THEMES = ("black", "navy", "paper", "green")
BACKGROUNDS = Path(__file__).parent / "backgrounds"  # uploaded images
BACKGROUNDS.mkdir(exist_ok=True)

ABBREVIATIONS = {
    "jn": "John", "jhn": "John", "mt": "Matt", "mk": "Mark", "mrk": "Mark", "lk": "Luke", "gn": "Gen", "ex": "Exod",
    "dt": "Deut", "jdg": "Judg", "pr": "Prov", "is": "Isa", "php": "Phil", "phm": "Phlm", "jm": "Jas", "rm": "Rom",
    "sos": "Song", "1 sm": "1Sam", "2 sm": "2Sam", "1 jn": "1John", "2 jn": "2John", "3 jn": "3John",
}
TYPED = re.compile(r"((?:[123]\s*)?[a-z][a-z .]*?)\.?\s*(\d+)(?:\s*[:.,v ]\s*(\d+)(?:\s*[-–—]\s*(\d+))?)?")


def _plain(text):
    return " ".join(re.findall(r"[a-z]+", text.lower().replace("'", "").replace("’", "")))


SEARCH_TEXT = [(key, f" {_plain(text)} ") for key, text in VERSES.items() if key.split(".")[0] in DISPLAY]


def _typed_book(name):
    name = " ".join(re.sub(r"^([123])\s*", r"\1 ", name.replace(".", " ")).split())
    if code := find_book(name) or ABBREVIATIONS.get(name):
        return code
    compact = name.replace(" ", "")
    for code in DISPLAY:
        if code.lower() == compact:
            return code
    return next((c for n, c in BOOKS.items() if n.startswith(name)), None)


def parse_reference(text: str) -> dict | None:
    """Typed references: "john 3:16", "1cor 13 4-7", "ps 23", or written the way they are spoken."""
    text = " ".join(text.lower().split())
    if (m := TYPED.fullmatch(text)) and (code := _typed_book(m[1])):
        chapter, start, end = (int(n) if n else None for n in m.groups()[1:])
        if start is None and (code, 2) not in LAST_VERSE and chapter > 1:
            chapter, start = 1, chapter  # "jude 3"
        if (code, chapter) in LAST_VERSE:
            return {"book": DISPLAY[code], "chapter": chapter, "verse_start": start, "verse_end": end}
    if code := find_book(text):
        return {"book": DISPLAY[code], "chapter": 1}
    refs = Detector().detect(text)
    return refs[0] if refs else None


def _split(verse: dict, limit: int) -> list[dict]:
    """Cut a long verse into parts of similar length, after punctuation where possible."""
    text, parts = verse["text"], []
    for left in range(math.ceil(len(text) / limit), 1, -1):
        target = len(text) / left
        cuts = [m.end() for m in re.finditer(r"\s", text)]
        cut = min(cuts, key=lambda c: abs(c - target) + (0 if text[c - 2] in ",;:.?!" else 30))
        parts.append(text[:cut].strip())
        text = text[cut:]
    return [{**verse, "text": part} for part in [*parts, text]]


def build_passage(ref: dict, third: bool = False) -> dict | None:
    """Look up a reference and cut it into slides."""
    scripture = get_verse(ref)
    if not scripture:
        return None
    code, chapter = find_book(ref["book"]), int(ref["chapter"])
    slides, size, limit = [], 0, THIRD_CHARS if third else SLIDE_CHARS
    verses = scripture["verses"]
    if third:
        verses = [part for verse in verses for part in _split(verse, limit)]
    for verse in verses:
        if not slides or size + len(verse["text"]) > limit:
            slides.append({"verses": []})
            size = 0
        slides[-1]["verses"].append(verse)
        size += len(verse["text"])
    for slide in slides:
        first, last = slide["verses"][0]["verse"], slide["verses"][-1]["verse"]
        slide["label"] = f"{DISPLAY[code]} {chapter}:{first}" + (f"-{last}" if last != first else "")
    return {"reference": scripture["reference"], "translation": scripture["translation"], "code": code,
            "chapter": chapter, "slides": slides, "index": 0, "third": third}


def neighbour(passage: dict, step: int) -> dict | None:
    """The verse just after (or before) a passage, crossing into the next chapter if needed."""
    code, chapter = passage["code"], passage["chapter"]
    if step > 0:
        verse = passage["slides"][-1]["verses"][-1]["verse"] + 1
        if verse > LAST_VERSE[code, chapter]:
            chapter, verse = chapter + 1, 1
    else:
        verse = passage["slides"][0]["verses"][0]["verse"] - 1
        if verse < 1:
            chapter -= 1
            verse = LAST_VERSE.get((code, chapter), 0)
    return build_passage({"book": DISPLAY[code], "chapter": chapter, "verse_start": verse})


def search(query: str, limit: int = 25) -> dict:
    """A reference if the query is one, otherwise verses containing those words in that order."""
    if (ref := parse_reference(query)) and (passage := build_passage(ref)):
        return {"kind": "reference", "results": [_summary(passage)]}
    words, results = _plain(query), []
    if len(words) >= 3:
        for key, text in SEARCH_TEXT:
            if f" {words}" in text:
                code, chapter, verse = key.split(".")
                results.append({"reference": f"{DISPLAY[code]} {chapter}:{verse}", "text": VERSES[key]})
                if len(results) == limit:
                    break
    return {"kind": "text", "results": results}


def _summary(passage):
    return {"reference": passage["reference"], "text": passage["slides"][0]["verses"][0]["text"]}


def background_images() -> list[str]:
    """File names of the uploaded backgrounds, newest first."""
    files = [f for f in BACKGROUNDS.iterdir() if f.suffix in (".jpg", ".png", ".webp")]
    return [f.name for f in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)]


class Live:
    def __init__(self, detector: Detector):
        self.detector = detector
        self.operators, self.displays = set(), set()
        self.listeners = set()  # pages that send the transcript; they get each heard verse back
        self.preview = self.live = None
        self.queue, self.detections = [], []
        self.mode = "manual"
        self.look = {"theme": "black", "size": 100, "numbers": True, "image": "", "dim": 45,
                     "position": "full"}
        self.whisper = {"state": "off", "error": ""}
        self._changed_at = 0.0
        self._waiting = None  # the Auto-mode task holding the next verse

    # --- sending -------------------------------------------------------

    def display_state(self):
        slide = None
        if self.live:
            slide = {**self.live["slides"][self.live["index"]], "translation": self.live["translation"]}
        return {"type": "display", "slide": slide, "look": self.look}

    def operator_state(self):
        return {"type": "state", "preview": self.preview, "live": self.live, "queue": self.queue,
                "detections": self.detections, "mode": self.mode, "look": self.look, "whisper": self.whisper,
                "displays": len(self.displays), "images": background_images()}

    async def _send(self, group, message):
        async def one(ws):
            try:
                await asyncio.wait_for(ws.send_json(message), 3)
            except Exception:
                group.discard(ws)  # it reconnects by itself
        await asyncio.gather(*(one(ws) for ws in list(group)))

    async def broadcast(self):
        await asyncio.gather(self._send(self.displays, self.display_state()),
                             self._send(self.operators, self.operator_state()))

    async def transcript(self, text, is_final):
        await self._send(self.operators, {"type": "transcript", "text": text, "is_final": is_final})

    # --- changing what is live -----------------------------------------

    def _cancel_waiting(self):
        if self._waiting:
            self._waiting.cancel()
            self._waiting = None

    def _fit(self, passage):
        """Cut the slides for the current position, staying on the same verse."""
        third = self.look["position"] != "full"
        if not passage or passage["third"] == third:
            return passage
        verse = passage["slides"][passage["index"]]["verses"][0]["verse"]
        fitted = build_passage(parse_reference(passage["reference"]), third)
        fitted["index"] = next(i for i, slide in enumerate(fitted["slides"])
                               if any(v["verse"] == verse for v in slide["verses"]))
        return fitted

    def _show(self, passage):
        self._cancel_waiting()
        self.live = passage = self._fit(passage)
        self._changed_at = time.monotonic()
        if passage:
            self.detector.set_context(passage["code"], passage["chapter"])

    async def _show_later(self, passage, delay):
        await asyncio.sleep(delay)
        self._waiting = None
        self._show(passage)
        await self.broadcast()

    async def detected(self, passage, sure, quoted=False):
        """Add a detection to the operator's list, and show it if Auto mode allows."""
        item = {**_summary(passage), "quoted": quoted}
        self.detections = [item, *(d for d in self.detections if d["reference"] != item["reference"])][:MAX_DETECTIONS]
        if self.mode == "auto" and sure and not (self.live and self.live["reference"] == item["reference"]):
            delay = AUTO_HOLD_SECONDS - (time.monotonic() - self._changed_at)
            if self.live and delay > 0:
                self._cancel_waiting()
                self._waiting = asyncio.create_task(self._show_later(passage, delay))
            else:
                self._show(passage)
        await self.broadcast()
        await self._send(self.listeners, {"type": "scripture", "data": {
            "reference": passage["reference"], "translation": passage["translation"],
            "verses": [verse for slide in passage["slides"] for verse in slide["verses"]]}})

    def _step(self, step):
        passage = self.live or self.preview
        if not passage:
            return
        index = passage["index"] + step
        if 0 <= index < len(passage["slides"]):
            moved = {**passage, "index": index}
        else:
            moved = self._fit(neighbour(passage, step))
            if moved and step < 0:
                moved["index"] = len(moved["slides"]) - 1
        if not moved:
            return
        if self.live:
            self._show(moved)
        else:
            self.preview = moved

    def act(self, message: dict):
        """Apply one operator command. Raises ValueError with a message for the operator."""
        action, reference = message.get("action"), str(message.get("reference", ""))
        passage = None
        if reference:
            ref = parse_reference(reference)
            passage = ref and build_passage(ref)
            if not passage:
                raise ValueError(f"{reference} was not found")

        if action == "preview" and passage:
            self.preview = self._fit(passage)
        elif action == "show":
            passage = passage or self.preview
            if not passage:
                raise ValueError("Nothing in preview to show")
            self._show({**passage})
        elif action in ("next", "previous"):
            self._step(1 if action == "next" else -1)
        elif action == "clear":
            self._show(None)
        elif action == "slide" and self.preview:
            index = int(message.get("index", 0))
            self.preview = {**self.preview, "index": max(0, min(index, len(self.preview["slides"]) - 1))}
        elif action == "queue" and passage:
            if all(q["reference"] != passage["reference"] for q in self.queue):
                self.queue.append(_summary(passage))
        elif action == "unqueue":
            self.queue = [q for q in self.queue if q["reference"] != reference]
        elif action == "clear_queue":
            self.queue = []
        elif action == "clear_detections":
            self.detections = []
        elif action == "mode" and message.get("value") in ("manual", "auto"):
            self.mode = message["value"]
            self._cancel_waiting()
        elif action == "look":
            value = message.get("value") or {}
            if value.get("theme") in THEMES:
                self.look["theme"] = value["theme"]
            if "size" in value:
                self.look["size"] = max(50, min(int(value["size"]), 150))
            if value.get("position") in POSITIONS:
                self.look["position"] = value["position"]
                self.preview, self.live = self._fit(self.preview), self._fit(self.live)
            if value.get("image") == "" or value.get("image") in background_images():
                self.look["image"] = value["image"]
            if "dim" in value:
                self.look["dim"] = max(0, min(int(value["dim"]), 85))
            if "numbers" in value:
                self.look["numbers"] = bool(value["numbers"])
