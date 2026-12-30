"""Offline Bible lookup from an OSIS XML file (KJV)."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

XML_PATH = Path(__file__).parent / "eng-kjv.osis.xml"

# Order matches the OSIS book codes below
NAMES = """Genesis,Exodus,Leviticus,Numbers,Deuteronomy,Joshua,Judges,Ruth,1 Samuel,2 Samuel,1 Kings,2 Kings,
1 Chronicles,2 Chronicles,Ezra,Nehemiah,Esther,Job,Psalms,Proverbs,Ecclesiastes,Song of Solomon,Isaiah,Jeremiah,
Lamentations,Ezekiel,Daniel,Hosea,Joel,Amos,Obadiah,Jonah,Micah,Nahum,Habakkuk,Zephaniah,Haggai,Zechariah,Malachi,
Matthew,Mark,Luke,John,Acts,Romans,1 Corinthians,2 Corinthians,Galatians,Ephesians,Philippians,Colossians,
1 Thessalonians,2 Thessalonians,1 Timothy,2 Timothy,Titus,Philemon,Hebrews,James,1 Peter,2 Peter,1 John,2 John,
3 John,Jude,Revelation"""
CODES = """Gen Exod Lev Num Deut Josh Judg Ruth 1Sam 2Sam 1Kgs 2Kgs 1Chr 2Chr Ezra Neh Esth Job Ps Prov Eccl Song
Isa Jer Lam Ezek Dan Hos Joel Amos Obad Jonah Mic Nah Hab Zeph Hag Zech Mal Matt Mark Luke John Acts Rom 1Cor 2Cor
Gal Eph Phil Col 1Thess 2Thess 1Tim 2Tim Titus Phlm Heb Jas 1Pet 2Pet 1John 2John 3John Jude Rev"""

BOOKS = {n.strip().lower(): c for n, c in zip(NAMES.split(","), CODES.split())}
DISPLAY = {c: n.strip() for n, c in zip(NAMES.split(","), CODES.split())}
BOOKS.update({"psalm": "Ps", "songs of solomon": "Song", "song of songs": "Song", "canticles": "Song",
              "revelations": "Rev", "act": "Acts", "proverb": "Prov", "philippian": "Phil"})
ORDINALS = {"1": ("first", "1st", "one", "i"), "2": ("second", "2nd", "two", "ii"), "3": ("third", "3rd", "three", "iii")}
for _name, _code in list(BOOKS.items()):
    if _name[0] in ORDINALS:  # "1 john" -> "first john", "1st john", "i john"...
        for _word in ORDINALS[_name[0]]:
            BOOKS[_word + _name[1:]] = _code
DISPLAY["Ps"] = "Psalm"


def _load(path):
    verses, current = {}, None

    def walk(el):
        nonlocal current
        tag = el.tag.split("}")[-1]
        if tag == "verse":
            if el.get("sID"):
                current = el.get("osisID")
                verses[current] = []
            elif el.get("eID"):
                current = None
        if tag not in ("note", "title"):  # skip footnotes and headings
            if current and el.text:
                verses[current].append(el.text)
            for child in el:
                walk(child)
        if current and el.tail:
            verses[current].append(el.tail)

    walk(ET.parse(path).getroot())
    return {k: re.sub(r"\s+", " ", "".join(v)).strip() for k, v in verses.items()}


VERSES = _load(XML_PATH)

LAST_VERSE = {}  # (code, chapter) -> number of the last verse
for _key in VERSES:
    _c, _ch, _v = _key.split(".")
    LAST_VERSE[_c, int(_ch)] = max(int(_v), LAST_VERSE.get((_c, int(_ch)), 0))


def find_book(name) -> str | None:
    """Any accepted spelling of a book name -> OSIS code."""
    return BOOKS.get(" ".join(str(name).lower().replace(".", " ").split()))


def get_verse(ref: dict) -> dict | None:
    """Takes {'book','chapter','verse_start','verse_end'}; returns None if not found."""
    try:
        code = BOOKS[" ".join(str(ref["book"]).lower().replace(".", " ").split())]
        chapter = int(ref["chapter"])
        start = ref.get("verse_start")
        end = ref.get("verse_end")
        whole = start in (None, "", "None")
        start = 1 if whole else int(start)
        if end in (None, "", "None"):
            end = 200 if whole else start  # no verse given = whole chapter
        end = min(int(end), 200)  # no chapter is longer than Psalm 119
    except (KeyError, ValueError, TypeError):
        return None

    found = [(n, VERSES[k]) for n in range(start, end + 1)
             if (k := f"{code}.{chapter}.{n}") in VERSES]
    if not found:
        return None

    label = f"{DISPLAY[code]} {chapter}"
    if not whole:
        label += f":{found[0][0]}"
        if len(found) > 1:
            label += f"-{found[-1][0]}"
    return {
        "reference": label,
        "translation": "KJV",
        "verses": [{"verse": n, "text": t} for n, t in found],
    }


if __name__ == "__main__":
    print(get_verse({"book": "Deuteronomy", "chapter": "9", "verse_start": "18", "verse_end": None}))
