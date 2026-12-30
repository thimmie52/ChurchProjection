"""Finds spoken Bible references in transcript text, locally and for free.

Text is rewritten so books become "@Code" and spoken numbers become digits
("first corinthians thirteen" -> "@1Cor 13"), then matched with a few patterns.
The detector remembers the current passage, so "John chapter three ... verse
sixteen" works even when the speaker pauses between the two parts.
"""
import re
import time

from bible import BOOKS, DISPLAY, LAST_VERSE

BOOK_ONLY_SECONDS = 20     # "John" ... "chapter three"
CARRY_SECONDS = 10         # "John chapter" ... "three"
CONTEXT_SECONDS = 10 * 60  # "James 4" ... "verse ten"

# What speech recognition tends to write for a book name. Add new ones here.
# They only count when a chapter or verse number goes with them.
MISHEARD = {
    "the taronomy": "Deut", "taronomy": "Deut", "deuteronomy's": "Deut", "efficient": "Eph", "efficients": "Eph",
    "revolution": "Rev", "second convention": "2Cor", "first convention": "1Cor", "abba cook": "Hab", "abaco": "Hab",
    "abaku": "Hab", "habakuk": "Hab", "colossian": "Col", "galatian": "Gal", "ephesian": "Eph", "roman": "Rom",
    "hebrew": "Heb", "filipians": "Phil", "philipians": "Phil", "palms": "Ps", "psalter": "Ps",
}

