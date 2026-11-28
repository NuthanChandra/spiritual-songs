#!/usr/bin/env python3
"""Build songbook.html from the ChordPro song files in songs/.

Usage:
    python3 build.py                 build songbook.html
    python3 build.py --strict        same, but fail if any song has a warning
    python3 build.py new my-song     start a new song from songs/_template.cho
    python3 build.py pdf             build, then save songbook.pdf (needs Chrome, Chromium or Edge)
    python3 build.py check [FILE..]  lint the songs (or just the given files) without building
    python3 build.py letters TEXT    show where chords may go in a word: between letters, never inside one

Only the Python standard library is used (Python 3.11 or newer).
"""

from __future__ import annotations

import argparse
import base64
import difflib
import html
import itertools
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SONGS_DIR = ROOT / "songs"
THEME_DIR = ROOT / "theme"
TEMPLATE = SONGS_DIR / "_template.cho"
OUTPUT = ROOT / "songbook.html"
PDF = ROOT / "songbook.pdf"
CONFIG = ROOT / "songbook.toml"

DEFAULTS = {
    "id": ROOT.name,
    "title": "Songbook",
    "subtitle": "",
    "language": "en",
    "song_label": "Song",
    "songs_label": "songs",
    "index_title": "Contents",
    "chorus_label": "Chorus",
}

ZWNJ, ZWJ = "\u200c", "\u200d"

DIRECTIVE = re.compile(r"^\{\s*([A-Za-z_]+)\s*(?::\s*(.*?))?\s*\}$")
CHORD_TOKEN = re.compile(r"\[([^\[\]]*)\]")
REPEAT = re.compile(r"\s*\((\d+)\)\s*$")
# A root note, an optional quality (m, maj7, sus4, 7b5, ...), and an optional second
# chord or bass note after a slash: D, F#m, Bb, Gsus4, Am7b5, D/F#, D/Bm.
_CHORD = r"[A-G][#b]?(?:maj|min|dim|aug|sus|add|m|M|\+|-)?\d*(?:(?:maj|sus|add|b|#|\+|-)\d+)*"
CHORD_OK = re.compile(rf"^{_CHORD}(?:/{_CHORD})?$")
FILE_NAME = re.compile(r"^(\d+)-([a-z0-9]+(?:-[a-z0-9]+)*)$")
# A private "# Scan check: ..." line records a reading of the source that could go
# more than one way. `check` lists these so they are not forgotten.
SCAN_NOTE = re.compile(r"^#\s*scan check\b", re.IGNORECASE)

ALIASES = {
    "t": "title",
    "st": "subtitle",
    "c": "comment",
    "soc": "start_of_chorus",
    "eoc": "end_of_chorus",
    "sov": "start_of_verse",
    "eov": "end_of_verse",
    "sob": "start_of_bridge",
    "eob": "end_of_bridge",
}
SECTIONS = ("chorus", "verse", "bridge")
# Standard ChordPro metadata this songbook does not display. Accepted silently
# so song files written for other ChordPro apps build without noise.
IGNORED = {
    "artist", "composer", "lyricist", "copyright", "album", "year",
    "tempo", "time", "duration", "meta", "sorttitle",
}


class SongError(Exception):
    """A problem that makes the songbook impossible to build."""


@dataclass
class Line:
    """One lyric line: (chord or None, lyric text) pairs plus a repeat count."""

    segments: list[tuple[str | None, str]]
    repeat: int | None = None

    @property
    def chords(self) -> list[str]:
        return [chord for chord, _ in self.segments if chord]

    @property
    def text(self) -> str:
        return "".join(text for _, text in self.segments)


@dataclass
class Block:
    kind: str  # chorus | verse | bridge | plain | note
    lines: list[Line] = field(default_factory=list)
    label: str = ""  # verse number, or a custom label from the song file
    cue: str | None = None  # "back to the chorus" cue; "" means the default label
    text: str = ""  # note text


