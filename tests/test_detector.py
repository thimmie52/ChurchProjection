"""Run with: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from bible import get_verse  # noqa: E402
from detector import Detector  # noqa: E402
from live import Live, build_passage, neighbour, search  # noqa: E402


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def hear(*phrases, gap=2):
    """Feed phrases to one detector; returns the references found, in order."""
    clock = Clock()
    detector, out = Detector(clock), []
    for phrase in phrases:
        out += [build_passage(r)["reference"] for r in detector.detect(phrase)]
        clock.now += gap
    return out


class Detection(unittest.TestCase):
    def test_single_phrases(self):
        for text, expected in {
            "turn to Genesis fifteen": "Genesis 15",
            "first Corinthians thirteen": "1 Corinthians 13",
            "let us read John eleven thirty five": "John 11:35",
            "John 3:16": "John 3:16",
            "John 316": "John 3:16",
            "John chapter 3, verses 16 to 18.": "John 3:16-18",
            "Romans chapter eight and verse twenty eight": "Romans 8:28",
            "Psalm one hundred and nineteen verse one hundred and five": "Psalm 119:105",
            "Psalm one nineteen": "Psalm 119",
            "Psalm twenty three verse one": "Psalm 23:1",
            "I John 1:9": "1 John 1:9",
            "2nd Timothy 3 16": "2 Timothy 3:16",
            "Song of Songs chapter two": "Song of Solomon 2",
            "Jude 3": "Jude 1:3",
            "the Taronomy 9 18": "Deuteronomy 9:18",
            "second convention chapter five verse seventeen": "2 Corinthians 5:17",
            "chapter three of the book of John verse sixteen": "John 3:16",
            "verse 16 of John chapter 3": "John 3:16",
            "John's gospel chapter one": "John 1",
            "Matthew 5 verses 3 and 4": "Matthew 5:3-4",
        }.items():
            with self.subTest(text):
                self.assertEqual(hear(text), [expected])

    def test_ordinary_speech_is_ignored(self):
        for text in ("one of you two people", "I told John about it", "there are three things", "John 99 verse 200",
                     "we need a revolution", "verse sixteen", "chapter three", "he will mark your exam"):
            with self.subTest(text):
                self.assertEqual(hear(text), [])

    def test_pauses(self):
        self.assertEqual(hear("John chapter three", "verse sixteen"), ["John 3", "John 3:16"])
        self.assertEqual(hear("open to John", "chapter three verse sixteen"), ["John 3:16"])
        self.assertEqual(hear("John chapter", "three verse sixteen"), ["John 3:16"])
        self.assertEqual(hear("John three", "sixteen"), ["John 3", "John 3:16"])
        self.assertEqual(hear("John chapter three verse", "sixteen"), ["John 3", "John 3:16"])
        self.assertEqual(hear("James 4", "now look at verse ten"), ["James 4", "James 4:10"])
        self.assertEqual(hear("John three", "5 people came"), ["John 3"])
        self.assertEqual(hear("James 4", "verse ten", gap=3600), ["James 4"])

    def test_two_references(self):
        self.assertEqual(hear("Romans 8:28 and first Peter 5 7"), ["Romans 8:28", "1 Peter 5:7"])
        self.assertEqual(hear("John 3 verse 1 John said"), ["John 3:1"])

    def test_sure_only_with_a_verse(self):
        self.assertFalse(Detector().detect("John 3")[0]["sure"])
        self.assertTrue(Detector().detect("John 3 16")[0]["sure"])


class Lookup(unittest.TestCase):
    def test_book_spellings(self):
        for book, name in {"First Corinthians": "1 Corinthians", "1st Corinthians": "1 Corinthians",
                           "I John": "1 John", "Song of Songs": "Song of Solomon"}.items():
            self.assertEqual(get_verse({"book": book, "chapter": 1, "verse_start": 1})["reference"], f"{name} 1:1")

    def test_slides(self):
        passage = build_passage({"book": "Psalms", "chapter": 119})
        self.assertGreater(len(passage["slides"]), 40)
        self.assertEqual([v["verse"] for s in passage["slides"] for v in s["verses"]], list(range(1, 177)))

    def test_thirds_split_long_verses(self):
        ref = {"book": "Esther", "chapter": 8, "verse_start": 9}
        whole, third = build_passage(ref), build_passage(ref, third=True)
        parts = [v["text"] for s in third["slides"] for v in s["verses"]]
        self.assertEqual(len(whole["slides"]), 1)
        self.assertGreater(len(parts), 2)
        self.assertLess(max(map(len, parts)), 200)
        self.assertEqual(" ".join(parts), whole["slides"][0]["verses"][0]["text"])

    def test_position_change_keeps_the_verse(self):
        live = Live(Detector())
        live.act({"action": "show", "reference": "Psalm 119"})
        for _ in range(10):
            live.act({"action": "next"})
        verse = live.live["slides"][live.live["index"]]["verses"][0]["verse"]
        live.act({"action": "look", "value": {"position": "lower"}})
        self.assertIn(verse, [v["verse"] for v in live.live["slides"][live.live["index"]]["verses"]])

    def test_neighbours(self):
        passage = build_passage({"book": "John", "chapter": 3, "verse_start": 36})
        self.assertEqual(neighbour(passage, 1)["reference"], "John 4:1")
        self.assertEqual(neighbour(neighbour(passage, 1), -1)["reference"], "John 3:36")
        self.assertIsNone(neighbour(build_passage({"book": "Genesis", "chapter": 1, "verse_start": 1}), -1))

    def test_search(self):
        for query, expected in {"jn 3:16": "John 3:16", "1cor 13 4-7": "1 Corinthians 13:4-7", "ps 23": "Psalm 23",
                                "john three sixteen": "John 3:16", "the lord is my shepherd": "Psalm 23:1",
                                "phil 4.13": "Philippians 4:13", "jude 3": "Jude 1:3",
                                "John 3:16-999999999": "John 3:16-36"}.items():
            with self.subTest(query):
                self.assertEqual(search(query)["results"][0]["reference"], expected)
        self.assertEqual(search("zzz")["results"], [])


if __name__ == "__main__":
    unittest.main()
