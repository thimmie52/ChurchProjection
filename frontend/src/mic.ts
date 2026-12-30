import { useCallback, useEffect, useRef, useState } from "react";
import { connect } from "./socket";

/** Chrome's speech recognition, sent to the server as it is heard. */
export function useChromeMic(notify: (text: string) => void) {
  const [on, setOn] = useState(false);
  const [error, setError] = useState("");
  const session = useRef<any>(null);
  const send = useRef<(message: unknown) => boolean>(() => false);

  useEffect(() => {
    send.current = connect("/ws/transcript", () => {});
    return () => { session.current?.stop(); session.current = null; };
  }, []);

  const stop = useCallback(() => {
    const running = session.current;
    session.current = null;
    running?.stop();
    setOn(false);
    setError("");
  }, []);

  const start = useCallback(() => {
    const Recognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!Recognition) {
      notify("This browser has no speech recognition. Use Chrome or Edge, or switch to Whisper.");
      return;
    }
    const mine = new Recognition();
    let failed = false;
    session.current = mine;
    mine.lang = "en-NG";
    mine.continuous = true;
    mine.interimResults = true;
    mine.onresult = (event: any) => {
      failed = false;
      setError("");
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const text = event.results[i][0].transcript.trim();
        if (text) send.current({ text, is_final: event.results[i].isFinal });
      }
    };
    mine.onerror = ({ error: problem }: any) => {
      if (problem === "no-speech" || problem === "aborted" || session.current !== mine) return;
      if (["not-allowed", "service-not-allowed", "audio-capture"].includes(problem)) {
        session.current = null;
        setOn(false);
        setError(problem === "audio-capture" ? "No microphone found" : "Microphone blocked. Allow it in the address bar");
      } else {
        failed = true;
        setError(problem === "network" ? "No internet for speech recognition, retrying" : `Speech error: ${problem}`);
      }
    };
    mine.onend = () => { // Chrome stops by itself every so often
      setTimeout(() => {
        if (session.current === mine) try { mine.start(); } catch { /* already running */ }
      }, failed ? 2000 : 250);
    };
    mine.start();
    setError("");
    setOn(true);
  }, [notify]);

  return { on, error, start, stop };
}
