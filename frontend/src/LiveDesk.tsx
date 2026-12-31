import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { request, useDesk } from "./desk";
import { Screen } from "./Screen";
import type { Item, Kind, Position, Summary } from "./types";

// --- monitors ----------------------------------------------------------------

function useLook(item: Item | null) {
  const { desk, library } = useDesk();
  const look = desk.looks[item?.kind ?? desk.last_kind];
  return { position: look.position, theme: library.themes.find((t) => t.id === look.theme) ?? library.themes[0] };
}

const place = (item: Item | null) => item
  ? item.title + (item.slides.length > 1 ? `, slide ${item.index + 1} of ${item.slides.length}` : "")
  : "Nothing";

function SlideButtons({ item, onPick }: { item: Item; onPick: (index: number) => void }) {
  const list = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { // keep the current slide in sight, without moving the page
    const box = list.current;
    const current = box?.children[item.index] as HTMLElement | undefined;
    if (!box || !current) return;
    const top = current.offsetTop - box.offsetTop;
    if (top < box.scrollTop || top + current.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTop = top - 30;
  }, [item.key, item.index]);
  if (item.slides.length < 2) return null;
  return (
    <div className="slides" ref={list} role="group" aria-label={`Slides in ${item.title}`}>
      {item.slides.map((slide, i) => {
        // A verse or section split over several slides: 9a, 9b, 9c
        const parts = item.slides.filter((s) => s.at === slide.at && s.label === slide.label);
        const part = parts.length > 1 ? "abcdefghijklmnopqrstuvwxyz"[parts.indexOf(slide)] ?? "+" : "";
        const label = item.kind === "scripture" ? slide.label.split(":").pop()! : slide.label;
        return (
          <button key={i} aria-current={i === item.index} title={slide.heading || slide.text || slide.label} onClick={() => onPick(i)}>
            {label}{part && (/\d$/.test(label) ? part : ` ${part}`)}
          </button>
        );
      })}
    </div>
  );
}

export function LiveMonitor() {
  const { desk, act } = useDesk();
  const { live, playback } = desk;
  const { theme, position } = useLook(live);
  const video = live?.kind === "video";
  return (
    <section className={live ? "monitor live on" : "monitor live"} aria-label="Live">
      <div className="bar"><h2>Live</h2><span>{place(live)}</span></div>
      <Screen slide={live ? live.slides[live.index] : null} theme={theme} position={position} playback={playback}
              loopVideo={desk.loop.on && desk.loop.scope === "item"} />
      <div className="controls">
        {video ? (
          <>
            <button onClick={() => act("pause", { value: !playback.paused })}>{playback.paused ? "Play" : "Pause"}</button>
            <button onClick={() => act("restart")}>Restart</button>
          </>
        ) : (
          <>
            <button disabled={!live && !desk.preview} onClick={() => act("previous")}>Previous <kbd>←</kbd></button>
            <button disabled={!live && !desk.preview} onClick={() => act("next")}>Next <kbd>→</kbd></button>
          </>
        )}
        <button disabled={!live} onClick={() => act("clear")}>Clear <kbd>Esc</kbd></button>
      </div>
      {live && <SlideButtons item={live} onPick={(value) => act("live_slide", { value })} />}
    </section>
  );
}

function Preview() {
  const { desk, act } = useDesk();
  const { preview } = desk;
  const { theme, position } = useLook(preview);
  return (
    <section className={preview ? "monitor preview on" : "monitor preview"} aria-label="Preview">
      <div className="bar"><h2>Preview</h2><span>{place(preview)}</span></div>
      <Screen slide={preview ? preview.slides[preview.index] : null} theme={theme} position={position} />
      <div className="controls">
        <button className="primary" disabled={!preview} onClick={() => act("show")}>Show <kbd>Enter</kbd></button>
        <button disabled={!preview} onClick={() => act("queue", { key: preview!.key })}>Add to programme</button>
      </div>
      {preview && <SlideButtons item={preview} onPick={(value) => act("preview_slide", { value })} />}
    </section>
  );
}

// --- lists ---------------------------------------------------------------------

function List({ items, empty, action }: { items: Summary[]; empty: string; action: (item: Summary, i: number) => ReactNode }) {
  const { desk, act } = useDesk();
  return (
    <ul className="items">
      {!items.length && empty && <li className="empty">{empty}</li>}
      {items.map((item, i) => (
        <li key={item.key} className={desk.live?.key === item.key ? "is-live" : undefined}>
          <button className="pick" aria-label={`Preview ${item.title}`} onClick={() => act("preview", { key: item.key })}>
            <strong>{item.title}</strong>
            <span>{item.quoted && <em title="Matched from the words, no reference was spoken">Quoted</em>} {item.text}</span>
          </button>
          <button aria-label={`Show ${item.title} now`} onClick={() => act("show", { key: item.key })}>Show</button>
          {action(item, i)}
        </li>
      ))}
    </ul>
  );
}