@dataclass
class Song:
    number: int
    slug: str
    source: str
    title: str = ""
    subtitle: str = ""
    key: str = ""
    capo: int = 0
    csi_numbers: list[int] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # "# Scan check" comments
    chord_lines: list[tuple[int, str]] = field(default_factory=list)  # (line number, chord)

    @property
    def lines(self) -> list[Line]:
        return [line for block in self.blocks for line in block.lines]

    @property
    def has_chords(self) -> bool:
        return any(line.chords for line in self.lines)

    @property
    def first_chord(self) -> str:
        return next((chord for line in self.lines for chord in line.chords), "")


# ---------------------------------------------------------------- parsing --


def splits_cluster(before: str, after: str) -> bool:
    """True if a chord placed between these two strings would cut a letter in half.

    Indic scripts build one visible letter from several code points (a consonant,
    a joiner, a vowel sign). A chord has to sit between letters, never inside one.
    """
    if not before or not after:
        return False
    prev, nxt = before[-1], after[0]
    if unicodedata.category(nxt) in ("Mn", "Mc", "Me") or nxt in (ZWNJ, ZWJ):
        return True
    return unicodedata.combining(prev) == 9 or prev == ZWJ  # 9 = virama


def letters(text: str) -> list[str]:
    """Split text into visible letters. A chord may go between any two of them."""
    parts: list[str] = []
    start = 0
    for index in range(1, len(text)):
        if not splits_cluster(text[start:index], text[index:]):
            parts.append(text[start:index])
            start = index
    if text:
        parts.append(text[start:])
    return parts


def hidden_characters(line: str) -> list[str]:
    """Problems with characters that cannot be seen, which break search and line wrapping."""
    problems: list[str] = []
    for index, char in enumerate(line):
        code = f"U+{ord(char):04X}"
        if char in (ZWNJ, ZWJ):
            # A joiner only means something next to a virama, where it picks the letter shape.
            around = line[max(index - 1, 0) : index] + line[index + 1 : index + 2]
            if not any(unicodedata.combining(near) == 9 for near in around):
                problems.append(f"invisible joiner {code} that is not next to a virama, delete it")
        elif char == "\u00a0":
            problems.append(f"no-break space {code}, replace it with a normal space")
        elif char == "\t":
            problems.append("tab character, replace it with a space")
        elif unicodedata.category(char) in ("Cf", "Cc", "Co", "Cn"):
            problems.append(f"invisible character {code}, delete it")
    return list(dict.fromkeys(problems))


def parse_line(raw: str) -> tuple[Line, list[str]]:
    warnings: list[str] = []
    repeat = None
    match = REPEAT.search(raw)
    if match:
        repeat = int(match.group(1))
        raw = raw[: match.start()]

    segments: list[tuple[str | None, str]] = []
    chord: str | None = None
    pos = 0
    for match in CHORD_TOKEN.finditer(raw):
        text = raw[pos : match.start()]
        if text or chord:
            segments.append((chord, text))
        chord = match.group(1).strip() or None
        if chord is None:
            warnings.append("empty chord []")
        elif not CHORD_OK.match(chord):
            warnings.append(f"[{chord}] does not look like a chord, so it will not transpose")
        pos = match.end()
    tail = raw[pos:]
    if tail or chord:
        segments.append((chord, tail))

    seen = ""
    for chord, text in segments:
        if chord and splits_cluster(seen, text):
            warnings.append(
                f"[{chord}] sits inside a letter ({seen[-2:]}|{text[:2]}), move it to a letter boundary"
            )
        seen += text
    return Line(segments, repeat), warnings


