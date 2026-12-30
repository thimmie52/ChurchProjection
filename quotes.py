"""Recognises scripture that is quoted without its reference, by comparing words with the KJV text.

Rare words count for more than common ones. A verse is suggested when enough of its words
were said in the same order and close together, so small mistakes and modern wording
("believes" for "believeth") still match.
"""
import math
import re
import time
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from bible import DISPLAY, VERSES

WINDOW_WORDS = 45       # how much recent speech is compared
STEP_WORDS = 25         # long phrases are checked this many words at a time
WINDOW_SECONDS = 20     # a quote may be split by pauses up to this long
MIN_WEIGHT = 14.0       # how much matching rarity is needed: raise it if wrong verses are suggested
MIN_WORDS = 5
MIN_DENSITY = 0.6       # share of the words, between the first and last match, that must match
CANDIDATES = 25

MODERN = {
    "thee": "you", "thou": "you", "ye": "you", "thy": "your", "thine": "your", "hath": "has", "doth": "does",
    "shalt": "shall", "wilt": "will", "art": "are", "unto": "to", "saith": "say", "says": "say", "said": "say",
    "which": "that", "who": "that", "whom": "that", "whosoever": "whoever", "spake": "spoke", "hast": "have",
    "has": "have", "cometh": "come", "didst": "did", "dost": "do", "wast": "was", "wherefore": "therefore",
}


def _word(word):
    word = MODERN.get(word, word)
    for ending in ("eth", "est", "ing", "ed", "es", "s", "e"):
        if word.endswith(ending) and len(word) - len(ending) >= 3 and not word.endswith("ss"):
            return word[:-len(ending)]
    return word


def words(text: str) -> list[str]:
    return [_word(w) for w in re.findall(r"[a-z]+", re.sub(r"['’]", "", text.lower()))]


KEYS = [key for key in VERSES if key.split(".")[0] in DISPLAY]
TEXT = [words(VERSES[key]) for key in KEYS]
_counts = Counter(w for text in TEXT for w in set(text))
WEIGHT = {w: math.log(len(TEXT) / n) for w, n in _counts.items()}
_verses_with = defaultdict(list)  # word -> verse numbers; very common words are no use for finding candidates
for _i, _text in enumerate(TEXT):
    for _w in set(_text):
        if _counts[_w] < 4000:
            _verses_with[_w].append(_i)


def _score(heard, verse, first_new):
    """Weight of the words that match in order, or 0 if this is not a convincing quote."""
    blocks = [b for b in SequenceMatcher(None, heard, verse, autojunk=False).get_matching_blocks() if b.size]
    # Drop stray single words far from the main match.
    main = max(blocks, key=lambda b: sum(WEIGHT[w] for w in verse[b.b:b.b + b.size]), default=None)
    if not main or main.size < 2:
        return 0
    at = blocks.index(main)
    chosen = [main]
    for block in blocks[at + 1:]:
        last = chosen[-1]
        if max(block.a - last.a - last.size, block.b - last.b - last.size) > 4:
            break
        chosen.append(block)
    for block in reversed(blocks[:at]):
        first = chosen[0]
        if max(first.a - block.a - block.size, first.b - block.b - block.size) > 4:
            break
        chosen.insert(0, block)

    size = sum(b.size for b in chosen)
    first, last = chosen[0], chosen[-1]
    span = max(last.a + last.size - first.a, last.b + last.size - first.b)
    new = sum(max(0, b.a + b.size - max(b.a, first_new)) for b in chosen)
    if size < MIN_WORDS or size / span < MIN_DENSITY or new < 2:
        return 0
    weight = sum(WEIGHT[w] for b in chosen for w in verse[b.b:b.b + b.size])
    return weight * size / span


def find_quotes(heard: list[str], first_new: int = 0) -> list[tuple[str, float]]:
    """Verses quoted in a list of words() -> [(osis key, score)], best first."""
    totals = defaultdict(float)
    for word in set(heard):
        for i in _verses_with.get(word, ()):
            totals[i] += WEIGHT[word]
    # Long verses collect words by chance, so length counts against them a little.
    likely = sorted(totals, key=lambda i: totals[i] / (len(TEXT[i]) + 12) ** 0.35, reverse=True)[:CANDIDATES]
    scored = [(KEYS[i], score) for i in likely if (score := _score(heard, TEXT[i], first_new)) >= MIN_WEIGHT]
    return sorted(scored, key=lambda s: -s[1])


class QuoteFinder:
    """Remembers recent speech, so a quote that is broken up by pauses is still found."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.recent = []
        self.heard_at = 0.0

    def find(self, text: str) -> list[dict]:
        now, new = self.clock(), words(text)
        if now - self.heard_at > WINDOW_SECONDS:
            self.recent = []
        self.heard_at = now
        keys = []
        for start in range(0, len(new), STEP_WORDS):
            part = new[start:start + STEP_WORDS]
            self.recent = (self.recent + part)[-WINDOW_WORDS:]
            found = find_quotes(self.recent, len(self.recent) - len(part))
            # Parallel passages can match equally well: offer up to two, best last so it tops the list.
            best = [key for key, score in found if score >= found[0][1] * 0.95][:2]
            keys += [key for key in reversed(best) if key not in keys]
        refs = []
        for key in keys:
            code, chapter, verse = key.split(".")
            refs.append({"book": DISPLAY[code], "chapter": int(chapter), "verse_start": int(verse), "verse_end": None})
        return refs
