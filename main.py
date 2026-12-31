import asyncio
import hashlib
import ipaddress
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from detector import Detector
from library import MODELS, Library
from live import BACKGROUNDS, SLIDE_IMAGES, VIDEOS, Live, background_files
from passages import build_passage, search
from quotes import QuoteFinder

load_dotenv()
BASE = Path(__file__).parent

# Gemini can cost money, so it only runs when USE_GEMINI=1 is set, and never more often than the daily limit.
extract_references = has_cue = None
if os.getenv("USE_GEMINI") == "1":
    from extractor import extract_references, has_cue
GEMINI_DAILY_LIMIT = int(os.getenv("GEMINI_DAILY_LIMIT", "20"))

detector = Detector()
quote_finder = QuoteFinder()
library = Library()
live = Live(detector, library)
tasks = set()
gemini_used = {"day": "", "count": 0}


@asynccontextmanager
async def lifespan(_):
    loop = asyncio.create_task(live.run_loop())
    yield
    loop.cancel()


class ViewOnly:
    """Other computers may show the projector page, but only this one may control it."""

    PAGES = ("/display", "/overlay", "/ws/display")
    FILES = ("/static/", "/media/")

    def __init__(self, app):
        self.app = app
        self.remote_operator = os.getenv("ALLOW_REMOTE_OPERATOR") == "1"

    @staticmethod
    def is_this_computer(scope) -> bool:
        try:
            address = ipaddress.ip_address(scope["client"][0])
        except (TypeError, ValueError):
            return False
        return (getattr(address, "ipv4_mapped", None) or address).is_loopback

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket") or self.remote_operator or self.is_this_computer(scope) \
                or scope["path"] in self.PAGES or scope["path"].startswith(self.FILES):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        await PlainTextResponse("Open the operator page on the computer that runs the app, at http://localhost:8000/operator",
                                403)(scope, receive, send)


app = FastAPI(lifespan=lifespan)
app.add_middleware(ViewOnly)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")  # built from frontend/
app.mount("/media/backgrounds", StaticFiles(directory=BACKGROUNDS), name="backgrounds")
app.mount("/media/slides", StaticFiles(directory=SLIDE_IMAGES), name="slides")
app.mount("/media/videos", StaticFiles(directory=VIDEOS), name="videos")


@app.get("/")
def index():
    return RedirectResponse("/operator")


@app.get("/operator")
def operator_page():
    return FileResponse(BASE / "static/operator.html")


@app.get("/display")
@app.get("/overlay")  # the same page for vMix or OBS: transparent themes really are transparent, and no hints
def display_page():
    return FileResponse(BASE / "static/display.html")


@app.get("/bridge")
def bridge_page():
    """The original microphone-only page."""
    return FileResponse(BASE / "stt/chrome_bridge.html")


@app.get("/api/search")
def api_search(q: str = ""):
    return search(q[:200])


# --- transcript -> verses --------------------------------------------------

async def ask_gemini(text):
    today = time.strftime("%Y-%m-%d")
    if gemini_used["day"] != today:
        gemini_used.update(day=today, count=0)
    if gemini_used["count"] >= GEMINI_DAILY_LIMIT:
        return
    gemini_used["count"] += 1
    for ref in await extract_references(text):
        if passage := build_passage(ref):
            await live.detected(passage, sure=False)  # a guess, so the operator decides


async def handle_transcript(text: str, is_final: bool):
    await live.transcript(text, is_final)
    if not is_final:
        return
    refs = detector.detect(text)
    spoken = [build_passage(ref) for ref in refs]
    quotes = [build_passage(ref) for ref in quote_finder.find(text)]
    for passage in quotes:
        if passage["key"] not in [p["key"] for p in spoken if p]:
            print(f"[QUOTE] {passage['title']}")
            await live.detected(passage, sure=False, quoted=True)  # only ever a suggestion
    for ref, passage in zip(refs, spoken):
        if passage:
            print(f"[VERSE] {passage['title']}")
            await live.detected(passage, ref["sure"])
    if not refs and not quotes and extract_references and has_cue(text):
        task = asyncio.create_task(ask_gemini(text))  # in the background, so listening never waits
        tasks.add(task)
        task.add_done_callback(tasks.discard)


