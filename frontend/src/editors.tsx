import { useEffect, useMemo, useState, type ReactNode } from "react";
import { request, UploadButton, useDesk } from "./desk";
import { FONTS, Screen } from "./Screen";
import { isVideo, type Deck, type Kind, type Library, type Slide, type Song, type Theme, type Video } from "./types";

const IMAGES = "image/jpeg,image/png,image/webp";
const VIDEOS = "video/mp4,video/webm";
type EditorProps = { setDirty: (dirty: boolean) => void };

// --- shared: a list on the left, a form with Save and Delete on the right -----------

function useEditor<K extends keyof Library>(kind: K, blank: Omit<Library[K][number], "id">, setDirty: (dirty: boolean) => void) {
  type Row = Library[K][number];
  type Draft = Omit<Row, "id">;
  const { library, notify } = useDesk();
  const rows = library[kind] as Row[];
  const [id, setId] = useState<string | null>(null); // null: a new one
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);
  const dirty = draft !== null && JSON.stringify(draft) !== saved;
  useEffect(() => { setDirty(dirty); return () => setDirty(false); }, [dirty]);

  const load = (nextId: string | null, next: Draft | null) => { setId(nextId); setDraft(next); setSaved(JSON.stringify(next)); };
  const leave = () => !dirty || confirm("Leave without saving your changes?");
  const open = (row: Row) => { if (leave()) { const { id: rowId, ...rest } = row; load(rowId, rest); } };
  const create = (start: Partial<Draft> = {}) => { if (leave()) { load(null, { ...blank, ...start } as Draft); if (Object.keys(start).length) setSaved(""); } };
  const save = async () => {
    if (!draft) return;
    setBusy(true);
    try {
      const answer = await request(id ? "PUT" : "POST", `/api/library/${kind}${id ? `/${id}` : ""}`, JSON.stringify(draft));
      setId(answer.id);
      setSaved(JSON.stringify(draft));
    } catch (error) {
      notify((error as Error).message);
    }
    setBusy(false);
  };
  const remove = async () => {
    if (!draft || !confirm(`Delete “${draft.title}”? This cannot be undone.`)) return;
    try {
      if (id) await request("DELETE", `/api/library/${kind}/${id}`);
      load(null, null);
    } catch (error) {
      notify((error as Error).message);
    }
  };
  const change = (part: Partial<Draft>) => setDraft((d) => d && { ...d, ...part });
  return { rows, id, draft, change, dirty, busy, open, create, save, remove };
}

function EditorPage({ editor, name, empty, add, tag, children, extra }: {
  editor: { rows: { id: string; title: string }[]; id: string | null; draft: { title: string } | null; dirty: boolean; busy: boolean;
            open: (row: any) => void; save: () => void; remove: () => void; change: (part: any) => void };
  name: string; empty: string; add: ReactNode; tag?: (id: string) => string; children: ReactNode; extra?: ReactNode;
}) {
  const [query, setQuery] = useState("");
  const { draft } = editor;
  const rows = editor.rows.filter((r) => r.title.toLowerCase().includes(query.toLowerCase()));
  return (
    <>
      <section className="find" aria-label={`All ${name}s`}>
        <div className="row">{add}</div>
        {editor.rows.length > 8 && <input type="search" value={query} aria-label={`Search ${name}s`} placeholder="Search" onChange={(e) => setQuery(e.target.value)} />}
        <ul className="items fill">
          {!editor.rows.length && <li className="empty">{empty}</li>}
          {rows.map((row) => (
            <li key={row.id} className={row.id === editor.id ? "is-open" : undefined}>
              <button className="pick" onClick={() => editor.open(row)}><strong>{row.title}</strong>{tag?.(row.id) && <span>{tag(row.id)}</span>}</button>
            </li>
          ))}
        </ul>
      </section>
      <section className="editor" aria-label={`Edit ${name}`}>
        {!draft ? <p className="empty">Choose a {name} on the left, or add one.</p> : (
          <>
            <form className="top" onSubmit={(e) => { e.preventDefault(); editor.save(); }}>
              <label>Name<input value={draft.title} required maxLength={200} onChange={(e) => editor.change({ title: e.target.value })} /></label>
              {extra}
              <button className="primary save" disabled={!editor.dirty || editor.busy || !draft.title.trim()}>{editor.dirty ? "Save" : "Saved"}</button>
              <button type="button" onClick={editor.remove}>Delete</button>
            </form>
            {children}
          </>
        )}
      </section>
    </>
  );
}