def parse_song(source: str, text: str) -> Song:
    """Parse one ChordPro file. `source` is its file name, for example 03-silent-night.cho."""
    stem = source.rsplit(".", 1)[0]
    match = FILE_NAME.match(stem)
    if not match:
        raise SongError(
            f"{source}: name the file like 17-my-song.cho (number, then lowercase words joined by hyphens)"
        )
    song = Song(number=int(match.group(1)), slug=match.group(2), source=source)
    current: Block | None = None
    explicit = False  # True while inside a {start_of_...} section

    def warn(line_no: int, message: str) -> None:
        song.warnings.append(f"{source}:{line_no}: {message}")

    def close() -> None:
        nonlocal current, explicit
        if current is not None and (current.lines or current.kind == "note"):
            song.blocks.append(current)
        current, explicit = None, False

    in_note = False  # True while reading the lines of one "# Scan check" comment
    for line_no, raw in enumerate(text.lstrip("\ufeff").splitlines(), start=1):
        line = raw.strip()
        if line.startswith("#"):
            if SCAN_NOTE.match(line):
                song.notes.append(f"{source}:{line_no}: {line.lstrip('#').strip()}")
                in_note = True
            elif in_note:
                song.notes[-1] += " " + line.lstrip("#").strip()
            continue
        in_note = False
        if not line:
            if not explicit:
                close()
            continue
        for problem in hidden_characters(line):
            warn(line_no, problem)

        directive = DIRECTIVE.match(line)
        if directive:
            name = ALIASES.get(directive.group(1).lower(), directive.group(1).lower())
            arg = (directive.group(2) or "").strip()
            if name in ("title", "subtitle", "key"):
                setattr(song, name, arg)
            elif name == "meta" and arg.startswith("csi "):
                numbers = arg.split()[1:]
                if all(n.isascii() and n.isdigit() and int(n) > 0 for n in numbers):
                    song.csi_numbers.extend(int(n) for n in numbers)
                else:
                    warn(line_no, "CSI references must be positive song numbers")
            elif name == "capo":
                if arg.isdigit() and int(arg) < 12:
                    song.capo = int(arg)
                else:
                    warn(line_no, f"capo must be a number from 0 to 11, got {arg!r}")
            elif name.startswith("start_of_") and name[9:] in SECTIONS:
                if explicit:
                    warn(line_no, f"{{{name}}} before the previous section was closed")
                close()
                current, explicit = Block(kind=name[9:], label=arg), True
            elif name.startswith("end_of_") and name[7:] in SECTIONS:
                if not explicit or current is None or current.kind != name[7:]:
                    warn(line_no, f"{{{name}}} without a matching {{start_of_{name[7:]}}}")
                close()
            elif name == "chorus":
                if explicit:
                    warn(line_no, "{chorus} inside a section, close the section first")
                close()
                if song.blocks:
                    song.blocks[-1].cue = arg
                else:
                    warn(line_no, "{chorus} has nothing before it to attach to")
            elif name == "comment":
                if not explicit:
                    close()
                    song.blocks.append(Block(kind="note", text=arg))
                else:
                    warn(line_no, "{comment} inside a section is not supported, move it outside")
            elif name not in IGNORED:
                warn(line_no, f"unknown directive {{{name}}}")
            continue

        if line.startswith("{") or line.endswith("}"):
            warn(line_no, f"this looks like a broken directive: {line}")
        if current is None:
            current, explicit = Block(kind="plain"), False
        parsed, problems = parse_line(line)
        for problem in problems:
            warn(line_no, problem)
        song.chord_lines.extend((line_no, chord) for chord in parsed.chords)
        current.lines.append(parsed)

    if explicit and current is not None:
        song.warnings.append(f"{source}: {{start_of_{current.kind}}} is never closed")
    close()

    verse_no = 0
    for block in song.blocks:
        if block.kind == "verse":
            verse_no += 1
            block.label = block.label or str(verse_no)
    if not song.title:
        song.warnings.append(f"{source}: no {{title: ...}}, using the first line instead")
        song.title = next((line.text.strip() for line in song.lines), stem)
    if not song.lines:
        song.warnings.append(f"{source}: the song has no lyrics")
    return song


def load_songs(directory: Path | None = None) -> list[Song]:
    songs = [
        parse_song(path.name, path.read_text(encoding="utf-8"))
        for path in sorted((directory or SONGS_DIR).glob("*.cho"))
        if not path.name.startswith("_")
    ]
    songs.sort(key=lambda song: song.number)
    for a, b in itertools.pairwise(songs):
        if a.number == b.number:
            raise SongError(f"{a.source} and {b.source} both use song number {a.number}")
    return songs


# ----------------------------------------------------------------- checks --

