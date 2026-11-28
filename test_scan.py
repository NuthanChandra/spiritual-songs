"""Tests for scan.py.

Run from this folder:  python3 -m unittest -v
The tests that read pictures are skipped when pillow (or, for PDFs, pypdfium2) is not installed.
"""

import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build
import scan

HAS_PILLOW = importlib.util.find_spec("PIL") is not None
HAS_PDFIUM = importlib.util.find_spec("pypdfium2") is not None

SONG = (
    "{title: ಆ ಒಂದು ದಿನದಲ್ಲಿ}\n{key: D}\n"
    "{start_of_chorus}\n[D]ಆ ಒಂದು ದಿನದ[G]ಲ್ಲಿ\n[A]ಆ ಒಂದು ಬೆಳಕಿನ[F#m]ಲ್ಲಿ (2)\n{end_of_chorus}\n"
    "{start_of_verse}\n[D]ಆ ರಾತ್ರಿಯ[G]ಲ್ಲಿ ಕುರುಬರು\nಹಿಂಡು ಕಾಯು[F#m]ವಾಗ\n{end_of_verse}\n{chorus: ಆ ಒಂದು}\n"
)
OTHER = "{title: ಜಯ ಜಯ}\nಜಯ ಜಯ ಮೆಸ್ಸೀಯನಿಗೆ ಜಯ ಜಯ ಹೊಸ್ಸೀಯನಿಗೆ\nಈ ಶುಭ ದಿನದೊಳ್ ದಾವೀದ ಪುರದೊಳ್\n"


def differences(first: str, second: str) -> list[str]:
    return scan.compare_songs(build.parse_song("01-a.cho", first), build.parse_song("01-b.cho", second))


class CompareTest(unittest.TestCase):
    def test_identical_reads_agree(self):
        self.assertEqual(differences(SONG, SONG), [])

    def test_spacing_comments_and_file_names_do_not_count(self):
        relaxed = SONG.replace("[D]ಆ ಒಂದು ದಿನದ", "# Scan check: unsure\n[D] ಆ  ಒಂದು ದಿನದ", 1)
        self.assertEqual(differences(SONG, relaxed), [])

    def test_a_moved_chord_is_reported_with_both_lines(self):
        found = differences(SONG, SONG.replace("ದಿನದ[G]ಲ್ಲಿ", "ದಿನ[G]ದಲ್ಲಿ"))
        self.assertEqual(len(found), 1)
        self.assertIn("chorus, line 1, chords", found[0])
        self.assertIn("first:  [D]ಆ ಒಂದು ದಿನದ[G]ಲ್ಲಿ", found[0])
        self.assertIn("second: [D]ಆ ಒಂದು ದಿನ[G]ದಲ್ಲಿ", found[0])

    def test_a_different_chord_name_is_reported(self):
        found = differences(SONG, SONG.replace("ಕಾಯು[F#m]ವಾಗ", "ಕಾಯು[F#]ವಾಗ"))
        self.assertEqual(len(found), 1)
        self.assertIn("verse 1, line 2, chords", found[0])

    def test_a_lyric_difference_names_the_letters_and_their_code_points(self):
        found = differences(SONG, SONG.replace("ಬೆಳಕಿನ", "ಬೇಳಕಿನ"))
        self.assertEqual(len(found), 1)
        self.assertIn("chorus, line 2, lyrics", found[0])
        self.assertIn('"ಬೆ" (U+0CAC U+0CC6) against "ಬೇ" (U+0CAC U+0CC7)', found[0])

    def test_an_invisible_joiner_difference_is_reported(self):
        found = differences("{title: T}\nಕ್ರಿಸ್ಮಸ್ ಹಬ್ಬ\n", "{title: T}\nಕ್ರಿಸ್\u200cಮಸ್ ಹಬ್ಬ\n")
        self.assertEqual(len(found), 1)
        self.assertIn("U+200C", found[0])

    def test_repeat_marks_are_compared(self):
        found = differences(SONG, SONG.replace(" (2)", ""))
        self.assertEqual(len(found), 1)
        self.assertIn("chorus, line 2, repeat mark", found[0])

    def test_a_missing_line_is_reported_with_the_section_change(self):
        found = differences(SONG, SONG.replace("ಹಿಂಡು ಕಾಯು[F#m]ವಾಗ\n", ""))
        self.assertEqual(len(found), 2)
        self.assertIn("sections", found[0])
        self.assertIn("verse 1, line 2, only in the first read", found[1])

    def test_title_key_and_sections_are_compared(self):
        changed = SONG.replace("{key: D}", "{key: Bm}").replace("ದಿನದಲ್ಲಿ}", "ದಿನ}").replace("{chorus: ಆ ಒಂದು}\n", "")
        kinds = [item.split(":")[0].split("\n")[0] for item in differences(SONG, changed)]
        self.assertEqual(kinds, ["title", "key", "sections"])

    def test_line_source_writes_a_line_back_as_typed(self):
        line, _ = build.parse_line("ತಂದ [Bm]ವಾರ್ತೆಯಾ [Bm] [D] (2)")
        self.assertEqual(scan.line_source(line), "ತಂದ [Bm]ವಾರ್ತೆಯಾ [Bm] [D] (2)")


