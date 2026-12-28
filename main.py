from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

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

            if is_final:
                print(f"[FINAL] {text}")
                refs = extract_references(text)
                if refs:
                    print(f"[EXTRACTED] {refs}")
    except WebSocketDisconnect:
        print("[WS] Chrome disconnected")