PITCH = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
CHORD_ROOT = re.compile(r"^([A-G])([#b]?)(.*)$")
# Semitones above the key note, and the kinds of chord that normally sit there.
MAJOR_KEY = {0: ("",), 2: ("m",), 4: ("m",), 5: ("",), 7: ("",), 9: ("m",), 11: ("dim",)}
MINOR_KEY = {0: ("m",), 2: ("dim",), 3: ("",), 5: ("m",), 7: ("m", ""), 8: ("",), 10: ("",)}


def chord_shape(chord: str) -> tuple[int, str, str] | None:
    """(pitch 0-11, root name, kind) of a chord; kind is "", "m", "dim" or "open"."""
    match = CHORD_ROOT.match(chord.split("/")[0])
    if not match:
        return None
    letter, accidental, rest = match.groups()
    pitch = (PITCH[letter] + {"#": 1, "b": -1, "": 0}[accidental]) % 12
    if rest.startswith("dim"):
        kind = "dim"
    elif rest.startswith(("min", "-")) or (rest.startswith("m") and not rest.startswith("maj")):
        kind = "m"
    elif rest.startswith(("sus", "5")):
        kind = "open"  # neither major nor minor, so it fits either
    else:
        kind = ""
    return pitch, letter + accidental, kind


def key_hints(song: Song) -> list[str]:
    """Chords that are unusual for the song's key.

    Not mistakes as such, since songs do borrow chords, but in a transcription the
    odd chord out is the first one to look at again: F# where the key has F#m is
    more often a missed "m" than a borrowed chord.
    """
    key = chord_shape(song.key) if CHORD_OK.match(song.key) and "/" not in song.key else None
    if key is None or key[2] not in ("", "m"):
        return []
    scale = MINOR_KEY if key[2] == "m" else MAJOR_KEY
    found: dict[str, tuple[int, int, str]] = {}  # chord -> (first line, times used, what to say)
    for line_no, chord in song.chord_lines:
        shape = chord_shape(chord)
        if shape is None:
            continue
        pitch, root, kind = shape
        usual = scale.get((pitch - key[0]) % 12)
        if usual is None:
            advice = "its root note is not in that key"
        elif kind not in usual and kind != "open":
            advice = f"{' or '.join(root + suffix for suffix in usual)} is the usual chord on that note"
        else:
            continue
        first, count, _ = found.get(chord, (line_no, 0, ""))
        found[chord] = (first, count + 1, advice)
    return [
        f"{song.source}:{line_no}: [{chord}] is unusual in the key of {song.key} ({advice})"
        + (f", used {count} times" if count > 1 else "")
        for chord, (line_no, count, advice) in found.items()
    ]


def fingerprint(song: Song) -> str:
    """The opening of the lyrics with everything but the letters removed."""
    text = unicodedata.normalize("NFC", "".join(line.text for line in song.lines))
    return "".join(char for char in text.lower() if unicodedata.category(char)[0] in "LMN")[:120]


def find_duplicates(songs: list[Song]) -> list[tuple[Song, Song]]:
    """Pairs of songs that open with (almost) the same words."""
    prints = [(song, fingerprint(song)) for song in songs]
    pairs = []
    for index, (a, text_a) in enumerate(prints):
        for b, text_b in prints[index + 1 :]:
            long_enough = len(text_a) >= 20 and len(text_b) >= 20
            if long_enough and difflib.SequenceMatcher(None, text_a, text_b, autojunk=False).ratio() >= 0.8:
                pairs.append((a, b))
    return pairs


# -------------------------------------------------------------- rendering --


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def icon(name: str) -> str:
    return f'<svg class="ic" aria-hidden="true"><use href="#i-{name}"/></svg>'