def same_origin(ws: WebSocket | Request) -> bool:
    """Stops other websites open in the browser from controlling the projector."""
    origin = ws.headers.get("origin")
    return origin is None or urlparse(origin).netloc == ws.headers.get("host")


@app.websocket("/ws/transcript")
async def transcript_ws(ws: WebSocket):
    if not same_origin(ws):
        return await ws.close(1008)
    await ws.accept()
    live.listeners.add(ws)
    try:
        while True:
            data = await ws.receive_json()
            text = str(data.get("text", "")).strip()
            if text:
                await handle_transcript(text, bool(data.get("is_final")))
    except WebSocketDisconnect:
        pass
    finally:
        live.listeners.discard(ws)


# --- songs, slides and themes ----------------------------------------------

def check_origin(request: Request):
    if not same_origin(request):
        raise HTTPException(403)


async def save_item(kind: str, request: Request, item_id: str | None = None):
    check_origin(request)
    if kind not in MODELS:
        raise HTTPException(404)
    try:
        item = MODELS[kind].model_validate_json(await request.body())
    except ValidationError as e:
        problem = e.errors()[0]
        raise HTTPException(422, f"{'.'.join(map(str, problem['loc']))}: {problem['msg']}")
    try:
        item_id = library.save(kind, item, item_id)
    except KeyError:
        raise HTTPException(404, "It was deleted in another window")
    await live.library_changed()
    return {"id": item_id}


@app.post("/api/library/{kind}")
async def create_item(kind: str, request: Request):
    return await save_item(kind, request)


@app.put("/api/library/{kind}/{item_id}")
async def update_item(kind: str, item_id: str, request: Request):
    return await save_item(kind, request, item_id)


@app.delete("/api/library/{kind}/{item_id}")
async def delete_item(kind: str, item_id: str, request: Request):
    check_origin(request)
    if kind not in MODELS:
        raise HTTPException(404)
    try:
        library.delete(kind, item_id)
        if kind == "videos":  # videos are large, so files nothing uses any more are removed
            used = {video["file"] for video in library.videos.values()}
            on_screen = live.live and live.live["slides"][0].get("video")
            for file in VIDEOS.iterdir():
                if file.suffix in VIDEO and file.name not in used and file.name != on_screen:
                    try:
                        file.unlink()
                    except OSError:  # still open on Windows: it goes with the next delete
                        pass
    except KeyError:
        raise HTTPException(404, "It was already deleted")
    except ValueError as e:
        raise HTTPException(409, str(e))
    await live.library_changed()


# --- uploads ----------------------------------------------------------------

MAX_IMAGE = 20 * 1024 * 1024
MAX_VIDEO = 4 * 1024 * 1024 * 1024
VIDEO = (".mp4", ".webm")
IMAGE = (".jpg", ".png", ".webp")
UPLOADS = {  # folder -> (where, what it takes, how to say so)
    "backgrounds": (BACKGROUNDS, IMAGE + VIDEO, "a JPG, PNG or WebP image, or an MP4 or WebM video"),
    "slides": (SLIDE_IMAGES, IMAGE, "a JPG, PNG or WebP image"),
    "videos": (VIDEOS, VIDEO, "an MP4 or WebM video"),
}


def file_type(start: bytes) -> str | None:
    if start.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if start.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if start[:4] == b"RIFF" and start[8:12] == b"WEBP":
        return ".webp"
    if start[4:8] == b"ftyp" and start[8:12] != b"qt  ":
        return ".mp4"
    if start.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm"
    return None


