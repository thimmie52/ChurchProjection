"""Run with: python -m unittest discover tests"""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from detector import Detector  # noqa: E402
from library import Deck, Library, Slide, Song, Theme, Video, build_song, song_sections  # noqa: E402
from live import Live  # noqa: E402

LYRICS = """[Verse 1]
Line one
Line two

[Chorus]
Sing one
Sing two
Sing three
Sing four
Sing five
Sing six

[Verse 2]
Last one

[Chorus]
"""


class Songs(unittest.TestCase):
    def test_sections_and_repeats(self):
        self.assertEqual([name for name, _ in song_sections(LYRICS)], ["Verse 1", "Chorus", "Verse 2", "Chorus"])
        self.assertEqual(song_sections(LYRICS)[1][1], song_sections(LYRICS)[3][1])
        self.assertEqual(song_sections("a\nb\n\nc"), [("1", [["a", "b"]]), ("2", [["c"]])])
        self.assertEqual([n for n, _ in song_sections("Verse 1:\na\n\nCHORUS\nb")], ["Verse 1", "CHORUS"])

    def test_slides(self):
        song = Song(title="T", author="A", text=LYRICS).model_dump()
        self.assertEqual([s["text"].count("\n") + 1 for s in build_song("x", song)["slides"]], [2, 3, 3, 1, 3, 3])
        self.assertEqual(max(s["text"].count("\n") + 1 for s in build_song("x", song, third=True)["slides"]), 2)
        self.assertIsNone(build_song("x", {**song, "text": "[Chorus]\n"}))


class Desk(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "library.json"
        self.library = Library(self.path)
        self.song = "song:" + self.library.save("songs", Song(title="Song", text=LYRICS))
        self.deck = "deck:" + self.library.save("decks", Deck(title="Deck", slides=[Slide(title="a"), Slide(title="b")]))
        self.live = Live(Detector(), self.library)

    def tearDown(self):
        self.folder.cleanup()

    def shown(self):
        return self.live.live["title"], self.live.live["index"]

    def test_loop_one_item(self):
        self.live.act({"action": "show", "key": self.deck})
        self.assertFalse(self.live.loop_step())  # off
        self.live.act({"action": "loop", "value": {"on": True}})
        seen = [self.shown()]
        for _ in range(3):
            self.live.loop_step()
            seen.append(self.shown())
        self.assertEqual(seen, [("Deck", 0), ("Deck", 1), ("Deck", 0), ("Deck", 1)])

    def test_loop_queue(self):
        for key in ("scripture:John 3:16", self.deck, "scripture:Romans 8:28"):
            self.live.act({"action": "queue", "key": key})
        self.live.act({"action": "loop", "value": {"on": True, "scope": "queue"}})
        self.live.act({"action": "show", "key": "scripture:John 3:16"})
        seen = []
        for _ in range(4):
            self.live.loop_step()
            seen.append(self.shown())
        self.assertEqual(seen, [("Deck", 0), ("Deck", 1), ("Romans 8:28", 0), ("John 3:16", 0)])
        self.live.act({"action": "clear"})
        self.assertFalse(self.live.loop_step())

    def test_video_in_a_queue_loop(self):
        video = "video:" + self.library.save("videos", Video(title="Clip", file="0" * 16 + ".mp4"))
        for key in (video, "scripture:John 3:16"):
            self.live.act({"action": "queue", "key": key})
        self.live.act({"action": "loop", "value": {"on": True, "scope": "queue"}})
        self.live.act({"action": "show", "key": video})
        run = self.live.playback["run"]
        asyncio.run(self.live.video_ended(run - 1))  # an old video finishing late changes nothing
        self.assertEqual(self.shown(), ("Clip", 0))
        asyncio.run(self.live.video_ended(run))
        self.assertEqual(self.shown(), ("John 3:16", 0))

    def test_songs_stop_at_the_end(self):
        self.live.act({"action": "show", "key": self.song})
        for _ in range(20):
            self.live.act({"action": "next"})
        self.assertEqual(self.shown(), ("Song", 5))

    def test_position_change_keeps_the_place(self):
        self.live.act({"action": "show", "key": "scripture:Psalm 119"})
        self.live.act({"action": "live_slide", "value": 10})
        at = self.live.live["slides"][10]["at"]
        self.live.act({"action": "look", "kind": "scripture", "value": {"position": "lower"}})
        slide = self.live.live["slides"][self.live.live["index"]]
        self.assertIn(at, [v["verse"] for v in slide["verses"]])
        self.live.act({"action": "show", "key": self.song})
        self.assertFalse(self.live.live["third"])  # songs keep their own position

    def test_kept_after_restart(self):
        self.live.act({"action": "queue", "key": self.song})
        self.live.act({"action": "look", "kind": "song", "value": {"theme": "navy"}})
        self.live.act({"action": "loop", "value": {"on": True, "seconds": 30}})
        again = Live(Detector(), Library(self.path))
        self.assertEqual([q["title"] for q in again.queue], ["Song"])
        self.assertEqual(again.looks["song"]["theme"], "navy")
        self.assertEqual((again.loop["on"], again.loop["seconds"]), (False, 30))

    def test_deleted_theme_falls_back(self):
        theme = self.library.save("themes", Theme(title="Mine"))
        self.live.act({"action": "look", "kind": "song", "value": {"theme": theme}})
        self.library.delete("themes", theme)
        self.live.check_themes()
        self.assertIn(self.live.looks["song"]["theme"], self.library.themes)

    def test_transparent_theme_is_added_once(self):
        saved = json.loads(self.path.read_text())
        del saved["version"], saved["themes"]["transparent"]
        for theme in saved["themes"].values():
            del theme["transparent"]
        self.path.write_text(json.dumps(saved))
        library = Library(self.path)
        self.assertTrue(library.themes["transparent"]["transparent"])
        self.assertFalse(library.themes["black"]["transparent"])
        library.delete("themes", "transparent")
        self.assertNotIn("transparent", Library(self.path).themes)

    def test_damaged_file_is_kept(self):
        self.path.write_text("{oops")
        self.assertEqual(Library(self.path).songs, {})
        self.assertEqual(self.path.with_suffix(".damaged.json").read_text(), "{oops")


if __name__ == "__main__":
    unittest.main()