function AddToProgramme({ kind, id, dirty }: { kind: Kind; id: string | null; dirty: boolean }) {
  const { act, desk } = useDesk();
  const key = `${kind}:${id}`;
  const added = desk.queue.some((q) => q.key === key);
  return <button type="button" disabled={!id || dirty || added} title={dirty || !id ? "Save first" : undefined} onClick={() => act("queue", { key })}>{added ? "In programme" : "Add to programme"}</button>;
}

function useTheme(kind: Kind) {
  const { desk, library } = useDesk();
  return library.themes.find((t) => t.id === desk.looks[kind].theme) ?? library.themes[0];
}

// --- songs ---------------------------------------------------------------------------

export function SongEditor({ setDirty }: EditorProps) {
  const editor = useEditor("songs", { title: "", author: "", text: "" }, setDirty);
  const draft = editor.draft as Omit<Song, "id"> | null;
  return (
    <EditorPage editor={editor} name="song" empty="No songs yet." add={<button onClick={() => editor.create()}>New song</button>}
                extra={<><label>Author<input value={draft?.author ?? ""} maxLength={200} onChange={(e) => editor.change({ author: e.target.value })} /></label>
                         <AddToProgramme kind="song" id={editor.id} dirty={editor.dirty} /></>}>
      {draft && (
        <label className="lyrics">Lyrics
          <textarea value={draft.text} spellCheck={false} onChange={(e) => editor.change({ text: e.target.value })}
                    placeholder={"[Verse 1]\nFirst line\nSecond line\n\n[Chorus]\nFirst line\n\n[Verse 2]\nFirst line\n\n[Chorus]"} />
          <span className="soft">Put each section under a heading like [Verse 1] or [Chorus]. A heading with nothing under it repeats that section. Long sections are split into slides of up to 4 lines.</span>
        </label>
      )}
    </EditorPage>
  );
}

// --- slides ----------------------------------------------------------------------------

export function DeckEditor({ setDirty }: EditorProps) {
  const editor = useEditor("decks", { title: "", slides: [{ title: "", body: "", image: "" }] }, setDirty);
  const theme = useTheme("deck");
  const { desk } = useDesk();
  const draft = editor.draft as Omit<Deck, "id"> | null;
  const slides = draft?.slides ?? [];
  const setSlides = (next: Deck["slides"]) => editor.change({ slides: next });
  const edit = (i: number, part: Partial<Deck["slides"][number]>) => setSlides(slides.map((s, n) => (n === i ? { ...s, ...part } : s)));
  const move = (i: number, by: number) => { const next = [...slides]; [next[i], next[i + by]] = [next[i + by], next[i]]; setSlides(next); };
  return (
    <EditorPage editor={editor} name="slide set" empty="No slides yet." add={<button onClick={() => editor.create()}>New slides</button>}
                extra={<AddToProgramme kind="deck" id={editor.id} dirty={editor.dirty} />}>
      <ol className="deck">
        {slides.map((slide, i) => {
          const shown: Slide = { at: i, label: "", footer: "", heading: slide.title, text: slide.body, image: slide.image };
          return (
            <li key={i}>
              <Screen slide={shown} theme={theme} position={desk.looks.deck.position} />
              <div className="fields">
                <input value={slide.title} aria-label={`Slide ${i + 1} heading`} placeholder="Heading" maxLength={300} onChange={(e) => edit(i, { title: e.target.value })} />
                <textarea value={slide.body} aria-label={`Slide ${i + 1} text`} placeholder="Text" rows={3} onChange={(e) => edit(i, { body: e.target.value })} />
                <div className="row">
                  {slide.image
                    ? <button onClick={() => edit(i, { image: "" })}>Remove image</button>
                    : <UploadButton folder="slides" accept={IMAGES} label="Add image" onDone={([file]) => edit(i, { image: file.name })} />}
                  <button aria-label={`Move slide ${i + 1} up`} disabled={!i} onClick={() => move(i, -1)}>↑</button>
                  <button aria-label={`Move slide ${i + 1} down`} disabled={i === slides.length - 1} onClick={() => move(i, 1)}>↓</button>
                  <button aria-label={`Delete slide ${i + 1}`} onClick={() => setSlides(slides.filter((_, n) => n !== i))}>Delete</button>
                </div>
              </div>
            </li>
          );
        })}
      </ol>
      <div className="row">
        <button onClick={() => setSlides([...slides, { title: "", body: "", image: "" }])}>Add slide</button>
        <UploadButton folder="slides" accept={IMAGES} label="Add images as slides" multiple onDone={(files) => {
          const kept = slides.filter((s) => s.title || s.body || s.image);
          setSlides([...kept, ...files.map((f) => ({ title: "", body: "", image: f.name }))]);
        }} />
      </div>
      <p className="soft">To use a PowerPoint, export it as PNG or JPG pictures and add them here.</p>
    </EditorPage>
  );
}