function AddButton({ item }: { item: Summary }) {
  const { act } = useDesk();
  return <button aria-label={`Add ${item.title} to the programme`} onClick={() => act("queue", { key: item.key })}>Add</button>;
}

function BibleTab({ input }: { input: React.RefObject<HTMLInputElement | null> }) {
  const { desk, act, notify } = useDesk();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Summary[]>([]);
  const [note, setNote] = useState("");
  const previewed = useRef(""); // the search text whose verse is in preview; Enter again shows it
  const latest = useRef(0);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const text = query.trim();
    if (!text) return;
    if (text === previewed.current) {
      previewed.current = "";
      act("show");
      return;
    }
    const number = ++latest.current;
    try {
      const found = await request("GET", `/api/search?q=${encodeURIComponent(text)}`);
      if (number !== latest.current) return; // a newer search has started
      if (found.kind === "reference") {
        setResults([]);
        setNote("");
        act("preview", { key: found.results[0].key });
        if (input.current?.value.trim() === text) previewed.current = text;
      } else {
        setResults(found.results);
        setNote(`Nothing found for “${text}”.`);
      }
    } catch (error) {
      notify((error as Error).message);
    }
  };

  return (
    <>
      <form className="search" role="search" onSubmit={submit}>
        <input ref={input} type="search" value={query} autoComplete="off" spellCheck={false} aria-label="Bible reference or words"
               placeholder="john 3:16 or words" onChange={(e) => { setQuery(e.target.value); previewed.current = ""; }} />
        <button>Find</button>
      </form>
      <div className="results"><List items={results} empty={note} action={(item) => <AddButton item={item} />} /></div>
      <div className="bar"><h2>Heard</h2><button className="quiet" onClick={() => act("clear_detections")}>Clear list</button></div>
      <div className="fill"><List items={desk.detections} empty="Verses heard in the sermon appear here." action={(item) => <AddButton item={item} />} /></div>
    </>
  );
}

function LibraryTab({ kind, input }: { kind: "song" | "deck" | "video"; input: React.RefObject<HTMLInputElement | null> }) {
  const { library } = useDesk();
  const [query, setQuery] = useState("");
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const all: (Summary & { search: string })[] = {
    song: () => library.songs.map((s) => ({ title: s.title, id: s.id, text: s.author, search: `${s.title} ${s.author} ${s.text}` })),
    deck: () => library.decks.map((d) => ({ title: d.title, id: d.id, text: `${d.slides.length} slides`, search: d.title + d.slides.map((s) => ` ${s.title} ${s.body}`).join("") })),
    video: () => library.videos.map((v) => ({ title: v.title, id: v.id, text: v.loop ? "Repeats" : "", search: v.title })),
  }[kind]().map(({ id, ...rest }) => ({ ...rest, kind, key: `${kind}:${id}` }));
  const found = all.filter((item) => words.every((w) => item.search.toLowerCase().includes(w)));
  const names = { song: "songs", deck: "slides", video: "videos" }[kind];
  const page = { song: "Songs", deck: "Slides", video: "Videos" }[kind];
  return (
    <>
      <div className="search">
        <input ref={input} type="search" value={query} autoComplete="off" aria-label={`Search ${names}`} placeholder={`Search ${names}`}
               onChange={(e) => setQuery(e.target.value)} />
      </div>
      <div className="fill">
        <List items={found} empty={all.length ? "Nothing matches." : `No ${names} yet. Add them on the ${page} page at the top.`}
              action={(item) => <AddButton item={item} />} />
      </div>
    </>
  );
}

const TABS: Record<Kind, string> = { scripture: "Bible", song: "Songs", deck: "Slides", video: "Videos" };

// --- right column ----------------------------------------------------------------

function Programme() {
  const { desk, act } = useDesk();
  const { queue, loop } = desk;
  return (
    <>
      <div className="bar"><h2>Programme</h2><button className="quiet" disabled={!queue.length} onClick={() => confirm("Remove everything from the programme?") && act("clear_queue")}>Clear all</button></div>
      <div className="fill">
        <List items={queue} empty="Line up verses, songs, slides and videos before the service." action={({ key, title }, i) => (
          <span className="order">
            <button aria-label={`Move ${title} up`} disabled={!i} onClick={() => act("move_queue", { key, value: -1 })}>↑</button>
            <button aria-label={`Move ${title} down`} disabled={i === queue.length - 1} onClick={() => act("move_queue", { key, value: 1 })}>↓</button>
            <button aria-label={`Remove ${title}`} onClick={() => act("unqueue", { key })}>✕</button>
          </span>
        )} />
      </div>
      <div className="setting">
        <div className="bar">
          <h2>Loop</h2>
          <button aria-pressed={loop.on} className="toggle" onClick={() => act("loop", { value: { on: !loop.on } })}>{loop.on ? "On" : "Off"}</button>
        </div>
        <div className="row">
          <select aria-label="What to loop" value={loop.scope} onChange={(e) => act("loop", { value: { scope: e.target.value } })}>
            <option value="item">What is live</option>
            <option value="queue">Whole programme</option>
          </select>
          <label>every <Seconds value={loop.seconds} onChange={(seconds) => act("loop", { value: { seconds } })} /> s</label>
        </div>
        {loop.on && !desk.live && <p className="soft">Show something to start it.</p>}
      </div>
    </>
  );
}

