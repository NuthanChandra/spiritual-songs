"""Tests for build.py.

Run from this folder:  python3 -m unittest -v
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build

ZWNJ, ZWJ = "\u200c", "\u200d"


def song(text: str, name: str = "01-test.cho") -> build.Song:
    return build.parse_song(name, text)


class ParseLineTest(unittest.TestCase):
    def test_chord_attaches_to_the_text_after_it(self):
        line, warnings = build.parse_line("[D]ಆ ಒಂದು ದಿನದ[G]ಲ್ಲಿ")
        self.assertEqual(line.segments, [("D", "ಆ ಒಂದು ದಿನದ"), ("G", "ಲ್ಲಿ")])
        self.assertEqual(line.chords, ["D", "G"])
        self.assertEqual(line.text, "ಆ ಒಂದು ದಿನದಲ್ಲಿ")
        self.assertEqual(warnings, [])

    def test_text_before_the_first_chord_has_no_chord(self):
        line, _ = build.parse_line("ಮೇಲಣ [A]ಲೋಕದಿ")
        self.assertEqual(line.segments, [(None, "ಮೇಲಣ "), ("A", "ಲೋಕದಿ")])

    def test_trailing_and_chord_only_lines(self):
        line, _ = build.parse_line("ತಂದ [Bm]ವಾರ್ತೆಯಾ [Bm] [D]")
        self.assertEqual(line.segments, [(None, "ತಂದ "), ("Bm", "ವಾರ್ತೆಯಾ "), ("Bm", " "), ("D", "")])
        only, _ = build.parse_line("[E] [A] [B7]")
        self.assertEqual(only.chords, ["E", "A", "B7"])
        self.assertEqual(only.text.strip(), "")

    def test_repeat_marker_is_taken_off_the_end(self):
        line, _ = build.parse_line("[D]ಹುಟ್ಟಿದನು (2)")
        self.assertEqual(line.repeat, 2)
        self.assertEqual(line.text, "ಹುಟ್ಟಿದನು")
        glued, _ = build.parse_line("ಹ.ಹ.ಹಾ(4)")
        self.assertEqual((glued.repeat, glued.text), (4, "ಹ.ಹ.ಹಾ"))
        plain, _ = build.parse_line("no repeat here")
        self.assertIsNone(plain.repeat)

    def test_slash_and_extended_chords_are_accepted(self):
        for chord in ("D", "D/Bm", "C#m", "Bb", "F#m7", "Gsus4", "A7", "D/F#", "Cmaj7", "Am7b5", "E7#9", "Cadd9", "Dm7/G", "Bdim", "Eaug"):
            _, warnings = build.parse_line(f"[{chord}]text")
            self.assertEqual(warnings, [], chord)

    def test_things_that_are_not_chords_warn(self):
        for not_a_chord in ("Chorus", "H", "x2", "N.C.", "D/", "Am 7"):
            _, warnings = build.parse_line(f"[{not_a_chord}]text")
            self.assertEqual(len(warnings), 1, not_a_chord)
            self.assertIn("does not look like a chord", warnings[0])
        _, empty = build.parse_line("[]text")
        self.assertIn("empty chord", empty[0])

    def test_chord_inside_a_letter_warns(self):
        # Between a consonant and its vowel sign.
        _, warnings = build.parse_line("ದ[G]ಿನ")
        self.assertIn("inside a letter", warnings[0])
        # Inside a stacked consonant (after the virama).
        _, warnings = build.parse_line("ಲ್[G]ಲಿ")
        self.assertIn("inside a letter", warnings[0])
        # A visible virama followed by a zero-width non-joiner is a real letter boundary.
        _, warnings = build.parse_line(f"ಕ್ರಿಸ್{ZWNJ}[D]ಮಸ್")
        self.assertEqual(warnings, [])


class ParseSongTest(unittest.TestCase):
    def test_sections_verse_numbers_and_cues(self):
        parsed = song(
            "{title: T}\n{key: D}\n"
            "{start_of_chorus}\n[D]c1\nc2 (2)\n{end_of_chorus}\n"
            "{soc}\nshort form\n{eoc}\n"
            "{start_of_verse}\nv1\n{end_of_verse}\n{chorus: back}\n"
            "{start_of_bridge}\nb1\n{end_of_bridge}\n"
            "{sov}\nv2\n{eov}\n{chorus}\n"
        )
        self.assertEqual(parsed.warnings, [])
        self.assertEqual((parsed.number, parsed.slug, parsed.title, parsed.key), (1, "test", "T", "D"))
        self.assertEqual([b.kind for b in parsed.blocks], ["chorus", "chorus", "verse", "bridge", "verse"])
        self.assertEqual([b.label for b in parsed.blocks if b.kind == "verse"], ["1", "2"])
        self.assertEqual([b.cue for b in parsed.blocks], [None, None, "back", None, ""])
        self.assertTrue(parsed.has_chords)
        self.assertEqual(parsed.first_chord, "D")

    def test_lines_outside_sections_form_stanzas_split_by_blank_lines(self):
        parsed = song("{title: T}\none\ntwo\n\nthree\n")
        self.assertEqual([b.kind for b in parsed.blocks], ["plain", "plain"])
        self.assertEqual([len(b.lines) for b in parsed.blocks], [2, 1])
        self.assertFalse(parsed.has_chords)

    def test_hash_lines_and_other_apps_metadata_are_ignored(self):
        parsed = song("# a note\n{title: T}\n{artist: Someone}\n{tempo: 90}\nline\n")
        self.assertEqual(parsed.warnings, [])
        self.assertEqual(len(parsed.lines), 1)

    def test_custom_verse_label_and_capo(self):
        parsed = song("{title: T}\n{capo: 2}\n{start_of_verse: Last}\nx\n{end_of_verse}\n")
        self.assertEqual(parsed.blocks[0].label, "Last")
        self.assertEqual(parsed.capo, 2)

    def test_mistakes_are_reported_with_file_and_line(self):
        parsed = song(
            "{title: T}\n{start_of_chorus}\na\n{start_of_verse}\nb\n{end_of_chorus}\n{sparkle}\n{capo: x}\n{title T\n"
        )
        joined = "\n".join(parsed.warnings)
        self.assertIn("01-test.cho:4: {start_of_verse} before the previous section was closed", joined)
        self.assertIn("01-test.cho:6: {end_of_chorus} without a matching", joined)
        self.assertIn("01-test.cho:7: unknown directive {sparkle}", joined)
        self.assertIn("01-test.cho:8: capo must be a number", joined)
        self.assertIn("01-test.cho:9: this looks like a broken directive", joined)

    def test_unclosed_section_still_keeps_its_lines(self):
        parsed = song("{title: T}\n{start_of_verse}\nkept\n")
        self.assertIn("never closed", parsed.warnings[0])
        self.assertEqual(parsed.lines[0].text, "kept")

    def test_missing_title_falls_back_to_first_line(self):
        parsed = song("[D]first line\nsecond\n")
        self.assertEqual(parsed.title, "first line")
        self.assertIn("no {title: ...}", parsed.warnings[0])

    def test_file_name_must_carry_number_and_name(self):
        for bad in ("song.cho", "1.cho", "01_Song.cho", "01-Song.cho"):
            with self.assertRaises(build.SongError, msg=bad):
                song("{title: T}\nx\n", name=bad)


class CheckTest(unittest.TestCase):
    def test_letters_split_only_where_a_chord_may_go(self):
        self.assertEqual(build.letters(f"ಕ್ರಿಸ್{ZWNJ}ಮಸ್"), ["ಕ್ರಿ", f"ಸ್{ZWNJ}", "ಮ", "ಸ್"])
        self.assertEqual(build.letters(f"ತೋರ{ZWJ}್ಯಾನು"), ["ತೋ", f"ರ{ZWJ}್ಯಾ", "ನು"])
        self.assertEqual(build.letters("ದಿನದಲ್ಲಿ"), ["ದಿ", "ನ", "ದ", "ಲ್ಲಿ"])
        self.assertEqual(build.letters("Hi"), ["H", "i"])
        self.assertEqual(build.letters(""), [])

    def test_invisible_characters_warn(self):
        for bad, expected in (
            ("ಯೇಸು\u200bಕ್ರಿಸ್ತ", "invisible character U+200B"),
            ("ಯೇಸು\u00a0ಕ್ರಿಸ್ತ", "no-break space"),
            ("ಯೇಸು\tಕ್ರಿಸ್ತ", "tab character"),
            (f"ಯೇಸು{ZWNJ} ಕ್ರಿಸ್ತ", "invisible joiner U+200C"),
            ("ಯೇಸು\ufeff", "invisible character U+FEFF"),
        ):
            parsed = song(f"{{title: T}}\n{bad}\n")
            self.assertEqual(len(parsed.warnings), 1, bad)
            self.assertIn(f"01-test.cho:2: {expected}", parsed.warnings[0])

    def test_joiners_next_to_a_virama_are_fine(self):
        parsed = song(f"{{title: T}}\nಕ್ರಿಸ್{ZWNJ}ಮಸ್ ತೋರ{ZWJ}್ಯಾನು\n")
        self.assertEqual(parsed.warnings, [])

    def test_scan_check_comments_are_collected_as_notes(self):
        parsed = song("{title: T}\n# plain comment\n# Scan check: B could be Bm.\n# It is smudged.\n\n# another comment\nx\n")
        self.assertEqual(parsed.notes, ["01-test.cho:3: Scan check: B could be Bm. It is smudged."])
        self.assertEqual(parsed.warnings, [])

    def hints(self, key: str, chords: str) -> list[str]:
        line = "".join(f"[{chord}]x " for chord in chords.split())
        return build.key_hints(song(f"{{title: T}}\n{{key: {key}}}\n{line}\n"))

    def test_chords_of_the_key_give_no_hints(self):
        self.assertEqual(self.hints("D", "D Em F#m G A A7 Bm C#dim Dsus4 D/F# Gmaj7 Asus"), [])
        self.assertEqual(self.hints("Em", "Em F#dim G Am Bm B B7 C D Em7"), [])
        self.assertEqual(self.hints("Bb", "Bb Cm Dm Eb F Gm"), [])

    def test_chords_outside_the_key_give_one_hint_each(self):
        hints = self.hints("D", "D F# G F# C")
        self.assertEqual(len(hints), 2)
        self.assertIn("01-test.cho:3: [F#] is unusual in the key of D (F#m is the usual chord on that note), used 2 times", hints[0])
        self.assertIn("[C] is unusual in the key of D (its root note is not in that key)", hints[1])
        self.assertIn("Bm or B is the usual chord", self.hints("Em", "Bdim")[0])

    def test_no_key_means_no_hints(self):
        self.assertEqual(build.key_hints(song("{title: T}\n[F#]x [C]y\n")), [])
        self.assertEqual(self.hints("H", "F#"), [])

    def test_duplicates_are_found_by_their_opening_words(self):
        first = song("{title: A}\n[D]ಆ ಒಂದು ದಿನದಲ್ಲಿ ಆ ಒಂದು ಬೆಳಕಿನಲ್ಲಿ\nಬೇತ್ಲೆಹೇಮಿನಲ್ಲಿ ಯೇಸು ಜನಿಸಿದನು\n", "01-one.cho")
        again = song("{title: B}\nಆ ಒಂದು ದಿನದಲ್ಲಿ, ಆ ಒಂದು ಬೆಳಕಿನಲ್ಲಿ\nಬೇತ್ಲೆಹೇಮಿನಲ್ಲಿ ಯೇಸು ಜನಿಸಿದನು (2)\nextra\n", "02-two.cho")
        other = song("{title: C}\nಜಯ ಜಯ ಮೆಸ್ಸೀಯನಿಗೆ ಜಯ ಜಯ ಹೊಸ್ಸೀಯನಿಗೆ\nಈ ಶುಭ ದಿನದೊಳ್ ದಾವೀದ ಪುರದೊಳ್\n", "03-three.cho")
        self.assertEqual(build.find_duplicates([first, again, other]), [(first, again)])

    def test_bundled_songs_have_no_duplicates(self):
        self.assertEqual(build.find_duplicates(build.load_songs()), [])

    def test_check_command_fails_only_on_warnings(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("builtins.print") as printed:
            good = Path(tmp, "01-good.cho")
            good.write_text("{title: T}\n{key: D}\n# Scan check: unsure\n[D]one [F#]two\n", encoding="utf-8")
            bad = Path(tmp, "02-bad.cho")
            bad.write_text("{title: T}\nದ[G]ಿನ\n", encoding="utf-8")
            self.assertEqual(build.check([str(good)]), 0)
            lines = [call.args[0] for call in printed.call_args_list]
            self.assertTrue(any(line.startswith("hint: 01-good.cho:4: [F#]") for line in lines))
            self.assertTrue(any(line.startswith("note: 01-good.cho:3: Scan check") for line in lines))
            self.assertEqual(build.check([str(good), str(bad)]), 1)
            with self.assertRaises(build.SongError):
                build.check([str(Path(tmp, "missing.cho"))])

    def test_check_command_passes_on_the_bundled_songs(self):
        with mock.patch("builtins.print"):
            self.assertEqual(build.check([]), 0)


class RenderTest(unittest.TestCase):
    def render(self, raw: str) -> str:
        return build.render_line(build.parse_line(raw)[0])

    def test_line_without_chords_is_plain_text(self):
        self.assertEqual(self.render("ಲೋಕದ ರಕ್ಷಕ"), '<div class="ln">ಲೋಕದ ರಕ್ಷಕ</div>')

    def test_text_is_escaped(self):
        self.assertIn("a &lt;b&gt; &amp; c", self.render("a <b> & c"))

    def test_chord_change_inside_a_word_keeps_the_word_together(self):
        out = self.render("ದಿನದ[G]ಲ್ಲಿ ಯೇಸು")
        self.assertIn('<span class="w">ದಿನದ<span class="sg fit"><span class="ch" data-c="G">G</span>', out)
        self.assertTrue(out.endswith("</span></span> ಯೇಸು</div>"))
        self.assertIn('class="ln hc"', out)

    def test_chord_only_line_and_trailing_chords(self):
        self.assertIn('class="ln hc co"', self.render("[E] [A]"))
        trailing = self.render("ವಾರ್ತೆಯಾ [Bm] [D]")
        self.assertEqual(trailing.count('class="sg e"'), 2)
        self.assertEqual(trailing.count("&nbsp;"), 2)

    def test_repeat_badge(self):
        out = self.render("ಹಾಡೋಣ (2)")
        self.assertIn("&times;2", out)
        self.assertIn("repeat 2 times", out)

    def test_chord_floats_only_when_there_is_room_before_the_next_chord(self):
        # Wide chord, one narrow syllable, but plenty of lyric before the line ends.
        self.assertTrue(build.chord_fits("Em", "ದ ರಕ್ಷಕನು", is_last=True))
        self.assertTrue(build.chord_fits("Em", "ದ ರಕ್ಷಕನು", is_last=False))
        # Next chord follows almost immediately, so this one must keep its own width.
        self.assertFalse(build.chord_fits("Am", "ವ ", is_last=False))
        self.assertFalse(build.chord_fits("Bm", " ", is_last=False))
        # A chord with no lyric under it can never float.
        self.assertFalse(build.chord_fits("D", "", is_last=True))

    def test_lyric_width_ignores_vowel_signs_and_stacked_consonants(self):
        self.assertAlmostEqual(build.lyric_width("ಕ"), build.lyric_width("ಕಿ"))
        self.assertAlmostEqual(build.lyric_width("ಲ"), build.lyric_width("ಲ್ಲಿ"))
        self.assertGreater(build.lyric_width("ಕ ಕ"), build.lyric_width("ಕಕ"))

    def test_search_text_is_lowercase_and_free_of_joiners(self):
        self.assertEqual(build.searchable(f"  ಕ್ರಿಸ್{ZWNJ}ಮಸ್   Silent NIGHT "), "ಕ್ರಿಸ್ಮಸ್ silent night")

    def test_two_csi_references_share_one_numbered_song(self):
        entry = song("{title: ಆರಾಧನೆ}\n{meta: csi 6 29}\nಆರಾಧನೆ", "30-aradhane.cho")
        article = build.render_song(entry, build.load_config())
        self.assertIn('id="song-30"', article)
        self.assertIn('data-csi="6 29"', article)
        self.assertNotIn("CSI 6", article)
        self.assertNotIn('<p class="sst">', article)
        self.assertIn("aradhane", article)


class BookTest(unittest.TestCase):
    def test_every_bundled_song_parses_without_warnings(self):
        songs = build.load_songs()
        self.assertGreater(len(songs), 0)
        self.assertEqual([w for s in songs for w in s.warnings], [])
        numbers = [s.number for s in songs]
        self.assertEqual(numbers, sorted(set(numbers)))

    def test_template_is_a_valid_song(self):
        parsed = song(build.TEMPLATE.read_text(encoding="utf-8"), name="99-template.cho")
        self.assertEqual(parsed.warnings, [])
        self.assertTrue(parsed.has_chords)
        self.assertEqual([b.kind for b in parsed.blocks], ["chorus", "verse", "verse"])

    def test_book_contains_every_song_and_no_unfilled_placeholders(self):
        songs = build.load_songs()
        page = build.render_book(songs, build.load_config())
        for s in songs:
            self.assertIn(f'id="song-{s.number}"', page)
            self.assertIn(f'href="#song-{s.number}"', page)
        self.assertNotRegex(page, r"\{\{\w+\}\}")
        self.assertNotIn(".woff2)", page)  # fonts are embedded, not linked
        self.assertIn("data:font/woff2;base64,", page)

    def test_duplicate_song_numbers_are_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("03-one.cho", "03-two.cho"):
                Path(tmp, name).write_text("{title: T}\nx\n", encoding="utf-8")
            with self.assertRaises(build.SongError):
                build.load_songs(Path(tmp))

    def test_new_song_takes_the_next_number_and_ignores_the_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            songs_dir = Path(tmp, "songs")
            songs_dir.mkdir()
            Path(songs_dir, "_template.cho").write_text(build.TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
            Path(songs_dir, "07-old.cho").write_text("{title: T}\nx\n", encoding="utf-8")
            with mock.patch.multiple(
                build, ROOT=Path(tmp), SONGS_DIR=songs_dir, TEMPLATE=songs_dir / "_template.cho"
            ), mock.patch("builtins.print"):
                self.assertEqual(build.new_song("Silent Night!"), 0)
            created = songs_dir / "08-silent-night.cho"
            self.assertTrue(created.exists())
            self.assertEqual(song(created.read_text(encoding="utf-8"), name=created.name).warnings, [])


if __name__ == "__main__":
    unittest.main()
