# ChurchProjection
This project is mainly to use automated systems to recognize and then display bible verses that are seamlessly extracted from a live sermon

## Run it
```bash
pip install -r requirements.txt
uvicorn main:app
```

- **Operator:** http://localhost:8000/operator (use Chrome or Edge)
- **Projector:** http://localhost:8000/display, or click "Open projector", drag the window to the projector and press F

Nothing here costs money by default: verses are detected on this computer, and the KJV text is in the repo.

## The operator page
- **Live:** find a verse, song, slide set or video, preview it, then show it. Build the service order in "Programme".
- **Songs:** paste lyrics with headings like `[Verse 1]` and `[Chorus]`. A heading with nothing under it repeats that section.
- **Slides:** headings, text and images. For a PowerPoint, export it as pictures and use "Add images as slides".
- **Videos:** MP4 or WebM. Sound plays from the computer showing the projector window. Click that window once so the
  browser allows sound.
- **Themes:** fonts, colours, and image or looping video backgrounds. Bible, songs and slides can each use their own.

**Loop** (off by default) moves through what is live, or the whole programme, and starts again at the end. Videos play to
their end first.

"Upper third" and "Lower third" put the text in a strip, and split long verses and songs into parts so it stays large. For
video in OBS, use the green screen theme and key out the green.

| Key on the Live page | Does |
|---|---|
| `/` | Go to search |
| `Enter` in Bible search | Preview the verse; press again to show it |
| `Enter` | Show the preview on the projector |
| `→` `←` or Page Down / Page Up | Next / previous slide. Bible passages carry on into the next verse |
| `Esc` | Clear the projector (in a text box: leave the box first) |

In **Manual**, heard verses wait in the "Heard" list. In **Auto**, a reference with a clear chapter and verse goes
straight to the projector, and each verse stays up for at least 6 seconds.

## vMix or OBS
vMix loads the page `/overlay`. It shows the same as the projector, but the **Transparent** theme really is transparent, so
text sits over a camera or video.

1. Start the app so other computers can see it: `uvicorn main:app --host 0.0.0.0`. If Windows asks, allow Python on
   **private** networks.
2. Find this computer's address with `ipconfig` (the IPv4 address, for example 192.168.1.20).
3. In vMix: Add Input, Web Browser, `http://192.168.1.20:8000/overlay`, 1920 x 1080. Put it on an Overlay channel.
4. On the operator page, set Songs or Bible to the **Transparent** theme and **Lower third**.

A normal projector window (`/display`) shows the Transparent theme on black.

Other computers can only view. The operator page works on the computer running the app, unless `ALLOW_REMOTE_OPERATOR=1` is
set. There is no password, so only set that on a private network.

## Where things are saved
Songs, slides, videos, themes and the programme are in the `data` folder, and backgrounds are in `backgrounds`, on the
computer running the server. Neither is committed to git, so **back them up yourself** by copying both folders.

## Quoted verses
When scripture is quoted without its reference, the verse is suggested in "Heard" with a "Quoted" label. Suggestions never
go to the projector by themselves, even in Auto. Matching uses the KJV text, so quotes from very different translations
may be missed. If wrong verses are suggested too often, raise `MIN_WEIGHT` in `quotes.py`; if quotes are missed, lower it.

## Listening
- **Chrome** speech recognition needs internet. It is set to Nigerian English (`en-NG`).
- **Whisper** runs offline on the computer running the server, using its microphone. The first use downloads the model,
  so start it once while online.

If a book name keeps being misheard, add what the transcript shows to `MISHEARD` in `detector.py`.

## Optional settings (`.env`)
| Setting | Default | Meaning |
|---|---|---|
| `USE_GEMINI` | off | `1` sends phrases the local detector could not read to Gemini. Can cost money if billing is enabled |
| `GEMINI_API_KEY` | | Needed when `USE_GEMINI=1` |
| `GEMINI_DAILY_LIMIT` | `20` | Most Gemini requests per day, counted since the server started |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | |
| `ALLOW_REMOTE_OPERATOR` | off | `1` lets other computers on the network control the projector |
| `WHISPER_MODEL` | `base.en` | Larger models are more accurate and slower |

## Changing the front end
The pages are React, in `frontend/`. The built files in `static/` are committed, so running the app needs only Python.
To change them you need Node.js:
```bash
cd frontend
npm install
npm run dev
```
Keep `uvicorn main:app` running too, and open http://localhost:5173/operator.html. When done, run `npm run build` and commit
`static/` with your changes.

## Tests
```bash
python -m unittest discover tests
```