class Workspace:
    """A throwaway songbook: one song in the book and an import in progress."""

    def __init__(self, case: unittest.TestCase):
        tmp = Path(case.enterContext(tempfile.TemporaryDirectory()))
        self.songs = tmp / "songs"
        self.songs.mkdir()
        (self.songs / "07-jaya-jaya.cho").write_text(OTHER, encoding="utf-8")
        self.work = tmp / "_import"
        self.output = tmp / "songbook.html"
        case.enterContext(mock.patch.multiple(build, ROOT=tmp, SONGS_DIR=self.songs, OUTPUT=self.output))
        case.enterContext(mock.patch.object(scan, "WORK", self.work))
        self.out = case.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.err = case.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def start(self, pages: int = 1) -> None:
        """An import as `open` leaves it, without needing a picture library."""
        for folder in ("pages", "drafts", "second"):
            (self.work / folder).mkdir(parents=True)
        page = {"width": 1000, "height": 1500, "source": "photo.jpg", "source_page": 1, "has_text": False, "tiles": {}}
        job = {
            "sources": ["photo.jpg"],
            "pages": [dict(page, file=f"pages/p{number}.jpg") for number in range(1, pages + 1)],
            "marks": {},
        }
        (self.work / "job.json").write_text(json.dumps(job), encoding="utf-8")

    def write(self, folder: str, name: str, text: str) -> Path:
        path = self.work / folder / name
        path.write_text(text, encoding="utf-8")
        return path


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(self)

    def test_commands_explain_when_no_import_is_in_progress(self):
        for command in (["status"], ["compare"], ["review"], ["accept"], ["discard"], ["mark", "1", "1", "0", "0", "50", "50"]):
            self.assertEqual(scan.main(command), 1, command)
        self.assertIn("no import in progress", self.ws.err.getvalue())

    def test_mark_records_regions_and_rejects_bad_ones(self):
        self.ws.start()
        self.assertEqual(scan.main(["mark", "1", "1", "0", "10", "50", "60"]), 0)
        self.assertEqual(scan.main(["mark", "1", "1", "50", "0", "100", "30"]), 0)
        self.assertEqual(scan.load_job()["marks"], {"1": [[1, 0, 10, 50, 60], [1, 50, 0, 100, 30]]})
        self.assertEqual(scan.main(["mark", "1", "1", "5", "5", "95", "95", "--reset"]), 0)
        self.assertEqual(scan.load_job()["marks"], {"1": [[1, 5, 5, 95, 95]]})
        self.assertEqual(scan.main(["mark", "1", "1", "60", "0", "40", "30"]), 1)  # right edge left of the left edge
        self.assertEqual(scan.main(["mark", "1", "2", "0", "0", "50", "50"]), 1)  # no page 2
        self.assertEqual(scan.main(["mark", "1", "1", "0", "0", "50", "120"]), 1)  # off the page

    def test_compare_wants_a_second_read_and_then_agreement(self):
        self.ws.start()
        self.ws.write("drafts", "01-aa-ondu.cho", SONG)
        self.assertEqual(scan.main(["compare"]), 1)
        self.assertIn("no second read yet", self.ws.out.getvalue())
        second = self.ws.write("second", "01-song.cho", SONG.replace("[F#m]ವಾಗ", "[F#]ವಾಗ"))
        self.assertEqual(scan.main(["compare"]), 1)
        self.assertIn("1 difference(s)", self.ws.out.getvalue())
        second.write_text(SONG, encoding="utf-8")
        self.assertEqual(scan.main(["compare"]), 0)
        self.assertIn("the two reads agree", self.ws.out.getvalue())

    def test_a_second_read_without_a_draft_is_a_difference(self):
        self.ws.start()
        self.ws.write("drafts", "01-aa-ondu.cho", SONG)
        self.ws.write("second", "01-song.cho", SONG)
        self.ws.write("second", "02-song.cho", OTHER)
        self.assertEqual(scan.main(["compare"]), 1)
        self.assertIn("has no matching draft", self.ws.out.getvalue())

    def test_review_page_shows_scan_song_and_checks(self):
        self.ws.start(pages=2)
        self.ws.write("drafts", "01-aa-ondu.cho", SONG.replace("ಹಿಂಡು ಕಾಯು[F#m]ವಾಗ", "# Scan check: F# or F#m\nಹಿಂಡು ಕಾಯು[F#]ವಾಗ"))
        scan.mark(1, 2, (50.0, 20.0, 100.0, 70.0), reset=False)
        page = scan.review_html()
        self.assertIn('src="pages/p2.jpg"', page)
        self.assertNotIn('src="pages/p1.jpg"', page)  # only the marked region is shown
        self.assertIn("width:200.000%;margin-left:-100.000%;margin-top:-60.000%", page)
        self.assertIn('id="song-8"', page)  # the number it will get in the book
        self.assertIn("Read only once", page)
        self.assertIn("[F#] is unusual in the key of D", page)
        self.assertIn("Scan check: F# or F#m", page)
        self.assertIn("1 of 1 song(s) still have something to settle", page)
        self.assertNotRegex(page, r"\{\w+\}")

        self.ws.write("second", "01-song.cho", SONG.replace("ಕಾಯು[F#m]ವಾಗ", "ಕಾಯು[F#]ವಾಗ"))
        self.assertEqual(scan.main(["review"]), 0)
        page = (self.ws.work / "review.html").read_text(encoding="utf-8")
        self.assertIn("Two independent reads of the scan agree", page)
        self.assertIn("Nothing is blocking", page)

    def test_an_unmarked_song_is_shown_next_to_every_page(self):
        self.ws.start(pages=2)
        self.ws.write("drafts", "01-aa-ondu.cho", SONG)
        page = scan.review_html()
        self.assertIn('src="pages/p1.jpg"', page)
        self.assertIn('src="pages/p2.jpg"', page)

    def test_accept_refuses_until_the_reads_agree(self):
        self.ws.start()
        self.ws.write("drafts", "01-aa-ondu.cho", SONG)
        self.assertEqual(scan.main(["accept"]), 1)
        self.assertIn("no second read to compare with", self.ws.err.getvalue())
        self.ws.write("second", "01-song.cho", SONG.replace("ದಿನದ[G]ಲ್ಲಿ", "ದಿನ[G]ದಲ್ಲಿ"))
        self.assertEqual(scan.main(["accept"]), 1)
        self.assertIn("the two reads disagree in 1 place(s)", self.ws.err.getvalue())
        self.assertEqual([path.name for path in self.ws.songs.iterdir()], ["07-jaya-jaya.cho"])
        self.assertTrue(self.ws.work.exists())

    def test_accept_refuses_a_draft_with_warnings(self):
        self.ws.start()
        self.ws.write("drafts", "01-broken.cho", "{title: T}\nದ[G]ಿನ ದ[G]ಿನ ದ[G]ಿನ ದ[G]ಿನ ದ[G]ಿನ ದ[G]ಿನ\n")
        self.assertEqual(scan.main(["accept", "--single-read"]), 1)
        self.assertIn("sits inside a letter", self.ws.err.getvalue())

    def test_accept_adds_the_songs_rebuilds_and_deletes_the_scan(self):
        self.ws.start()
        self.ws.write("drafts", "01-aa-ondu.cho", SONG)
        self.ws.write("drafts", "02-second-song.cho", "{title: Second}\nsecond song first line of lyrics\nand its second line\n")
        self.ws.write("second", "01-song.cho", SONG)
        self.ws.write("second", "02-song.cho", "{title: Second}\nsecond song first line of lyrics\nand its second line\n")
        (self.ws.work / "pages" / "p1.jpg").write_bytes(b"scan")
        self.assertEqual(scan.main(["accept"]), 0)
        self.assertEqual(
            sorted(path.name for path in self.ws.songs.iterdir()),
            ["07-jaya-jaya.cho", "08-aa-ondu.cho", "09-second-song.cho"],
        )
        self.assertEqual((self.ws.songs / "08-aa-ondu.cho").read_text(encoding="utf-8"), SONG)
        self.assertFalse(self.ws.work.exists())
        self.assertIn('id="song-9"', self.ws.output.read_text(encoding="utf-8"))

    def test_accept_refuses_a_song_already_in_the_book_unless_told(self):
        self.ws.start()
        self.ws.write("drafts", "01-jaya-again.cho", OTHER)
        self.assertEqual(scan.main(["accept", "--single-read"]), 1)
        self.assertIn("starts with the same words as 07-jaya-jaya.cho", self.ws.err.getvalue())
        self.assertEqual(scan.main(["accept", "--single-read", "--allow-duplicate"]), 0)
        self.assertTrue((self.ws.songs / "08-jaya-again.cho").exists())

    def test_discard_deletes_the_import_only(self):
        self.ws.start()
        self.ws.write("drafts", "01-aa-ondu.cho", SONG)
        self.assertEqual(scan.main(["discard"]), 0)
        self.assertFalse(self.ws.work.exists())
        self.assertEqual([path.name for path in self.ws.songs.iterdir()], ["07-jaya-jaya.cho"])

    def test_status_lists_drafts_and_what_is_left(self):
        self.ws.start()
        self.assertEqual(scan.main(["status"]), 0)
        self.assertIn("No drafts yet", self.ws.out.getvalue())
        self.ws.write("drafts", "01-aa-ondu.cho", SONG)
        self.assertEqual(scan.main(["status"]), 0)
        self.assertIn("01 01-aa-ondu.cho -> song 8: not marked on the scan; no second read", self.ws.out.getvalue())


