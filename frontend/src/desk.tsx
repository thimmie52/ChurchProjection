import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { connect } from "./socket";
import type { Desk, Library } from "./types";

interface DeskContext {
  desk: Desk;
  library: Library;
  transcript: { lines: { id: number; text: string }[]; interim: string };
  act: (action: string, extra?: Record<string, unknown>) => void;
  notify: (text: string) => void;
}

const Context = createContext<DeskContext | null>(null);
export const useDesk = () => useContext(Context)!;

export function DeskProvider({ children }: { children: ReactNode }) {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [library, setLibrary] = useState<Library | null>(null);
  const [transcript, setTranscript] = useState<DeskContext["transcript"]>({ lines: [], interim: "" });
  const [notice, setNotice] = useState("");
  const [online, setOnline] = useState(true);
  const send = useRef<(message: unknown) => boolean>(() => false);
  const timer = useRef(0);

  const notify = useCallback((text: string) => {
    clearTimeout(timer.current);
    setNotice(text);
    if (text) timer.current = window.setTimeout(() => setNotice(""), 7000);
  }, []);

  useEffect(() => {
    let id = 0;
    send.current = connect("/ws/operator", (message) => {
      if (message.type === "state") setDesk(message);
      if (message.type === "library") setLibrary(message);
      if (message.type === "error") notify(message.message);
      if (message.type === "transcript") {
        setTranscript(({ lines }) => message.is_final
          ? { lines: [...lines.slice(-199), { id: id++, text: message.text }], interim: "" }
          : { lines, interim: message.text });
      }
    }, setOnline);
  }, [notify]);

  const act = useCallback((action: string, extra = {}) => {
    if (!send.current({ action, ...extra })) notify("Not connected, so that did not go through.");
  }, [notify]);

  return (
    <>
      {!online && <p className="notice" role="alert">Lost connection to the server. The projector keeps its last slide. Reconnecting…</p>}
      {notice && <p className="notice" role="alert">{notice}</p>}
      {desk && library
        ? <Context.Provider value={{ desk, library, transcript, act, notify }}>{children}</Context.Provider>
        : online && <p className="loading">Connecting…</p>}
    </>
  );
}

/** Calls the server and returns its answer, or throws an Error with a readable message. */
export async function request(method: string, url: string, body?: BodyInit) {
  let response: Response;
  try {
    response = await fetch(url, { method, body });
  } catch {
    throw new Error("The server did not answer. Check that it is running.");
  }
  if (!response.ok) {
    const answer = await response.json().catch(() => null);
    throw new Error(answer?.detail || `The server refused (${response.status}).`);
  }
  return response.json();
}

/** Uploads files one by one. Returns the stored names; problems are reported through notify. */
export async function uploadFiles(folder: string, files: File[], notify: (text: string) => void) {
  const stored: { name: string; title: string }[] = [];
  const problems: string[] = [];
  for (const file of files) {
    try {
      const { name } = await request("POST", `/api/media/${folder}`, file);
      stored.push({ name, title: file.name.replace(/\.[^.]+$/, "") });
    } catch (error) {
      problems.push(`${file.name}: ${(error as Error).message}.`);
    }
  }
  if (problems.length) notify(problems.join(" "));
  return stored;
}

export function UploadButton({ folder, accept, label, multiple, onDone }: {
  folder: string; accept: string; label: string; multiple?: boolean; onDone: (files: { name: string; title: string }[]) => void;
}) {
  const { notify } = useDesk();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <button type="button" disabled={busy} onClick={() => input.current!.click()}>{busy ? "Uploading…" : label}</button>
      <input ref={input} type="file" accept={accept} multiple={multiple} hidden onChange={async (e) => {
        const files = [...e.target.files!];
        e.target.value = "";
        setBusy(true);
        const stored = await uploadFiles(folder, files, notify);
        setBusy(false);
        if (stored.length) onDone(stored);
      }} />
    </>
  );
}
