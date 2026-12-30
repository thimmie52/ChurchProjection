import asyncio
import hashlib
import os
import time
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from detector import Detector
from live import BACKGROUNDS, Live, background_images, build_passage, search
from quotes import QuoteFinder

load_dotenv()
BASE = Path(__file__).parent

# Gemini can cost money, so it only runs when USE_GEMINI=1 is set, and never more often than the daily limit.
extract_references = has_cue = None
if os.getenv("USE_GEMINI") == "1":
    from extractor import extract_references, has_cue
GEMINI_DAILY_LIMIT = int(os.getenv("GEMINI_DAILY_LIMIT", "20"))

app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.mount("/backgrounds", StaticFiles(directory=BACKGROUNDS), name="backgrounds")
detector = Detector()
quote_finder = QuoteFinder()
live = Live(detector)
tasks = set()
gemini_used = {"day": "", "count": 0}


@app.get("/")
def index():
    return RedirectResponse("/operator")


@app.get("/operator")
def operator_page():
    return FileResponse(BASE / "static/operator.html")


@app.get("/display")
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
        if passage["reference"] not in [p["reference"] for p in spoken if p]:
            print(f"[QUOTE] {passage['reference']}")
            await live.detected(passage, sure=False, quoted=True)  # only ever a suggestion
    for ref, passage in zip(refs, spoken):
        if passage:
            print(f"[VERSE] {passage['reference']}")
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


# --- background images -------------------------------------------------------

MAX_IMAGE_BYTES = 20 * 1024 * 1024


def image_type(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


@app.post("/api/backgrounds")
async def add_background(request: Request):
    """The request body is the image file itself."""
    if not same_origin(request):
        raise HTTPException(403)
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "is larger than 20 MB")
    suffix = image_type(data)
    if not suffix:
        raise HTTPException(415, "is not a JPG, PNG or WebP image")
    name = hashlib.sha256(data).hexdigest()[:16] + suffix  # the same image twice is stored once
    (BACKGROUNDS / name).write_bytes(data)
    await live.broadcast()
    return {"name": name}


@app.delete("/api/backgrounds/{name}")
async def remove_background(name: str, request: Request):
    if not same_origin(request):
        raise HTTPException(403)
    if name not in background_images():
        raise HTTPException(404)
    if live.look["image"] == name:
        live.look["image"] = ""
    (BACKGROUNDS / name).unlink()
    await live.broadcast()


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
            await ws.receive_text()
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