@app.post("/api/media/{folder}")
async def upload(folder: str, request: Request):
    """The request body is the file itself."""
    check_origin(request)
    if folder not in UPLOADS:
        raise HTTPException(404)
    target, allowed, wanted = UPLOADS[folder]
    temporary = target / f"{uuid.uuid4().hex}.part"
    digest, start, size, suffix = hashlib.sha256(), b"", 0, None
    try:
        with temporary.open("wb") as file:
            async for chunk in request.stream():
                if len(start) < 12:
                    start += chunk[:12]
                    suffix = file_type(start)
                size += len(chunk)
                if len(start) >= 12 and suffix not in allowed:
                    break
                if size > (MAX_VIDEO if suffix in VIDEO else MAX_IMAGE):
                    raise HTTPException(413, "is larger than " + ("4 GB" if suffix in VIDEO else "20 MB"))
                digest.update(chunk)
                file.write(chunk)
        if suffix not in allowed:
            raise HTTPException(415, f"is not {wanted}")
        name = digest.hexdigest()[:16] + suffix  # the same file twice is stored once
        temporary.replace(target / name)
    finally:
        temporary.unlink(missing_ok=True)
    await live.broadcast()
    return {"name": name}


@app.delete("/api/media/backgrounds/{name}")
async def delete_background(name: str, request: Request):
    check_origin(request)
    if name not in background_files():
        raise HTTPException(404)
    for theme in library.themes.values():
        if theme["media"] == name:
            theme["media"] = ""
    library.write()
    (BACKGROUNDS / name).unlink()
    await live.library_changed()


# --- Whisper: offline listening on the server computer's microphone ---------

whisper_listener = None
whisper_lock = asyncio.Lock()


def on_whisper(loop):
    def callback(event):
        asyncio.run_coroutine_threadsafe(handle_transcript(event.text, event.is_final), loop)
    return callback


async def set_whisper(on: bool):
    global whisper_listener
    async with whisper_lock:
        if on and live.whisper["state"] == "on":
            return
        loop = asyncio.get_running_loop()

        def start():
            global whisper_listener
            import sounddevice
            sounddevice.check_input_settings(samplerate=16000, channels=1)  # fail now if there is no microphone
            if whisper_listener is None:
                from stt.whisper_listener import WhisperListener  # heavy, so only loaded when used
                whisper_listener = WhisperListener(on_whisper(loop), os.getenv("WHISPER_MODEL", "base.en"))
            whisper_listener.start()

        if on:
            live.whisper = {"state": "loading", "error": ""}
            await live.broadcast()
            try:
                await asyncio.to_thread(start)
                live.whisper = {"state": "on", "error": ""}
            except Exception as e:
                print(f"[WHISPER ERROR] {e!r}")
                live.whisper = {"state": "off", "error": f"Whisper could not start: {e}"}
        else:
            if whisper_listener:
                await asyncio.to_thread(whisper_listener.stop)
            live.whisper = {"state": "off", "error": ""}
        await live.broadcast()


# --- screens ----------------------------------------------------------------

@app.websocket("/ws/display")
async def display_ws(ws: WebSocket):
    if not same_origin(ws):
        return await ws.close(1008)
    await ws.accept()
    live.displays.add(ws)
    try:
        await live.broadcast()
        while True:
            message = await ws.receive_json()
            if isinstance(message, dict) and "ended" in message:
                await live.video_ended(message["ended"])
    except WebSocketDisconnect:
        pass
    finally:
        live.displays.discard(ws)
        await live.broadcast()


@app.websocket("/ws/operator")
async def operator_ws(ws: WebSocket):
    if not same_origin(ws):
        return await ws.close(1008)
    await ws.accept()
    live.operators.add(ws)
    try:
        await ws.send_json(library.message())
        await ws.send_json(live.operator_state())
        while True:
            message = await ws.receive_json()
            try:
                if message.get("action") == "whisper":
                    task = asyncio.create_task(set_whisper(bool(message.get("value"))))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
                    continue
                live.act(message)
            except (ValueError, TypeError, AttributeError) as e:
                await ws.send_json({"type": "error", "message": str(e)})
                continue
            await live.broadcast()
    except WebSocketDisconnect:
        pass
    finally:
        live.operators.discard(ws)
