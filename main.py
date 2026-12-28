from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from bible import get_verse
from extractor import extract_references

app = FastAPI()


@app.get("/", response_class=HTMLResponse)
def index():
    return Path("stt/chrome_bridge.html").read_text(encoding="utf-8")


@app.websocket("/ws/transcript")
async def transcript_ws(ws: WebSocket):
    await ws.accept()
    print("[WS] Chrome connected")
    try:
        while True:
            data = await ws.receive_json()
            text = data.get("text", "")
            is_final = data.get("is_final", False)

            if not is_final:
                continue

            print(f"[FINAL] {text}")
            refs = await extract_references(text)
            if not refs:
                continue

            print(f"[EXTRACTED] {refs}")
            for ref in refs:
                scripture = get_verse(ref)
                if scripture is None:
                    print(f"[SKIPPED - NOT FOUND] {ref}")
                    continue

                print(f"[VERSE] {scripture['reference']} ({scripture['translation']})")
                for v in scripture["verses"]:
                    print(f"  {v['verse']}. {v['text']}")
                # Send the resolved scripture back over the WebSocket too
                await ws.send_json({"type": "scripture", "data": scripture})
    except WebSocketDisconnect:
        print("[WS] Chrome disconnected")