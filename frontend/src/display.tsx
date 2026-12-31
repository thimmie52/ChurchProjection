import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./display.css";
import { Screen } from "./Screen";
import { connect } from "./socket";
import type { DisplayState } from "./types";

// vMix and OBS load /overlay. There, a transparent theme lets the camera or video show through.
const overlay = location.pathname === "/overlay";

const toggleFullscreen = () => document.fullscreenElement
  ? document.exitFullscreen()
  : document.documentElement.requestFullscreen().catch(() => {});

function Display() {
  const [state, setState] = useState<DisplayState | null>(null);
  const [hint, setHint] = useState(true);
  const [needsClick, setNeedsClick] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const send = useRef<(message: unknown) => boolean>(() => false);

  // If the connection drops, the last slide stays up until the server is back.
  useEffect(() => { send.current = connect("/ws/display", setState); }, []);

  const seeThrough = overlay && Boolean(state?.theme.transparent);
  useEffect(() => { document.documentElement.classList.toggle("see-through", seeThrough); }, [seeThrough]);

  useEffect(() => {
    let timer: number;
    const show = () => { setHint(true); clearTimeout(timer); timer = window.setTimeout(() => setHint(false), 4000); };
    const key = (e: KeyboardEvent) => { if (e.key.toLowerCase() === "f" && !e.ctrlKey && !e.metaKey) toggleFullscreen(); };
    const changed = () => setFullscreen(Boolean(document.fullscreenElement));
    // Any click or key gives permission for sound.
    const unmute = () => {
      const video = document.querySelector<HTMLVideoElement>("video.programme");
      if (video) video.muted = false;
      setNeedsClick(false);
    };
    // Keep the projector computer from going to sleep.
    const awake = () => { if (!document.hidden) navigator.wakeLock?.request("screen").catch(() => {}); };
    show();
    awake();
    addEventListener("mousemove", show);
    addEventListener("keydown", key);
    addEventListener("keydown", unmute);
    addEventListener("click", unmute);
    document.addEventListener("fullscreenchange", changed);
    document.addEventListener("visibilitychange", awake);
    return () => {
      clearTimeout(timer);
      removeEventListener("mousemove", show);
      removeEventListener("keydown", key);
      removeEventListener("keydown", unmute);
      removeEventListener("click", unmute);
      document.removeEventListener("fullscreenchange", changed);
      document.removeEventListener("visibilitychange", awake);
    };
  }, []);

  if (!state) return null;
  return (
    <>
      <Screen slide={state.slide} theme={state.theme} position={state.position} playback={state.playback} loopVideo={state.loop_video}
              sound onEnded={(run) => send.current({ ended: run })} onMuted={() => setNeedsClick(true)} />
      {!overlay && <div className={state.position === "lower" ? "hints top" : "hints"}>
        {needsClick && state.slide?.video && <button>Click for sound</button>}
        {hint && !fullscreen && <button onClick={toggleFullscreen}>Click here or press F for full screen</button>}
      </div>}
    </>
  );
}

createRoot(document.getElementById("root")!).render(<Display />);