function Seconds({ value, onChange }: { value: number; onChange: (value: number) => void }) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const save = () => { if (Number(text) >= 2 && Number(text) <= 600) onChange(Number(text)); else setText(String(value)); };
  return <input type="number" min={2} max={600} value={text} onChange={(e) => setText(e.target.value)} onBlur={save}
                onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />;
}

function Looks() {
  const { desk, library, act } = useDesk();
  return (
    <div className="setting looks">
      <h2>Projector look</h2>
      {(["scripture", "song", "deck"] as Kind[]).map((kind) => (
        <div className="row" key={kind}>
          <span>{TABS[kind]}</span>
          <select aria-label={`${TABS[kind]} theme`} value={desk.looks[kind].theme} onChange={(e) => act("look", { kind, value: { theme: e.target.value } })}>
            {library.themes.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
          <select aria-label={`${TABS[kind]} position`} value={desk.looks[kind].position} onChange={(e) => act("look", { kind, value: { position: e.target.value as Position } })}>
            <option value="full">Full</option>
            <option value="upper">Upper third</option>
            <option value="lower">Lower third</option>
          </select>
        </div>
      ))}
    </div>
  );
}

function Transcript() {
  const { transcript } = useDesk();
  const box = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  useLayoutEffect(() => { if (atEnd.current) box.current!.scrollTop = box.current!.scrollHeight; }, [transcript]);
  return (
    <section className="transcript" aria-label="Transcript">
      <h2>Transcript</h2>
      <div ref={box} onScroll={(e) => { const b = e.currentTarget; atEnd.current = b.scrollHeight - b.scrollTop - b.clientHeight < 40; }}>
        {transcript.lines.map((line) => <p key={line.id}>{line.text}</p>)}
        <p className="soft interim">{transcript.interim}</p>
      </div>
    </section>
  );
}

// --- the whole page ---------------------------------------------------------------

export function LiveDesk() {
  const { desk, act } = useDesk();
  const [tab, setTab] = useState<Kind>("scripture");
  const input = useRef<HTMLInputElement>(null);
  const latest = useRef(desk);
  latest.current = desk;

  useEffect(() => {
    const keys: Record<string, string> = {
      ArrowRight: "next", PageDown: "next", ArrowLeft: "previous", PageUp: "previous", Escape: "clear", Enter: "show",
    };
    const press = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target as HTMLElement;
      if (target.matches("input, select, textarea")) {
        if (event.key === "Escape") target.blur(); // a second Esc clears the projector
        return;
      }
      if (event.key === "/") {
        event.preventDefault();
        input.current?.focus();
        input.current?.select();
      } else if (keys[event.key]) {
        if (event.key === "Enter" && target.matches("button")) return; // Enter presses the focused button
        event.preventDefault();
        if (event.repeat || (event.key === "Enter" && !latest.current.preview)) return;
        act(keys[event.key]);
      }
    };
    // After a mouse click on a setting, give the arrow keys back to Next and Previous.
    const release = ({ target }: Event) => {
      if (target instanceof HTMLSelectElement && !target.matches(":focus-visible")) target.blur();
    };
    addEventListener("keydown", press);
    addEventListener("change", release);
    return () => { removeEventListener("keydown", press); removeEventListener("change", release); };
  }, [act]);

  return (
    <main className="desk">
      <section className="find" aria-label="Find">
        <div className="choice wide" role="group" aria-label="What to find">
          {(Object.keys(TABS) as Kind[]).map((kind) => (
            <button key={kind} aria-pressed={kind === tab} onClick={() => setTab(kind)}>{TABS[kind]}</button>
          ))}
        </div>
        {tab === "scripture" ? <BibleTab input={input} /> : <LibraryTab key={tab} kind={tab} input={input} />}
      </section>
      <section className="centre" aria-label="Preview and live">
        <div className="monitors"><Preview /><LiveMonitor /></div>
        <Transcript />
      </section>
      <section className="side" aria-label="Programme and settings"><Programme /><Looks /></section>
    </main>
  );
}
