import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { DeckEditor, SongEditor, ThemeEditor, VideoEditor } from "./editors";
import { DeskProvider, useDesk } from "./desk";
import { LiveDesk, LiveMonitor } from "./LiveDesk";
import { useChromeMic } from "./mic";
import "./operator.css";

const VIEWS = { live: "Live", songs: "Songs", decks: "Slides", videos: "Videos", themes: "Themes" };
type View = keyof typeof VIEWS;

function Listen() {
  const { desk, act, notify } = useDesk();
  const chrome = useChromeMic(notify);
  const [source, setSource] = useState("chrome");
  const { whisper } = desk;
  const on = chrome.on || whisper.state === "on";
  const loading = whisper.state === "loading";
  const toggle = () => {
    if (chrome.on) chrome.stop();
    else if (whisper.state === "on") act("whisper", { value: false });
    else if (source === "whisper") act("whisper", { value: true });
    else chrome.start();
  };
  return (
    <div className="group">
      <button className="listen" aria-pressed={on} disabled={loading} onClick={toggle}>{on ? "Stop listening" : "Start listening"}</button>
      <select aria-label="Listen using" value={whisper.state === "off" ? source : "whisper"} disabled={on || loading}
              onChange={(e) => setSource(e.target.value)}>
        <option value="chrome">Chrome (needs internet)</option>
        <option value="whisper">Whisper (offline)</option>
      </select>
      <span className="soft" role="status">{chrome.error || (loading ? "Loading Whisper…" : on ? "Listening" : whisper.error)}</span>
    </div>
  );
}

function App() {
  const { desk, act, notify } = useDesk();
  const [view, setView] = useState<View>("live");
  const dirty = useRef(false);
  const setDirty = (value: boolean) => { dirty.current = value; };

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty.current) e.preventDefault(); };
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, []);

  const go = (next: View) => {
    if (next === view || (dirty.current && !confirm("Leave without saving your changes?"))) return;
    dirty.current = false;
    setView(next);
  };
  const editor = { songs: SongEditor, decks: DeckEditor, videos: VideoEditor, themes: ThemeEditor }[view as Exclude<View, "live">];
  const Editor = editor;

  return (
    <>
      <header>
        <nav aria-label="Sections">
          {(Object.keys(VIEWS) as View[]).map((v) => (
            <button key={v} aria-current={v === view ? "page" : undefined} onClick={() => go(v)}>{VIEWS[v]}</button>
          ))}
        </nav>
        <Listen />
        <div className="group end">
          <div className="choice" role="group" aria-label="When a verse is heard">
            <button aria-pressed={desk.mode === "manual"} title="Heard verses wait for you to show them" onClick={() => act("mode", { value: "manual" })}>Manual</button>
            <button aria-pressed={desk.mode === "auto"} title="Heard verses with a clear chapter and verse go straight to the projector" onClick={() => act("mode", { value: "auto" })}>Auto</button>
          </div>
          <span className={desk.displays ? "soft" : "warn"}>{desk.displays === 1 ? "1 projector" : `${desk.displays || "No"} projectors`} connected</span>
          <button onClick={() => {
            window.open("/display", "projector", "popup,width=960,height=540");
            notify("Drag the new window to the projector screen, then press F for full screen.");
          }}>Open projector</button>
        </div>
      </header>
      {Editor
        ? <main className="editing"><Editor setDirty={setDirty} /><aside><LiveMonitor /></aside></main>
        : <LiveDesk />}
    </>
  );
}

createRoot(document.getElementById("root")!).render(<DeskProvider><App /></DeskProvider>);
