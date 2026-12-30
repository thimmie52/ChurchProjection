"""Finding Bible passages and cutting them into slides."""
import math
import re

from bible import BOOKS, DISPLAY, LAST_VERSE, VERSES, find_book, get_verse
from detector import Detector

SLIDE_CHARS = 260         # verses are grouped onto a slide up to this length
THIRD_CHARS = 150         # the same for the upper and lower third, where long verses are also split

ABBREVIATIONS = {
    "jn": "John", "jhn": "John", "mt": "Matt", "mk": "Mark", "mrk": "Mark", "lk": "Luke", "gn": "Gen", "ex": "Exod",
    "dt": "Deut", "jdg": "Judg", "pr": "Prov", "is": "Isa", "php": "Phil", "phm": "Phlm", "jm": "Jas", "rm": "Rom",
    "sos": "Song", "1 sm": "1Sam", "2 sm": "2Sam", "1 jn": "1John", "2 jn": "2John", "3 jn": "3John",
}
TYPED = re.compile(r"((?:[123]\s*)?[a-z][a-z .]*?)\.?\s*(\d+)(?:\s*[:.,v ]\s*(\d+)(?:\s*[-–—]\s*(\d+))?)?")


def _plain(text):
    return " ".join(re.findall(r"[a-z]+", text.lower().replace("'", "").replace("’", "")))


SEARCH_TEXT = [(key, f" {_plain(text)} ") for key, text in VERSES.items() if key.split(".")[0] in DISPLAY]


def _typed_book(name):
    name = " ".join(re.sub(r"^([123])\s*", r"\1 ", name.replace(".", " ")).split())
    if code := find_book(name) or ABBREVIATIONS.get(name):
        return code
    compact = name.replace(" ", "")
    for code in DISPLAY:
        if code.lower() == compact:
            return code
    return next((c for n, c in BOOKS.items() if n.startswith(name)), None)


def parse_reference(text: str) -> dict | None:
    """Typed references: "john 3:16", "1cor 13 4-7", "ps 23", or written the way they are spoken."""
    text = " ".join(text.lower().split())
    if (m := TYPED.fullmatch(text)) and (code := _typed_book(m[1])):
        chapter, start, end = (int(n) if n else None for n in m.groups()[1:])
        if start is None and (code, 2) not in LAST_VERSE and chapter > 1:
            chapter, start = 1, chapter  # "jude 3"
        if (code, chapter) in LAST_VERSE:
            return {"book": DISPLAY[code], "chapter": chapter, "verse_start": start, "verse_end": end}
    if code := find_book(text):
        return {"book": DISPLAY[code], "chapter": 1}
    refs = Detector().detect(text)
    return refs[0] if refs else None


def _split(verse: dict, limit: int) -> list[dict]:
    """Cut a long verse into parts of similar length, after punctuation where possible."""
    text, parts = verse["text"], []
    for left in range(math.ceil(len(text) / limit), 1, -1):
        target = len(text) / left
        cuts = [m.end() for m in re.finditer(r"\s", text)]
        cut = min(cuts, key=lambda c: abs(c - target) + (0 if text[c - 2] in ",;:.?!" else 30))
        parts.append(text[:cut].strip())
        text = text[cut:]
    return [{**verse, "text": part} for part in [*parts, text]]


def build_passage(ref: dict, third: bool = False) -> dict | None:
    """Look up a reference and cut it into slides."""
    scripture = get_verse(ref)
    if not scripture:
        return None
    code, chapter = find_book(ref["book"]), int(ref["chapter"])
    slides, size, limit = [], 0, THIRD_CHARS if third else SLIDE_CHARS
    verses = scripture["verses"]
    if third:
        verses = [part for verse in verses for part in _split(verse, limit)]
    for verse in verses:
        if not slides or size + len(verse["text"]) > limit:
            slides.append({"verses": []})
            size = 0
        slides[-1]["verses"].append(verse)
        size += len(verse["text"])
    for slide in slides:
        first, last = slide["verses"][0]["verse"], slide["verses"][-1]["verse"]
        slide["at"] = first
        slide["label"] = f"{DISPLAY[code]} {chapter}:{first}" + (f"-{last}" if last != first else "")
        slide["footer"] = f"{slide['label']} ({scripture['translation']})"
    return {"key": f"scripture:{scripture['reference']}", "kind": "scripture", "title": scripture["reference"],
            "text": scripture["verses"][0]["text"], "translation": scripture["translation"], "code": code,
            "chapter": chapter, "slides": slides, "index": 0, "third": third}


def neighbour(passage: dict, step: int) -> dict | None:
    """The verse just after (or before) a passage, crossing into the next chapter if needed."""
    code, chapter = passage["code"], passage["chapter"]
    if step > 0:
        verse = passage["slides"][-1]["verses"][-1]["verse"] + 1
        if verse > LAST_VERSE[code, chapter]:
            chapter, verse = chapter + 1, 1
    else:
        verse = passage["slides"][0]["verses"][0]["verse"] - 1
        if verse < 1:
            chapter -= 1
            verse = LAST_VERSE.get((code, chapter), 0)
    return build_passage({"book": DISPLAY[code], "chapter": chapter, "verse_start": verse})


def search(query: str, limit: int = 25) -> dict:
    """A reference if the query is one, otherwise verses containing those words in that order."""
    if (ref := parse_reference(query)) and (passage := build_passage(ref)):
        return {"kind": "reference", "results": [summary(passage)]}
    words, results = _plain(query), []
    if len(words) >= 3:
        for key, text in SEARCH_TEXT:
            if f" {words}" in text:
                code, chapter, verse = key.split(".")
                title = f"{DISPLAY[code]} {chapter}:{verse}"
                results.append({"key": f"scripture:{title}", "kind": "scripture", "title": title, "text": VERSES[key]})
                if len(results) == limit:
                    break
    return {"kind": "text", "results": results}


def summary(item: dict) -> dict:
    """The short form of anything that can be shown, for lists."""
    return {name: item[name] for name in ("key", "kind", "title", "text")}