// --- videos ------------------------------------------------------------------------------

export function VideoEditor({ setDirty }: EditorProps) {
  const editor = useEditor("videos", { title: "", file: "", loop: false }, setDirty);
  const { notify } = useDesk();
  const draft = editor.draft as Omit<Video, "id"> | null;
  const add = async (files: { name: string; title: string }[]) => {
    try {
      for (const file of files) await request("POST", "/api/library/videos", JSON.stringify({ title: file.title.slice(0, 200), file: file.name }));
    } catch (error) {
      notify((error as Error).message);
    }
  };
  return (
    <EditorPage editor={editor} name="video" empty="No videos yet." add={<UploadButton folder="videos" accept={VIDEOS} label="Add videos" multiple onDone={add} />}
                extra={<><label className="check"><input type="checkbox" checked={draft?.loop ?? false} onChange={(e) => editor.change({ loop: e.target.checked })} /> Repeat</label>
                         <AddToProgramme kind="video" id={editor.id} dirty={editor.dirty} /></>}>
      {draft && <video key={draft.file} className="player" src={`/media/videos/${draft.file}`} controls />}
      <p className="soft">MP4 or WebM. Sound plays from the computer that shows the projector window.</p>
    </EditorPage>
  );
}

// --- themes --------------------------------------------------------------------------------

const NEW_THEME: Omit<Theme, "id"> = {
  title: "", background: "#10243f", ink: "#ffffff", accent: "#f3d27c", strip: "", transparent: false, media: "", dim: 45, font: "serif", size: 100,
  align: "center", bold: false, uppercase: false, shadow: true, numbers: true,
};
const SAMPLES: Record<string, Slide> = {
  scripture: { at: 1, label: "", footer: "Psalm 23:1-2 (KJV)", verses: [
    { verse: 1, text: "The LORD is my shepherd; I shall not want." },
    { verse: 2, text: "He maketh me to lie down in green pastures: he leadeth me beside the still waters." }] },
  song: { at: 1, label: "", footer: "Amazing Grace · John Newton", text: "Amazing grace! how sweet the sound,\nThat saved a wretch like me!\nI once was lost, but now am found,\nWas blind, but now I see." },
  deck: { at: 1, label: "", footer: "", heading: "Welcome", text: "Prayer meeting on Wednesday at 6 pm\nYouth choir practice on Saturday" },
};

