"""Run with: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from quotes import QuoteFinder  # noqa: E402


def suggest(*phrases, gap=3):
    now = [100.0]
    finder, out = QuoteFinder(lambda: now[0]), []
    for phrase in phrases:
        out += [f"{r['book']} {r['chapter']}:{r['verse_start']}" for r in finder.find(phrase)]
        now[0] += gap
    return out


class Quotes(unittest.TestCase):
    def test_quotes(self):
        for text, expected in {
            "for God so loved the world that he gave his only begotten Son": "John 3:16",
            "God so loved the world that he gave his one and only son that whoever believes in him": "John 3:16",
            "the Lord is my shepherd I shall not want": "Psalm 23:1",
            "I can do all things through Christ who strengthens me": "Philippians 4:13",
            "trust in the Lord with all your heart and lean not on your own understanding": "Proverbs 3:5",
            "they that wait upon the Lord shall renew their strength": "Isaiah 40:31",
            "no weapon formed against you shall prosper": "Isaiah 54:17",
            "the joy of the Lord is your strength": "Nehemiah 8:10",
        }.items():
            with self.subTest(text):
                self.assertIn(expected, suggest(text))

    def test_quote_inside_a_long_phrase(self):
        filler = "and so my brothers and sisters I want you to go home today and think about what we have been saying " * 3
        self.assertIn("Romans 8:28", suggest(
            filler + "and we know that all things work together for good to them that love God " + filler))

    def test_pause_in_a_quote(self):
        halves = "the wages of sin is death", "but the gift of God is eternal life"
        self.assertIn("Romans 6:23", suggest(*halves))

    def test_not_repeated_while_talking_about_something_else(self):
        self.assertEqual(suggest("the Lord is my shepherd I shall not want", "please turn off your phones now"),
                         ["Psalm 23:1"])

    def test_ordinary_speech(self):
        for text in ("good morning church please turn to your neighbour and say welcome",
                     "the Lord has been good to us and we are going to praise him today",
                     "Jesus is the answer to every question that you have in your life today",
                     "can I get an amen the Lord is good all the time and all the time God is good",
                     "do not let anybody tell you that God has forgotten about you"):
            with self.subTest(text):
                self.assertEqual(suggest(text), [])


if __name__ == "__main__":
    unittest.main()