@unittest.skipUnless(HAS_PILLOW, "pillow is not installed")
class PictureTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(self)
        self.inbox = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def photo(self, name: str, size: tuple[int, int] = (800, 1200), **save) -> Path:
        from PIL import Image

        image = Image.new("RGB", size, "white")
        image.paste((200, 0, 0), (0, 0, size[0] // 2, size[1] // 2))  # red top left quarter
        path = self.inbox / name
        image.save(path, **save)
        return path

    def test_open_makes_pages_tiles_and_a_job(self):
        from PIL import Image

        self.assertEqual(scan.main(["open", str(self.photo("song.png"))]), 0)
        job = scan.load_job()
        self.assertEqual(job["sources"], ["song.png"])
        self.assertEqual((job["pages"][0]["width"], job["pages"][0]["height"]), (800, 1200))
        self.assertEqual(sorted(job["pages"][0]["tiles"]), ["r1c1", "r1c2", "r2c1", "r2c2", "r3c1", "r3c2"])
        self.assertEqual(len(list((self.ws.work / "tiles").glob("p1-*.jpg"))), 6)
        with Image.open(self.ws.work / "tiles" / "p1-r1c1.jpg") as tile:
            self.assertEqual(tile.size, (1392, 1488))  # 464 x 496 enlarged three times, so small writing is readable
        self.assertTrue((self.ws.work / "drafts").is_dir())
        self.assertIn("No drafts yet", self.ws.out.getvalue())

    def test_open_refuses_while_an_import_is_in_progress(self):
        photo = str(self.photo("song.png"))
        self.assertEqual(scan.main(["open", photo]), 0)
        self.assertEqual(scan.main(["open", photo]), 1)
        self.assertIn("already in progress", self.ws.err.getvalue())

    def test_open_leaves_nothing_behind_when_a_file_is_wrong(self):
        notes = self.inbox / "notes.txt"
        notes.write_text("not a picture", encoding="utf-8")
        self.assertEqual(scan.main(["open", str(self.photo("song.png")), str(notes)]), 1)
        self.assertIn("expected a PDF or a photo", self.ws.err.getvalue())
        self.assertFalse(self.ws.work.exists())
        self.assertEqual(scan.main(["open", str(self.inbox / "missing.jpg")]), 1)

    def test_a_sideways_phone_photo_is_turned_upright(self):
        from PIL import Image

        exif = Image.Exif()
        exif[0x0112] = 6  # stored on its side: turn 90 degrees clockwise to view
        self.assertEqual(scan.main(["open", str(self.photo("phone.jpg", size=(1200, 800), exif=exif))]), 0)
        page = scan.load_job()["pages"][0]
        self.assertEqual((page["width"], page["height"]), (800, 1200))

    def test_rotate_and_grid_options(self):
        self.assertEqual(scan.main(["open", str(self.photo("song.png")), "--rotate", "90", "--grid", "1x2"]), 0)
        page = scan.load_job()["pages"][0]
        self.assertEqual((page["width"], page["height"]), (1200, 800))
        self.assertEqual(sorted(page["tiles"]), ["r1c1", "r2c1"])
        from PIL import Image

        with Image.open(self.ws.work / page["file"]) as image:
            red, green, _ = image.getpixel((900, 200))  # the red quarter moved to the top right
            self.assertGreater(red, 150)
            self.assertLess(green, 60)

    def test_big_photos_are_shrunk_and_several_files_become_pages(self):
        self.assertEqual(scan.main(["open", str(self.photo("a.jpg", size=(4000, 6000))), str(self.photo("b.png"))]), 0)
        pages = scan.load_job()["pages"]
        self.assertEqual([(page["width"], page["height"]) for page in pages], [(2000, 3000), (800, 1200)])
        self.assertEqual([page["source"] for page in pages], ["a.jpg", "b.png"])

    def test_crop_saves_the_asked_region(self):
        from PIL import Image

        self.assertEqual(scan.main(["open", str(self.photo("song.png"))]), 0)
        self.assertEqual(scan.main(["crop", "1", "0", "0", "25", "25"]), 0)
        with Image.open(self.ws.work / "crops" / "p1_0-0-25-25.jpg") as part:
            self.assertEqual(part.size, (600, 900))  # 200 x 300 enlarged three times
            red, green, _ = part.getpixel((300, 450))
            self.assertGreater(red, 150)
            self.assertLess(green, 60)
        self.assertEqual(scan.main(["crop", "1", "0", "0", "0", "25"]), 1)

    def test_an_iphone_photo_is_converted(self):
        if importlib.util.find_spec("pillow_heif") is None and shutil.which("sips") is None:
            self.skipTest("no HEIC converter on this machine")
        source = self.photo("phone.jpg", size=(1200, 800))
        heic = self.inbox / "IMG_0001.HEIC"
        subprocess.run(["sips", "-s", "format", "heic", str(source), "--out", str(heic)], capture_output=True, check=False)
        if not heic.exists():
            self.skipTest("sips cannot write here (it is not allowed to run inside a sandbox)")
        self.assertEqual(scan.main(["open", str(heic)]), 0, self.ws.err.getvalue())
        page = scan.load_job()["pages"][0]
        self.assertEqual((page["width"], page["height"]), (1200, 800))

    def test_an_iphone_photo_without_a_converter_says_what_to_do(self):
        heic = self.inbox / "IMG_0002.heic"
        heic.write_bytes(b"not really a photo")
        with mock.patch("importlib.util.find_spec", return_value=None), mock.patch("shutil.which", return_value=None):
            self.assertEqual(scan.main(["open", str(heic)]), 1)
        self.assertIn("Export it as JPEG first", self.ws.err.getvalue())
        self.assertFalse(self.ws.work.exists())

    def test_a_file_that_is_not_a_pdf_inside_is_explained(self):
        if not HAS_PDFIUM:
            self.skipTest("pypdfium2 is not installed")
        fake = self.inbox / "fake.pdf"
        fake.write_text("not a pdf", encoding="utf-8")
        self.assertEqual(scan.main(["open", str(fake)]), 1)
        self.assertIn("could not be opened as a PDF", self.ws.err.getvalue())

    @unittest.skipUnless(HAS_PDFIUM, "pypdfium2 is not installed")
    def test_every_page_of_a_pdf_becomes_a_page(self):
        from PIL import Image

        pdf = self.inbox / "booklet.pdf"
        sheets = [Image.new("RGB", (600, 800), colour) for colour in ("white", "white", "white")]
        sheets[0].save(pdf, save_all=True, append_images=sheets[1:])
        self.assertEqual(scan.main(["open", str(pdf)]), 0)
        pages = scan.load_job()["pages"]
        self.assertEqual([page["source_page"] for page in pages], [1, 2, 3])
        self.assertEqual(max(pages[0]["width"], pages[0]["height"]), scan.PAGE_LONG_SIDE)


if __name__ == "__main__":
    unittest.main()