export function ThemeEditor({ setDirty }: EditorProps) {
  const { desk, act, notify } = useDesk();
  const editor = useEditor("themes", NEW_THEME, setDirty);
  const draft = editor.draft as Omit<Theme, "id"> | null;
  const [sample, setSample] = useState("scripture");
  const [position, setPosition] = useState<"full" | "upper" | "lower">("full");
  const change = (part: Partial<Theme>) => editor.change(part);
  const names: Partial<Record<Kind, string>> = { scripture: "Bible", song: "Songs", deck: "Slides" };
  const used = (id: string) => (Object.keys(names) as Kind[]).filter((k) => desk.looks[k].theme === id).map((k) => names[k]).join(", ");
  const theme = useMemo(() => draft, [JSON.stringify(draft)]);

  const colour = (label: string, name: "background" | "ink" | "accent" | "strip") => (
    <label className="colour"><input type="color" value={draft![name] || "#111111"} onChange={(e) => change({ [name]: e.target.value })} />{label}</label>
  );
  const check = (label: string, name: "bold" | "uppercase" | "shadow" | "numbers" | "transparent") => (
    <label className="check"><input type="checkbox" checked={draft![name]} onChange={(e) => change({ [name]: e.target.checked })} />{label}</label>
  );

  return (
    <EditorPage editor={editor} name="theme" empty="" tag={(id) => used(id) && `Used for ${used(id)}`}
                add={<><button onClick={() => editor.create()}>New theme</button>
                       <button disabled={!draft} onClick={() => editor.create({ ...draft!, title: `${draft!.title} copy` })}>Duplicate</button></>}>
      {draft && theme && (
        <div className="theme">
          <div className="sample">
            <Screen slide={SAMPLES[sample]} theme={theme} position={position} />
            <div className="row">
              <select aria-label="Sample text" value={sample} onChange={(e) => setSample(e.target.value)}>
                <option value="scripture">Bible sample</option><option value="song">Song sample</option><option value="deck">Slide sample</option>
              </select>
              <select aria-label="Sample position" value={position} onChange={(e) => setPosition(e.target.value as typeof position)}>
                <option value="full">Full</option><option value="upper">Upper third</option><option value="lower">Lower third</option>
              </select>
            </div>
            <div className="row">
              {(["scripture", "song", "deck"] as const).map((kind) => (
                <button key={kind} disabled={!editor.id || editor.dirty || desk.looks[kind].theme === editor.id} title={editor.dirty ? "Save first" : undefined}
                        onClick={() => act("look", { kind, value: { theme: editor.id } })}>
                  {desk.looks[kind].theme === editor.id ? `Used for ${names[kind]}` : `Use for ${names[kind]}`}
                </button>
              ))}
            </div>
          </div>
          <div className="options">
            <fieldset>
              <legend>Text</legend>
              <label>Font<select value={draft.font} onChange={(e) => change({ font: e.target.value as Theme["font"] })}>
                {Object.entries(FONTS).map(([key, [label]]) => <option key={key} value={key}>{label}</option>)}
              </select></label>
              <label>Align<select value={draft.align} onChange={(e) => change({ align: e.target.value as Theme["align"] })}>
                <option value="left">Left</option><option value="center">Centre</option><option value="right">Right</option>
              </select></label>
              <label>Largest text size<input type="range" min={50} max={150} step={5} value={draft.size} onChange={(e) => change({ size: Number(e.target.value) })} /></label>
              <div className="row">{check("Bold", "bold")}{check("Capitals", "uppercase")}{check("Shadow", "shadow")}{check("Verse numbers", "numbers")}</div>
              <div className="row">{colour("Text", "ink")}{colour("Reference and headings", "accent")}</div>
            </fieldset>
            <fieldset>
              <legend>Background</legend>
              <div className="row">
                {check("Transparent, for vMix or OBS", "transparent")}
                {!draft.transparent && colour("Colour", "background")}
                <label className="check"><input type="checkbox" checked={Boolean(draft.strip)} onChange={(e) => change({ strip: e.target.checked ? "#111111" : "" })} />Strip in thirds</label>
                {draft.strip && colour("Strip", "strip")}
              </div>
              {!draft.transparent && <><div className="bar"><span>Image or looping video</span>
                <UploadButton folder="backgrounds" accept={`${IMAGES},${VIDEOS}`} label="Add file" multiple onDone={(files) => change({ media: files[0].name })} /></div>
              <div className="backgrounds">
                <button aria-pressed={!draft.media} onClick={() => change({ media: "" })}>None</button>
                {desk.backgrounds.map((file, i) => (
                  <button key={file} aria-label={`Background ${i + 1}${isVideo(file) ? ", video" : ""}`} aria-pressed={draft.media === file} onClick={() => change({ media: file })}>
                    {isVideo(file) ? <><video src={`/media/backgrounds/${file}#t=0.5`} muted preload="metadata" /><span>Video</span></> : <img src={`/media/backgrounds/${file}`} alt="" loading="lazy" />}
                  </button>
                ))}
              </div></>}
              {(draft.media || draft.transparent) && <label>Darken behind text<input type="range" min={0} max={85} step={5} value={draft.dim} onChange={(e) => change({ dim: Number(e.target.value) })} /></label>}
              {draft.media && !draft.transparent && <>
                <button className="quiet" onClick={async () => {
                  if (!confirm("Delete this file from the app? Themes that use it go back to their colour.")) return;
                  try {
                    await request("DELETE", `/api/media/backgrounds/${draft.media}`);
                    change({ media: "" });
                  } catch (error) {
                    notify((error as Error).message);
                  }
                }}>Delete this file</button>
              </>}
            </fieldset>
          </div>
        </div>
      )}
    </EditorPage>
  );
}