def searchable(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower().replace(ZWNJ, "").replace(ZWJ, "")
    return " ".join(text.split())


def lyric_width(text: str) -> float:
    """Rough width of some lyric text in em, good enough to tell if a chord fits above it."""
    width = 0.0
    previous = ""
    for char in text:
        if char.isspace():
            width += 0.4
        elif unicodedata.category(char)[0] in "MC" or (previous and unicodedata.combining(previous) == 9):
            pass  # vowel signs, joiners and stacked consonants add little or no width
        else:
            width += 0.5 if ord(char) < 0x250 else 0.8
        previous = char
    return width


def chord_fits(chord: str, text: str, is_last: bool) -> bool:
    """True if the chord can sit above its lyric without reaching the next chord.

    A chord that fits is drawn without taking up any width of its own, so a wide
    chord over a narrow syllable does not push the following lyrics away. The
    estimate leaves room for the chord growing by a letter when transposed (A to Bb).
    """
    if is_last:
        return bool(text.strip())
    chord_width = 0.74 * (0.62 * (len(chord) + 1 + chord.count("/")) + 0.5)
    return lyric_width(text) >= chord_width


def render_line(line: Line) -> str:
    # Split into words so a word never wraps in the middle, even when a chord
    # change falls inside it.
    last_chord = max((i for i, (chord, _) in enumerate(line.segments) if chord), default=-1)
    words: list[list[tuple[str | None, str, bool]]] = []
    word: list[tuple[str | None, str, bool]] = []
    for index, (chord, text) in enumerate(line.segments):
        fits = bool(chord) and chord_fits(chord, text, index == last_chord)
        for i, part in enumerate(re.split(r"(\s+)", text)):
            if i == 0:
                if part or chord:
                    word.append((chord, part, fits))
            elif part.isspace():
                if word:
                    words.append(word)
                word = []
            elif part:
                word.append((None, part, False))
    if word:
        words.append(word)

    rendered = []
    for word in words:
        if not any(chord for chord, _, _ in word):
            rendered.append(esc("".join(text for _, text, _ in word)))
            continue
        parts = []
        for chord, text, fits in word:
            if chord:
                kind = (" fit" if fits else "") + ("" if text else " e")
                parts.append(
                    f'<span class="sg{kind}"><span class="ch" data-c="{esc(chord)}">{esc(chord)}</span>'
                    f'<span class="ly">{esc(text) or "&nbsp;"}</span></span>'
                )
            else:
                parts.append(esc(text))
        rendered.append(f'<span class="w">{"".join(parts)}</span>')

    classes = "ln"
    if line.chords:
        classes += " hc" if line.text.strip() else " hc co"
    repeat = ""
    if line.repeat:
        repeat = (
            f' <span class="rp" title="Repeat {line.repeat} times">'
            f'<span aria-hidden="true">&times;{line.repeat}</span>'
            f'<span class="sr">repeat {line.repeat} times</span></span>'
        )
    return f'<div class="{classes}">{" ".join(rendered)}{repeat}</div>'


def render_block(block: Block, config: dict) -> str:
    if block.kind == "note":
        return f'<p class="note">{esc(block.text)}</p>'
    label = f'<span class="vn">{esc(block.label)}</span>' if block.kind == "verse" else ""
    cue = ""
    if block.cue is not None:
        cue = f'<div class="cue">{icon("return")}<span>{esc(block.cue or config["chorus_label"])}</span></div>'
    lines = "".join(render_line(line) for line in block.lines)
    return f'<div class="bk {block.kind}">{label}<div class="ls">{lines}{cue}</div></div>'


def stepper(kind: str, label: str, down: str, up: str) -> str:
    return (
        f'<span class="stp" role="group" aria-label="{label}"><span class="stp-l">{label}</span>'
        f'<button type="button" data-act="{kind}-" aria-label="{down}">&minus;</button>'
        f'<output class="{kind}v">0</output>'
        f'<button type="button" data-act="{kind}+" aria-label="{up}">+</button></span>'
    )


def render_song(song: Song, config: dict) -> str:
    tools = ""
    if song.has_chords:
        key = (
            f'<span class="tag"><span class="screen-label">Sounds in</span><span class="po">Key</span> '
            f'<b class="keyv">{esc(song.key)}</b></span>' if song.key else ""
        )
        tools = (
            '<div class="tools" lang="en">'
            + stepper("t", "Shape key" if song.key else "Transpose", "Lower chord shapes a semitone", "Raise chord shapes a semitone")
            + stepper("c", "Capo fret", "Capo down a fret", "Capo up a fret")
            + key + '<span class="tag po capotag" hidden>Capo <b class="capov">0</b></span>'
            + '<button type="button" class="reset" data-act="reset" hidden>Reset</button></div>'
        )
    lyrics = " ".join(line.text for line in song.lines)
    query = searchable(f"{song.title} {song.slug.replace('-', ' ')} {song.subtitle} {lyrics}")
    subtitle = f'<p class="sst">{esc(song.subtitle)}</p>' if song.subtitle else ""
    csi = ' data-csi="' + " ".join(map(str, song.csi_numbers)) + '"' if song.csi_numbers else ""
    body = "".join(render_block(block, config) for block in song.blocks)
    return (
        f'<article class="song" id="song-{song.number}" data-n="{song.number}" data-q="{esc(query)}"{csi}'
        f' data-key="{esc(song.key or song.first_chord)}" data-capo="{song.capo}"{" data-keyed" if song.key else ""}>'
        f'<header class="sh"><div class="sh-main"><span class="badge">{esc(config["song_label"])} <b>{song.number}</b></span>'
        f'<div><h2 class="st">{esc(song.title)}</h2>{subtitle}</div></div>{tools}</header>'
        f'<div class="body">{body}</div>'
        f'<footer class="sf"><a href="#top">{icon("up")}{esc(config["index_title"])}</a></footer></article>'
    )


def render_toc(songs: list[Song], config: dict) -> str:
    items = "".join(
        f'<li data-n="{song.number}"><a href="#song-{song.number}"><span class="tn">{song.number}</span>'
        f'<span class="tt">{esc(song.title)}</span>'
        + (f'<span class="tc" title="Has chords">{icon("note")}<span class="sr">has chords</span></span>' if song.has_chords else "")
        + "</a></li>"
        for song in songs
    )
    return f'<nav class="toc" aria-labelledby="toc-h"><h2 id="toc-h">{esc(config["index_title"])}</h2><ol>{items}</ol></nav>'


def inline_fonts(css: str, fonts_dir: Path) -> str:
    """Replace url(name.woff2) with a data URI so the page works as a single file."""

    def embed(match: re.Match) -> str:
        data = base64.b64encode((fonts_dir / match.group(1)).read_bytes()).decode("ascii")
        return f"url(data:font/woff2;base64,{data})"

    return re.sub(r"url\(([\w.-]+\.woff2)\)", embed, css)


def render_book(songs: list[Song], config: dict) -> str:
    fonts_css = THEME_DIR / "fonts" / "fonts.css"
    css = inline_fonts(fonts_css.read_text(encoding="utf-8"), fonts_css.parent) if fonts_css.exists() else ""
    css += (THEME_DIR / "songbook.css").read_text(encoding="utf-8")
    values = {
        "lang": esc(config["language"]),
        "id": esc(config["id"]),
        "title": esc(config["title"]),
        "subtitle": esc(config["subtitle"]),
        "count": f'{len(songs)} {esc(config["songs_label"])}',
        "css": css,
        "js": (THEME_DIR / "songbook.js").read_text(encoding="utf-8"),
        "toc": render_toc(songs, config),
        "songs": "".join(render_song(song, config) for song in songs),
    }
    page = (THEME_DIR / "page.html").read_text(encoding="utf-8")
    return re.sub(r"\{\{(\w+)\}\}", lambda match: values[match.group(1)], page)


# -------------------------------------------------------------------- cli --


def load_config() -> dict:
    config = dict(DEFAULTS)
    if CONFIG.exists():
        loaded = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
        unknown = sorted(set(loaded) - set(DEFAULTS))
        if unknown:
            raise SongError(f"{CONFIG.name}: unknown setting(s): {', '.join(unknown)}")
        config.update({key: str(value) for key, value in loaded.items()})
    return config


def build(strict: bool) -> int:
    songs = load_songs()
    if not songs:
        raise SongError(f"no song files found in {SONGS_DIR}")
    warnings = [warning for song in songs for warning in song.warnings]
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if strict and warnings:
        print(f"{len(warnings)} warning(s), not building because of --strict", file=sys.stderr)
        return 1
    OUTPUT.write_text(render_book(songs, load_config()), encoding="utf-8")
    with_chords = sum(song.has_chords for song in songs)
    print(f"Built {OUTPUT.name}: {len(songs)} songs, {with_chords} with chords, {len(warnings)} warning(s).")
    return 0


def new_song(name: str) -> int:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise SongError("give the song a short name in English letters, for example: silent-night")
    songs = load_songs()
    number = max((song.number for song in songs), default=0) + 1
    path = SONGS_DIR / f"{number:02d}-{slug}.cho"
    path.write_text(TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Created {path.relative_to(ROOT)} as song {number}.")
    print("Fill it in, then run: python3 build.py")
    return 0


def check(files: list[str]) -> int:
    """Lint song files without building. With no files, lint every song in songs/."""
    book = load_songs()
    if files:
        paths = [Path(name) for name in files]
        missing = [str(path) for path in paths if not path.is_file()]
        if missing:
            raise SongError(f"no such file: {', '.join(missing)}")
        checked = [parse_song(path.name, path.read_text(encoding="utf-8")) for path in paths]
        inside = {path.resolve() for path in paths}
        others = [song for song in book if (SONGS_DIR / song.source).resolve() not in inside]
    else:
        checked, others = book, []
    if not checked:
        raise SongError(f"no song files found in {SONGS_DIR}")

    warnings = [warning for song in checked for warning in song.warnings]
    for a, b in find_duplicates(checked + others):
        if a in checked or b in checked:
            warnings.append(f"{a.source} and {b.source} start with the same words, is one a duplicate?")
    hints = [hint for song in checked for hint in key_hints(song)]
    notes = [note for song in checked for note in song.notes]
    for label, lines in (("warning", warnings), ("hint", hints), ("note", notes)):
        for line in lines:
            print(f"{label}: {line}")
    print(
        f"Checked {len(checked)} song(s): {len(warnings)} warning(s), "
        f"{len(hints)} hint(s) worth a second look, {len(notes)} scan-check note(s)."
    )
    return 1 if warnings else 0


def show_letters(text: str) -> int:
    for word in text.split():
        print(" | ".join(letters(word)))
    return 0


BROWSERS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
)


def make_pdf() -> int:
    """Print songbook.html to songbook.pdf with a headless Chromium-family browser."""
    status = build(strict=False)
    if status:
        return status
    browser = next((found for name in BROWSERS if (found := shutil.which(name))), None)
    if browser is None:
        raise SongError(
            "no Chrome, Chromium or Edge found. Open songbook.html in any browser and use Print > Save as PDF instead"
        )
    with tempfile.TemporaryDirectory() as profile:
        result = subprocess.run(
            [
                browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                f"--user-data-dir={profile}", "--virtual-time-budget=5000",
                f"--print-to-pdf={PDF}", OUTPUT.as_uri(),
            ],
            capture_output=True, text=True, timeout=120,
        )
    if result.returncode != 0 or not PDF.exists():
        raise SongError(f"{Path(browser).name} could not print the PDF:\n{result.stderr.strip()[-600:]}")
    print(f"Saved {PDF.name}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the songbook from songs/*.cho.")
    parser.add_argument("--strict", action="store_true", help="fail if any song has a warning")
    commands = parser.add_subparsers(dest="command")
    new = commands.add_parser("new", help="start a new song from the template")
    new.add_argument("name", help="short name in English letters, for example silent-night")
    commands.add_parser("pdf", help="build, then save songbook.pdf using Chrome, Chromium or Edge")
    lint = commands.add_parser("check", help="lint the songs without building")
    lint.add_argument("files", nargs="*", help="song files to check, default: every song in songs/")
    split = commands.add_parser("letters", help="show the letter boundaries where a chord may go")
    split.add_argument("text", help="a word or a line of lyrics")
    args = parser.parse_args(argv)
    try:
        if args.command == "new":
            return new_song(args.name)
        if args.command == "pdf":
            return make_pdf()
        if args.command == "check":
            return check(args.files)
        if args.command == "letters":
            return show_letters(args.text)
        return build(args.strict)
    except SongError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
