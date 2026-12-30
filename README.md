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

## Operator keys
| Key | Does |
|---|---|
| `/` | Go to search |
| `Enter` in search | Preview the verse; press again to show it |
| `Enter` | Show the preview on the projector |
| `→` `←` or Page Down / Page Up | Next / previous slide, then next / previous verse |
| `Esc` | Clear the projector (in a text box: leave the box first) |

In **Manual**, heard verses wait in the "Heard" list. In **Auto**, a reference with a clear chapter and verse goes
straight to the projector, and each verse stays up for at least 6 seconds.

## Upper and lower third
"Verse position" moves verses into a strip at the top or bottom, leaving the rest of the screen clear. Long verses are
split into parts there, so the text stays large; Next goes through them. With an image, "Darken image" only darkens the
strip. For video in OBS, choose the green screen colour and key out the green.

## Background images
Under "Projector look", click **Add image** (JPG, PNG or WebP, up to 20 MB), then pick it. "Darken image" keeps verses
readable over bright photos. The image stays up when the verse is cleared. Images are kept in the `backgrounds` folder on
the computer running the server and are not committed to git.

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
| `WHISPER_MODEL` | `base.en` | Larger models are more accurate and slower |

## Tests
```bash
python -m unittest discover tests
```
