"""What is on the projector and the operator desk, shared by every connected screen."""
import asyncio
import time
from pathlib import Path

from detector import Detector
from library import DATA, Library, build_deck, build_song, build_video
from passages import build_passage, neighbour, parse_reference, summary

AUTO_HOLD_SECONDS = 6     # in Auto, a verse stays up at least this long
MAX_DETECTIONS = 30
KINDS = ("scripture", "song", "deck", "video")
POSITIONS = ("full", "upper", "lower")
LOOP_SCOPES = ("item", "queue")
BACKGROUNDS = Path(__file__).parent / "backgrounds"  # uploaded images and videos for themes
SLIDE_IMAGES = DATA / "slides"                       # uploaded images for slides
VIDEOS = DATA / "videos"                             # uploaded videos to play as part of the programme
for _folder in (BACKGROUNDS, SLIDE_IMAGES, VIDEOS):
    _folder.mkdir(parents=True, exist_ok=True)


def background_files() -> list[str]:
    """Uploaded backgrounds, newest first."""
    files = [f for f in BACKGROUNDS.iterdir() if f.suffix in (".jpg", ".png", ".webp", ".mp4", ".webm")]
    return [f.name for f in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)]


class Live:
    def __init__(self, detector: Detector, library: Library):
        self.detector, self.library = detector, library
        self.operators, self.displays = set(), set()
        self.listeners = set()  # pages that send the transcript; they get each heard verse back
        self.preview = self.live = None
        self.playback = {"run": 0, "paused": False}  # "run" goes up when a video starts from the beginning
        self.last_kind = "scripture"  # whose background stays up after Clear
        self.detections = []
        self.mode = "manual"
        self.whisper = {"state": "off", "error": ""}
        self._changed_at = 0.0
        self._waiting = None  # the Auto-mode task holding the next verse

        desk = library.desk
        self.queue = desk.get("queue", [])
        self.loop = {"on": False, "seconds": 10, "scope": "item", **desk.get("loop", {})}
        self.loop["on"] = False  # never starts moving by itself after a restart
        self.looks = {kind: {"theme": "", "position": "full", **desk.get("looks", {}).get(kind, {})} for kind in KINDS}
        self.check_themes()

    def remember(self):
        desk = {"queue": self.queue, "loop": self.loop, "looks": self.looks}
        if desk != self.library.desk:
            self.library.desk = {"queue": list(self.queue), "loop": dict(self.loop),
                                 "looks": {k: dict(v) for k, v in self.looks.items()}}
            self.library.write()

    # --- sending -------------------------------------------------------

    def display_state(self):
        look = self.looks[self.live["kind"] if self.live else self.last_kind]
        return {"type": "display", "slide": self.live and self.live["slides"][self.live["index"]],
                "theme": self.library.themes[look["theme"]], "position": look["position"], "playback": self.playback,
                "loop_video": self.loop["on"] and self.loop["scope"] == "item"}

    def operator_state(self):
        return {"type": "state", "preview": self.preview, "live": self.live, "queue": self.queue,
                "detections": self.detections, "mode": self.mode, "looks": self.looks, "loop": self.loop,
                "whisper": self.whisper, "displays": len(self.displays), "backgrounds": background_files(),
                "last_kind": self.last_kind, "playback": self.playback}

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

    async def library_changed(self):
        """After an edit: refresh what is in preview, and drop what no longer exists."""
        self.check_themes()
        self.queue = [summary(item) for q in self.queue if (item := self.build(q["key"]))]
        if self.preview:
            index, self.preview = self.preview["index"], self.build(self.preview["key"])
            if self.preview:
                self.preview["index"] = min(index, len(self.preview["slides"]) - 1)
        self.remember()
        await self._send(self.operators, self.library.message())
        await self.broadcast()

    async def transcript(self, text, is_final):
        await self._send(self.operators, {"type": "transcript", "text": text, "is_final": is_final})

    # --- changing what is live -----------------------------------------

    def check_themes(self):
        for look in self.looks.values():
            if look["theme"] not in self.library.themes:
                look["theme"] = next(iter(self.library.themes))

    def build(self, key: str) -> dict | None:
        """Anything that can be shown, from its key: "scripture:John 3:16", "song:<id>" or "deck:<id>"."""
        kind, _, name = key.partition(":")
        if kind not in KINDS:
            return None
        third = self.looks[kind]["position"] != "full"
        if kind == "scripture":
            ref = parse_reference(name)
            return ref and build_passage(ref, third)
        if kind == "song":
            song = self.library.songs.get(name)
            return song and build_song(name, song, third)
        if kind == "video":
            video = self.library.videos.get(name)
            return video and build_video(name, video, third)
        deck = self.library.decks.get(name)
        return deck and build_deck(name, deck, third)

    def _fit(self, item):
        """Cut the slides for the current position, staying on the same verse or section."""
        if not item or item["third"] == (self.looks[item["kind"]]["position"] != "full"):
            return item
        fitted = self.build(item["key"])
        if not fitted:
            return item
        at = item["slides"][item["index"]]["at"]
        fitted["index"] = next((i for i, s in enumerate(fitted["slides"]) if s["at"] == at
                                or any(v["verse"] == at for v in s.get("verses", ()))), 0)
        return fitted

    def _cancel_waiting(self):
        if self._waiting:
            self._waiting.cancel()
            self._waiting = None

    def _show(self, item):
        self._cancel_waiting()
        self.live = item = self._fit(item)
        self._changed_at = time.monotonic()
        if item:
            if item["kind"] == "video":
                self.playback = {"run": self.playback["run"] + 1, "paused": False}
            else:
                self.last_kind = item["kind"]
            if item["kind"] == "scripture":
                self.detector.set_context(item["code"], item["chapter"])

    async def _show_later(self, passage, delay):
        await asyncio.sleep(delay)
        self._waiting = None
        self._show(passage)
        await self.broadcast()

    async def detected(self, passage, sure, quoted=False):
        """Add a detection to the operator's list, and show it if Auto mode allows."""
        item = {**summary(passage), "quoted": quoted}
        self.detections = [item, *(d for d in self.detections if d["key"] != item["key"])][:MAX_DETECTIONS]
        if self.mode == "auto" and sure and not (self.live and self.live["key"] == item["key"]):
            delay = AUTO_HOLD_SECONDS - (time.monotonic() - self._changed_at)
            if self.live and delay > 0:
                self._cancel_waiting()
                self._waiting = asyncio.create_task(self._show_later(passage, delay))
            else:
                self._show(passage)
        await self.broadcast()
        await self._send(self.listeners, {"type": "scripture", "data": {
            "reference": passage["title"], "translation": passage["translation"],
            "verses": [verse for slide in passage["slides"] for verse in slide["verses"]]}})

    def _step(self, step):
        item = self.live or self.preview
        if not item:
            return
        index = item["index"] + step
        if 0 <= index < len(item["slides"]):
            moved = {**item, "index": index}
        elif item["kind"] == "scripture":  # carry on reading into the next verse
            moved = self._fit(neighbour(item, step))
            if moved and step < 0:
                moved["index"] = len(moved["slides"]) - 1
        else:
            return
        if not moved:
            return
        if self.live:
            self._show(moved)
        else:
            self.preview = moved

    # --- looping --------------------------------------------------------

    def loop_step(self) -> bool:
        """Move a loop on by one slide, starting again at the end. Returns whether anything changed."""
        if not self.loop["on"] or not self.live or self._waiting:
            return False
        if self.live["index"] + 1 < len(self.live["slides"]):
            self._show({**self.live, "index": self.live["index"] + 1})
            return True
        following = None
        if self.loop["scope"] == "queue":
            keys = [q["key"] for q in self.queue]
            at = keys.index(self.live["key"]) + 1 if self.live["key"] in keys else 0
            following = next((item for key in keys[at:] + keys[:at] if (item := self.build(key))), None)
        if following is None:
            following = {**self.live, "index": 0}
        if following["key"] == self.live["key"] and len(following["slides"]) == 1 and following["kind"] != "video":
            return False
        self._show(following)
        return True

    async def video_ended(self, run):
        """A projector finished a video: in a queue loop, that is the time to move on."""
        if self.live and self.live["kind"] == "video" and run == self.playback["run"] and self.loop_step():
            await self.broadcast()

    async def run_loop(self):
        while True:
            await asyncio.sleep(0.2)
            if self.live and self.live["kind"] == "video":
                continue  # videos play to the end
            if self.loop["on"] and time.monotonic() - self._changed_at >= self.loop["seconds"] and self.loop_step():
                await self.broadcast()

    # --- operator commands ----------------------------------------------

    def act(self, message: dict):
        """Apply one operator command. Raises ValueError with a message for the operator."""
        action, key, value = message.get("action"), str(message.get("key", "")), message.get("value")
        item = None
        if key and action in ("preview", "show", "queue"):
            item = self.build(key)
            if not item:
                raise ValueError("That could not be opened. It may be empty or deleted.")

        if action == "preview" and item:
            self.preview = item
        elif action == "show":
            item = item or self.preview
            if not item:
                raise ValueError("Nothing in preview to show")
            self._show({**item})
        elif action in ("next", "previous"):
            self._step(1 if action == "next" else -1)
        elif action == "clear":
            self._show(None)
        elif action in ("preview_slide", "live_slide"):
            shown = self.preview if action == "preview_slide" else self.live
            if shown:
                moved = {**shown, "index": max(0, min(int(value), len(shown["slides"]) - 1))}
                if action == "live_slide":
                    self._show(moved)
                else:
                    self.preview = moved
        elif action == "pause":
            self.playback = {**self.playback, "paused": bool(value)}
        elif action == "restart" and self.live and self.live["kind"] == "video":
            self.playback = {"run": self.playback["run"] + 1, "paused": False}
        elif action == "queue" and item:
            if all(q["key"] != item["key"] for q in self.queue):
                self.queue.append(summary(item))
        elif action == "unqueue":
            self.queue = [q for q in self.queue if q["key"] != key]
        elif action == "move_queue":
            at = next((i for i, q in enumerate(self.queue) if q["key"] == key), None)
            to = None if at is None else at + (1 if int(value) > 0 else -1)
            if to is not None and 0 <= to < len(self.queue):
                self.queue[at], self.queue[to] = self.queue[to], self.queue[at]
        elif action == "clear_queue":
            self.queue = []
        elif action == "clear_detections":
            self.detections = []
        elif action == "mode" and value in ("manual", "auto"):
            self.mode = value
            self._cancel_waiting()
        elif action == "loop":
            if "seconds" in value:
                self.loop["seconds"] = max(2, min(int(value["seconds"]), 600))
            if value.get("scope") in LOOP_SCOPES:
                self.loop["scope"] = value["scope"]
            if "on" in value:
                self.loop["on"] = bool(value["on"])
                self._changed_at = time.monotonic()  # the current slide gets its full time
        elif action == "look" and message.get("kind") in KINDS:
            look = self.looks[message["kind"]]
            if value.get("theme") in self.library.themes:
                look["theme"] = value["theme"]
            if value.get("position") in POSITIONS:
                look["position"] = value["position"]
                self.preview, self.live = self._fit(self.preview), self._fit(self.live)
        self.remember()