UNITS = {w: n for n, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split(), 1)}
TENS = {w: n * 10 for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
TENS["fourty"] = 40

PHRASES = {tuple(k.split()): v for k, v in {**MISHEARD, **BOOKS}.items() if v in DISPLAY}
LONGEST = max(map(len, PHRASES))

_VERSE = (r"(?:(?P<vkey>(?: (?:and|from|reading|the|beginning|starting|with|at|in)){0,3} (?:verses?|vs|v)(?: from)?| :)?"
          r" (?P<v>\d+))")
_END = r"(?: (?:to|through|thru|till|until|-)(?: verses?)? (?P<e>\d+)| and(?: verse)? (?P<e2>\d+))?"
_OF = r" (?:of|in|from)(?: (?:the|book|gospel|letter|epistle|of|to|according|saint|st)){0,5}"
PATTERNS = [re.compile(r"(?<!\S)" + p + r"(?!\S)") for p in (
    rf"chapter (?P<c>\d+){_OF} @(?P<b>\w+)(?:{_VERSE}{_END})?",
    rf"verses? (?P<v>\d+){_END}{_OF} @(?P<b>\w+)(?: chapter)? (?P<c>\d+)",
    rf"@(?P<b>\w+)(?: (?:chapters?|gospel|the|and|from|in)){{0,3}} (?P<c>\d+)(?:{_VERSE}{_END})?",
    rf"chapter (?P<c>\d+)(?:{_VERSE}{_END})?",
    rf"(?:verses?|vs) (?:from )?(?P<v>\d+){_END}",
    r"@(?P<b>\w+)",
)]


def _is_number(token):
    return token.isdigit() or token in UNITS or token in TENS or token == "hundred"


def _books(tokens):
    out, i = [], 0
    while i < len(tokens):
        for size in range(min(LONGEST, len(tokens) - i), 0, -1):
            words = tuple(tokens[i:i + size])
            code = PHRASES.get(words)
            # In "verse 1 John said", the 1 belongs to the verse, not to "1 John".
            if code and not (_is_number(words[0]) and out
                             and (out[-1] in ("chapter", "verse", "verses", ":", "-", "to") or _is_number(out[-1]))):
                out.append("@" + code)
                i += size
                break
        else:
            out.append(tokens[i])
            i += 1
    return out


def _numbers(tokens):
    def small(i):  # 1-99 -> (value, next index)
        if i < len(tokens):
            if tokens[i] in TENS:
                unit = UNITS.get(tokens[i + 1], 99) if i + 1 < len(tokens) else 99
                return (TENS[tokens[i]] + unit, i + 2) if unit < 10 else (TENS[tokens[i]], i + 1)
            if tokens[i] in UNITS:
                return UNITS[tokens[i]], i + 1
        return None, i

    out, i = [], 0
    while i < len(tokens):
        value, j = small(i)
        if j < len(tokens) and tokens[j] == "hundred" and (value or 0) < 10:
            if value is None and out and out[-1] == "a":
                out.pop()
            rest, k = small(j + 2 if tokens[j + 1:j + 2] == ["and"] else j + 1)
            value, j = (value or 1) * 100 + (rest or 0), k if rest else j + 1
        if value is None:
            out.append(tokens[i])
            i += 1
        else:
            out.append(str(value))
            i = j
    return out


def normalise(text: str) -> list[str]:
    text = text.lower().replace("’", "'")
    text = re.sub(r"(?<=\d)\s*[:.]\s*(?=\d)", " : ", text)
    text = re.sub(r"(?<=\d)\s*[-–—]\s*(?=\d)", " - ", text)
    text = re.sub(r"(?<=[a-z])'s\b", "", text)
    return _numbers(_books(re.findall(r"\w+|(?<= )[:-](?= )", text)))


def _resolve(code, chapter, verse, end, keyed):
    """Check the numbers against the Bible, repairing run-together ones. Returns (chapter, verse, end, sure)."""
    last = LAST_VERSE.get((code, chapter))
    if verse is None:
        if last:
            return chapter, None, None, True
        if (code, 2) not in LAST_VERSE and chapter <= LAST_VERSE[code, 1]:
            return 1, chapter, None, True  # "Jude 3" means Jude 1:3
        digits = str(chapter)  # "John 316" means John 3:16
        splits = [(int(digits[:i]), int(digits[i:])) for i in range(len(digits) - 1, 0, -1)]
        splits = [(c, v) for c, v in splits if 1 <= v <= LAST_VERSE.get((code, c), 0)]
        return (*splits[0], None, len(splits) == 1) if splits else None
    if last and 1 <= verse <= last:
        if end is not None:
            end = min(end, last) if end > verse else None
        return chapter, verse, end, True
    if not keyed and chapter == 1 and (code, 100 + verse) in LAST_VERSE:
        return 100 + verse, None, None, True  # "Psalm one nineteen" means Psalm 119
    return None


class Detector:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.context = None    # (code, chapter, time)
        self.last_book = None  # (code, time)
        self.carry = None      # (kind, token, time): how the previous phrase ended

    def set_context(self, code: str, chapter: int):
        self.context = (code, chapter, self.clock())
        self.last_book = None

    def _join_previous(self, tokens, now):
        """Finish a reference that was cut in the middle by a pause."""
        carry, self.carry = self.carry, None
        if not carry or now - carry[2] > CARRY_SECONDS or not tokens[0].isdigit():
            return tokens
        kind, token, _ = carry
        # After "John 3", only a phrase that is nothing but numbers is a verse ("5 people came" is not).
        if kind == "chapter" and not re.fullmatch(r"\d+(?: (?:to|through|-|and) \d+)?", " ".join(tokens)):
            return tokens
        return [token, *tokens]

    def detect(self, text: str) -> list[dict]:
        """Returns refs for bible.get_verse, each with "sure": safe to show without an operator."""
        now = self.clock()
        tokens = normalise(text)
        if not tokens:
            return []
        tokens = self._join_previous(tokens, now)
        line, pos, found, last_match = " ".join(tokens), 0, [], None

        while True:
            matches = [m for p in PATTERNS if (m := p.search(line, pos))]
            if not matches:
                break
            match = min(matches, key=lambda m: m.start())  # ties go to the earlier pattern
            pos = match.end()
            ref = self._read(match, now)
            if ref:
                last_match = match
                if ref not in found:
                    found.append(ref)

        if tokens[-1] in ("chapter", "verse", "verses") or tokens[-1].startswith("@"):
            self.carry = ("word", tokens[-1], now)
        elif last_match and last_match.end() == len(line) and found[-1]["verse_start"] is None:
            self.carry = ("chapter", "verse", now)
        return found

    def _read(self, match, now):
        g = {"b": None, "c": None, "v": None, "e": None, "e2": None, "vkey": None, **match.groupdict()}
        code = g["b"]
        chapter, verse, end = (int(g[k]) if g[k] else None for k in "cve")
        if g["e2"] and verse and int(g["e2"]) == verse + 1:  # "verses 16 and 17"
            end = verse + 1

        if code and chapter is None:
            self.last_book = (code, now)
            return None
        if code is None and chapter is not None:
            if self.last_book and now - self.last_book[1] <= BOOK_ONLY_SECONDS:
                code = self.last_book[0]
            elif self.context and now - self.context[2] <= CONTEXT_SECONDS:
                code = self.context[0]
        elif code is None and self.context and now - self.context[2] <= CONTEXT_SECONDS:
            code, chapter = self.context[:2]
        if code is None or chapter is None:
            return None

        resolved = _resolve(code, chapter, verse, end, bool(g["vkey"]))
        if not resolved:
            return None
        chapter, verse, end, sure = resolved
        self.set_context(code, chapter)
        return {"book": DISPLAY[code], "chapter": chapter, "verse_start": verse, "verse_end": end,
                "sure": sure and verse is not None}
