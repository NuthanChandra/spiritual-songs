#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "pypdfium2"]
# ///
"""Turn a photo or PDF of printed songs into song files, with a proofreading trail.

Run from this folder. One import is in progress at a time, in _import/.

    python3 scan.py open FILE [FILE ...]     start an import: page images and zoomed tiles
    python3 scan.py crop PAGE L T R B        save a zoomed crop of a page (edges in percent)
    python3 scan.py mark SONG PAGE L T R B   record where draft SONG sits on the scan
    python3 scan.py status                   what the import holds and what is left to do
    python3 scan.py compare                  every difference between the two reads
    python3 scan.py review                   write _import/review.html: scan and song side by side
    python3 scan.py accept                   move the drafts into songs/, rebuild, delete _import/
    python3 scan.py discard                  delete _import/ without adding anything

Reading the scan is done by a person or a vision model, twice and independently:
the first read goes in _import/drafts/NN-name.cho, the second in _import/second/.
`compare` then shows every place the two reads disagree, and `accept` refuses to
add songs to the book until they agree. The scan itself is never kept.

Photos need the pillow package and PDFs also pypdfium2 (`uv run scan.py ...` fetches
both by itself). iPhone HEIC photos are converted with macOS's own `sips`, or with
the pillow-heif package where that is installed.
"""

from __future__ import annotations

import argparse
import difflib
import importlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import build
from build import Line, Song, SongError

WORK = build.ROOT / "_import"
PAGE_LONG_SIDE = 3000  # pixels a stored page is rendered or shrunk to
VIEW_LONG_SIDE = 1568  # pixels a tile or crop is scaled to, so small writing fills the picture
MAX_ENLARGE = 3.0
TILE_OVERLAP = 8.0  # percent of the page each tile reaches into its neighbours
PACKAGES = {"PIL": "pillow", "pypdfium2": "pypdfium2"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".heic", ".heif"}

Region = tuple[int, float, float, float, float]  # page, left, top, right, bottom (percent)


def need(module: str, purpose: str):
    try:
        return importlib.import_module(module)
    except ImportError:
        package = PACKAGES[module.split(".")[0]]
        raise SongError(
            f"{purpose} needs the {package} package. Install it with: python3 -m pip install {package}"
        ) from None


def rel(path: Path) -> str:
    """A path as the user would type it from the songbook folder."""
    try:
        return str(path.relative_to(build.ROOT))
    except ValueError:
        return str(path)


# -------------------------------------------------------------------- job --


def load_job() -> dict:
    path = WORK / "job.json"
    if not path.exists():
        raise SongError("no import in progress. Start one with: python3 scan.py open FILE")
    return json.loads(path.read_text(encoding="utf-8"))


def save_job(job: dict) -> None:
    (WORK / "job.json").write_text(json.dumps(job, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_songs(folder: str) -> dict[int, tuple[Path, Song]]:
    """The song files of one read (drafts or second), by their number within the import."""
    songs: dict[int, tuple[Path, Song]] = {}
    for path in sorted((WORK / folder).glob("*.cho")):
        song = build.parse_song(path.name, path.read_text(encoding="utf-8"))
        if song.number in songs:
            raise SongError(f"{rel(path)} and {rel(songs[song.number][0])} both use number {song.number}")
        songs[song.number] = (path, song)
    return dict(sorted(songs.items()))


def page_info(job: dict, page: int) -> dict:
    if not 1 <= page <= len(job["pages"]):
        raise SongError(f"there is no page {page}, the import has {len(job['pages'])} page(s)")
    return job["pages"][page - 1]


def box(left: float, top: float, right: float, bottom: float) -> tuple[float, float, float, float]:
    if not (0 <= left < right <= 100 and 0 <= top < bottom <= 100):
        raise SongError(
            "a region is LEFT TOP RIGHT BOTTOM in percent of the page, "
            f"for example 0 0 50 40 for the top left. Got {left:g} {top:g} {right:g} {bottom:g}"
        )
    return left, top, right, bottom


def describe(regions: list) -> str:
    return "; ".join(
        f"page {page}: {left:g} {top:g} {right:g} {bottom:g}" for page, left, top, right, bottom in regions
    )


# ----------------------------------------------------------------- images --


def open_heic(path: Path):
    """An iPhone HEIC photo as a Pillow image, by whichever converter this machine has."""
    pil = need("PIL.Image", "reading a scan")
    if importlib.util.find_spec("pillow_heif"):
        importlib.import_module("pillow_heif").register_heif_opener()
        return pil.open(path)
    sips = shutil.which("sips")  # part of macOS
    if sips is None:
        raise SongError(
            f"{path.name} is an iPhone HEIC photo. Export it as JPEG first, "
            "or install the converter: python3 -m pip install pillow-heif"
        )
    with tempfile.TemporaryDirectory() as folder:
        converted = Path(folder) / "photo.jpg"
        result = subprocess.run(
            [sips, "-s", "format", "jpeg", "-s", "formatOptions", "95", str(path), "--out", str(converted)],
            capture_output=True, text=True, timeout=120,
        )
        if not converted.exists():
            raise SongError(
                f"sips could not convert {path.name}: {(result.stderr or result.stdout).strip()[-300:]}\n"
                "sips is not allowed to run inside a sandbox. Run this command outside it, or export the photo as JPEG first"
            )
        with pil.open(converted) as image:
            image.load()
            return image.copy()


def source_pages(path: Path):
    """Yield (image, text layer) for every page of a PDF, or once for a photo."""
    pil = need("PIL.Image", "reading a scan")
    ops = need("PIL.ImageOps", "reading a scan")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        pdfium = need("pypdfium2", "reading a PDF")
        try:
            document = pdfium.PdfDocument(path)
        except pdfium.PdfiumError as error:
            raise SongError(f"{path.name} could not be opened as a PDF ({error})") from None
        try:
            for page in document:
                # A text layer, where the PDF has one, is only a hint: the picture decides.
                text = page.get_textpage().get_text_range().strip()
                yield page.render(scale=PAGE_LONG_SIDE / max(page.get_size())).to_pil().convert("RGB"), text
        finally:
            document.close()
    elif suffix in IMAGE_TYPES:
        with open_heic(path) if suffix in (".heic", ".heif") else pil.open(path) as image:
            # Phone photos are often stored sideways with a note saying which way is up.
            yield ops.exif_transpose(image).convert("RGB"), ""
    else:
        raise SongError(f"{path.name}: expected a PDF or a photo ({', '.join(sorted(IMAGE_TYPES))})")


def save_view(image, region: tuple[float, float, float, float], path: Path) -> None:
    """Save one region of a page, scaled so its long side fills the picture."""
    pil = need("PIL.Image", "reading a scan")
    left, top, right, bottom = region
    width, height = image.size
    part = image.crop(
        (round(width * left / 100), round(height * top / 100), round(width * right / 100), round(height * bottom / 100))
    )
    scale = min(VIEW_LONG_SIDE / max(part.size), MAX_ENLARGE)
    if abs(scale - 1) > 0.02:
        part = part.resize((max(1, round(part.width * scale)), max(1, round(part.height * scale))), pil.Resampling.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    part.save(path, quality=90)


def tile_regions(width: int, height: int, grid: tuple[int, int] | None) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Overlapping tiles that cover the page: 2 x 3 for a portrait page, 3 x 2 for landscape."""
    cols, rows = grid or ((2, 3) if height >= width else (3, 2))
    tiles = []
    for row in range(rows):
        for col in range(cols):
            region = (
                max(0.0, 100 * col / cols - TILE_OVERLAP),
                max(0.0, 100 * row / rows - TILE_OVERLAP),
                min(100.0, 100 * (col + 1) / cols + TILE_OVERLAP),
                min(100.0, 100 * (row + 1) / rows + TILE_OVERLAP),
            )
            tiles.append((f"r{row + 1}c{col + 1}", region))
    return tiles


def open_import(files: list[str], rotate: int, grid: tuple[int, int] | None) -> int:
    pil = need("PIL.Image", "reading a scan")
    if WORK.exists():
        raise SongError(
            f"an import is already in progress in {rel(WORK)}/. "
            "Finish it with `python3 scan.py accept`, or drop it with `python3 scan.py discard`"
        )
    paths = [Path(name).expanduser() for name in files]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise SongError(f"no such file: {', '.join(missing)}")

    job: dict = {"sources": [path.name for path in paths], "pages": [], "marks": {}}
    try:
        (WORK / "pages").mkdir(parents=True)
        for path in paths:
            for index, (image, text) in enumerate(source_pages(path), start=1):
                if rotate:
                    image = image.rotate(-rotate, expand=True)  # clockwise, as people say it
                if max(image.size) > PAGE_LONG_SIDE:
                    image.thumbnail((PAGE_LONG_SIDE, PAGE_LONG_SIDE), pil.Resampling.LANCZOS)
                number = len(job["pages"]) + 1
                image.save(WORK / "pages" / f"p{number}.jpg", quality=92)
                if text:
                    (WORK / "pages" / f"p{number}.txt").write_text(text + "\n", encoding="utf-8")
                tiles = tile_regions(*image.size, grid)
                for name, region in tiles:
                    save_view(image, region, WORK / "tiles" / f"p{number}-{name}.jpg")
                job["pages"].append({
                    "file": f"pages/p{number}.jpg", "width": image.width, "height": image.height,
                    "source": path.name, "source_page": index, "has_text": bool(text),
                    "tiles": {name: [round(edge, 1) for edge in region] for name, region in tiles},
                })
        if not job["pages"]:
            raise SongError("the input has no pages")
        for folder in ("drafts", "second"):
            (WORK / folder).mkdir()
        save_job(job)
    except BaseException:
        shutil.rmtree(WORK, ignore_errors=True)
        raise
    return status()


def crop(page: int, region: tuple[float, float, float, float]) -> int:
    pil = need("PIL.Image", "reading a scan")
    info = page_info(load_job(), page)
    name = "p{}_{}.jpg".format(page, "-".join(f"{edge:g}" for edge in region))
    with pil.open(WORK / info["file"]) as image:
        save_view(image, region, WORK / "crops" / name)
    print(rel(WORK / "crops" / name))
    return 0


def mark(song: int, page: int, region: tuple[float, float, float, float], reset: bool) -> int:
    job = load_job()
    page_info(job, page)
    regions = [] if reset else job["marks"].get(str(song), [])
    regions.append([page, *region])
    job["marks"][str(song)] = regions
    save_job(job)
    print(f"Song {song:02d} is at {describe(regions)}.")
    return 0


# ---------------------------------------------------------------- compare --


def squash(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def line_source(line: Line) -> str:
    """A parsed line written back out the way it is typed in a song file."""
    text = "".join((f"[{chord}]" if chord else "") + lyric for chord, lyric in line.segments).strip()
    return f"{text} ({line.repeat})" if line.repeat else text


def chord_spots(line: Line) -> list[tuple[int, str]]:
    """Each chord with the number of letters before it, so spacing does not matter."""
    spots, seen = [], 0
    for chord, lyric in line.segments:
        if chord:
            spots.append((seen, chord))
        seen += len("".join(unicodedata.normalize("NFC", lyric).split()))
    return spots


def labelled_lines(song: Song) -> list[tuple[str, Line]]:
    """Every lyric line with a name a reader can find: "verse 2, line 3"."""
    names = {"plain": "stanza"}
    totals: dict[str, int] = {}
    for block in song.blocks:
        totals[block.kind] = totals.get(block.kind, 0) + 1
    seen: dict[str, int] = {}
    lines = []
    for block in song.blocks:
        seen[block.kind] = seen.get(block.kind, 0) + 1
        name = names.get(block.kind, block.kind)
        if block.kind == "verse":
            name += f" {block.label}"
        elif totals[block.kind] > 1:
            name += f" {seen[block.kind]}"
        lines.extend((f"{name}, line {index}", line) for index, line in enumerate(block.lines, start=1))
    return lines


def spell(text: str) -> str:
    """Text plus its code points, because two different spellings can look the same."""
    return f'"{text}" ({" ".join(f"U+{ord(char):04X}" for char in text)})'


def lyric_gap(first: str, second: str) -> str:
    """The letters where two versions of a line part ways."""
    a, b = build.letters(first), build.letters(second)
    gaps = [
        f"{spell(''.join(a[i1:i2]))} against {spell(''.join(b[j1:j2]))}"
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
        if op != "equal"
    ]
    return "; ".join(gaps[:4]) + (" and more" if len(gaps) > 4 else "")


def compare_songs(first: Song, second: Song) -> list[str]:
    """Every difference between two reads of the same song, in words."""
    found: list[str] = []

    def both(what: str, a: str, b: str, detail: str = "") -> None:
        found.append(f"{what}{': ' + detail if detail else ''}\n      first:  {a}\n      second: {b}")

    if squash(first.title) != squash(second.title):
        both("title", first.title, second.title, lyric_gap(squash(first.title), squash(second.title)))
    if first.key != second.key:
        both("key", first.key or "(none)", second.key or "(none)")
    if first.capo != second.capo:
        both("capo", str(first.capo), str(second.capo))

    def shape(song: Song) -> str:
        return ", ".join(
            f"{block.kind}{'' if block.kind == 'note' else f' of {len(block.lines)}'}"
            + (" + chorus cue" if block.cue is not None else "")
            for block in song.blocks
        )

    if shape(first) != shape(second):
        both("sections", shape(first), shape(second))

    ours, theirs = labelled_lines(first), labelled_lines(second)
    matcher = difflib.SequenceMatcher(
        None, [squash(line.text) for _, line in ours], [squash(line.text) for _, line in theirs], autojunk=False
    )
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            for (label, a), (_, b) in zip(ours[i1:i2], theirs[j1:j2], strict=True):
                if squash(a.text) != squash(b.text):
                    both(f"{label}, lyrics", line_source(a), line_source(b), lyric_gap(squash(a.text), squash(b.text)))
                elif chord_spots(a) != chord_spots(b):
                    both(f"{label}, chords", line_source(a), line_source(b))
                if a.repeat != b.repeat:
                    both(f"{label}, repeat mark", str(a.repeat or "none"), str(b.repeat or "none"))
        else:
            for label, line in ours[i1:i2]:
                found.append(f"{label}, only in the first read:\n      first:  {line_source(line)}")
            for label, line in theirs[j1:j2]:
                found.append(f"{label}, only in the second read:\n      second: {line_source(line)}")
    return found


def compare_reads() -> dict[int, list[str] | None]:
    """Differences per draft song. None means the song has no second read yet."""
    drafts, seconds = read_songs("drafts"), read_songs("second")
    result: dict[int, list[str] | None] = {}
    for number, (_, song) in drafts.items():
        result[number] = compare_songs(song, seconds[number][1]) if number in seconds else None
    for number, (path, _) in seconds.items():
        if number not in drafts:
            result[number] = [f"{rel(path)} has no matching draft in {rel(WORK / 'drafts')}/"]
    return dict(sorted(result.items()))


def compare() -> int:
    load_job()
    result = compare_reads()
    if not result:
        raise SongError(f"there are no drafts yet in {rel(WORK / 'drafts')}/")
    drafts = read_songs("drafts")
    differences = 0
    for number, found in result.items():
        name = drafts[number][0].name if number in drafts else f"{number:02d}"
        if found is None:
            print(f"{name}: no second read yet, expected {rel(WORK / 'second')}/{number:02d}-song.cho")
            differences += 1
        elif found:
            print(f"{name}: {len(found)} difference(s)")
            for item in found:
                print(f"  - {item}")
            differences += len(found)
        else:
            print(f"{name}: the two reads agree")
    if differences:
        print(
            "\nLook at each spot in the scan again (python3 scan.py crop ...), then edit the files "
            "until both reads say the same. Where the scan cannot settle it, keep the best reading "
            "in both and add a '# Scan check: ...' line to the draft."
        )
    return 1 if differences else 0


# ----------------------------------------------------------------- checks --


@dataclass
class Checks:
    """Everything known about one draft."""

    problems: list[str]  # parse warnings: these block the song
    duplicates: list[str]  # songs it seems to repeat: these block it too
    hints: list[str]  # chords that are unusual for the key
    notes: list[str]  # "# Scan check" comments
    differences: list[str] | None  # between the two reads; None means read only once


def draft_checks() -> dict[int, Checks]:
    drafts = read_songs("drafts")
    book = build.load_songs()
    songs = [song for _, song in drafts.values()]
    reads = compare_reads()
    pairs = build.find_duplicates(songs + book)
    return {
        number: Checks(
            problems=list(song.warnings),
            duplicates=[
                f"{song.source}: starts with the same words as {(b if song is a else a).source}, is it a duplicate?"
                for a, b in pairs
                if song is a or song is b
            ],
            hints=build.key_hints(song),
            notes=list(song.notes),
            differences=reads.get(number),
        )
        for number, (_, song) in drafts.items()
    }


def next_number() -> int:
    return max((song.number for song in build.load_songs()), default=0) + 1


def status() -> int:
    job = load_job()
    print(f"Import in {rel(WORK)}/ from {', '.join(job['sources'])}")
    for index, page in enumerate(job["pages"], start=1):
        text = f", text layer in pages/p{index}.txt (a hint only, the picture decides)" if page["has_text"] else ""
        print(f"  page {index}: {rel(WORK / page['file'])} ({page['width']} x {page['height']}){text}")
        for name, region in page["tiles"].items():
            print(f"    tile {rel(WORK / 'tiles' / f'p{index}-{name}.jpg')}  covers {' '.join(f'{edge:g}' for edge in region)}")
    report = draft_checks()
    drafts = read_songs("drafts")
    if not drafts:
        print(f"No drafts yet. Write the first read to {rel(WORK / 'drafts')}/01-short-name.cho, 02-..., in reading order.")
        return 0
    print("Drafts:")
    for offset, (number, (path, _)) in enumerate(drafts.items()):
        checks = report[number]
        marks = job["marks"].get(str(number))
        where = describe(marks) if marks else "not marked on the scan"
        reads = checks.differences
        second = "no second read" if reads is None else f"{len(reads)} difference(s) between the reads" if reads else "two reads agree"
        print(
            f"  {number:02d} {path.name} -> song {next_number() + offset}: {where}; {second}; "
            f"{len(checks.problems) + len(checks.duplicates)} problem(s), {len(checks.hints)} hint(s), {len(checks.notes)} note(s)"
        )
    return 0


# ----------------------------------------------------------------- review --

REVIEW_PAGE = """<!doctype html>
<html lang="{lang}" data-theme="light" data-chords="on">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Review: {count} new song(s)</title>
<script>
document.documentElement.dataset.theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
</script>
<style>
{css}
</style>
</head>
<body class="review">
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <symbol id="i-return" viewBox="0 0 24 24"><path d="M4 12a8 8 0 1 0 2.6-5.9"/><path d="M4 4v5h5"/></symbol>
  <symbol id="i-up" viewBox="0 0 24 24"><path d="M12 19V5"/><path d="m5 12 7-7 7 7"/></symbol>
</svg>
<main lang="en">
  <header class="rv-head">
    <h1>Review before adding to the book</h1>
    <p>{count} new song(s) read from {sources}. The scan is on the left, the song as it will appear in the book on the right.</p>
    <p class="rv-verdict {verdict_kind}">{verdict}</p>
  </header>
  {songs}
</main>
</body>
</html>
"""


def region_html(job: dict, region: list) -> str:
    """One region of a page, cropped by the browser so no cropped copy has to be stored."""
    page, left, top, right, bottom = region
    info = page_info(job, int(page))
    wide, tall = (right - left) / 100, (bottom - top) / 100
    aspect = (wide * info["width"]) / (tall * info["height"])
    # Percentages in margins are measured against the frame's width.
    style = (
        f"width:{100 / wide:.3f}%;margin-left:{-left / wide:.3f}%;"
        f"margin-top:{-(top / 100) / wide * info['height'] / info['width'] * 100:.3f}%"
    )
    return (
        f'<figure class="rv-scan"><a href="{build.esc(info["file"])}" target="_blank" title="Open the whole page" '
        f'style="aspect-ratio:{aspect:.4f}"><img src="{build.esc(info["file"])}" alt="Scan of the song, page {page}" '
        f'style="{style}"></a><figcaption>Page {page} of the scan. Click for the whole page.</figcaption></figure>'
    )


def review_html() -> str:
    job = load_job()
    drafts = read_songs("drafts")
    if not drafts:
        raise SongError(f"there are no drafts yet in {rel(WORK / 'drafts')}/")
    config = build.load_config()
    report = draft_checks()
    first_number = next_number()
    cards = []
    blocked = 0
    for offset, (number, (_, song)) in enumerate(drafts.items()):
        checks = report[number]
        items = [("bad", build.esc(problem)) for problem in checks.problems + checks.duplicates]
        reads = checks.differences
        if reads is None:
            items.append(("bad", "Read only once. A second, independent read has not been compared yet."))
        elif reads:
            items.append(("bad", f"The two reads still disagree in {len(reads)} place(s):"))
            for item in reads:
                what, *versions = (build.esc(part.strip()) for part in item.split("\n"))
                items.append(("bad rv-diff", f"<b>{what}</b>" + "".join(f"<span>{version}</span>" for version in versions)))
        else:
            items.append(("ok", "Two independent reads of the scan agree on every letter and chord."))
        items.extend(("hint", build.esc(hint.split(": ", 1)[1])) for hint in checks.hints)
        items.extend(("hint", build.esc(note.split(": ", 1)[1])) for note in checks.notes)
        if not checks.hints and not checks.notes:
            items.append(("ok", "No unclear readings were flagged."))
        blocked += any(kind.startswith("bad") for kind, _ in items)

        marks = job["marks"].get(str(number)) or [[page, 0, 0, 100, 100] for page in range(1, len(job["pages"]) + 1)]
        song.number = first_number + offset
        scans = "".join(region_html(job, region) for region in marks)
        checklist = "".join(f'<li class="{kind}">{text}</li>' for kind, text in items)
        cards.append(
            f'<section class="rv-song"><div class="rv-left">{scans}</div>'
            f'<div class="rv-right">{build.render_song(song, config)}<ul class="rv-checks">{checklist}</ul></div></section>'
        )

    fonts_css = build.THEME_DIR / "fonts" / "fonts.css"
    css = build.inline_fonts(fonts_css.read_text(encoding="utf-8"), fonts_css.parent) if fonts_css.exists() else ""
    css += (build.THEME_DIR / "songbook.css").read_text(encoding="utf-8")
    css += (build.THEME_DIR / "review.css").read_text(encoding="utf-8")
    if blocked:
        verdict = f"{blocked} of {len(drafts)} song(s) still have something to settle before they can be added. See the red items."
    else:
        verdict = "Nothing is blocking. If the songs match the scan, run python3 scan.py accept to add them to the book."
    return REVIEW_PAGE.format(
        lang=build.esc(config["language"]),
        count=len(drafts),
        sources=build.esc(", ".join(job["sources"])),
        verdict=verdict,
        verdict_kind="bad" if blocked else "ok",
        css=css,
        songs="".join(cards),
    )


def review() -> int:
    page = WORK / "review.html"
    page.write_text(review_html(), encoding="utf-8")
    print(f"Wrote {rel(page)}. Open it in a browser to compare each song with the scan.")
    return 0


# ----------------------------------------------------------------- accept --


def accept(single_read: bool, allow_duplicate: bool) -> int:
    load_job()
    drafts = read_songs("drafts")
    if not drafts:
        raise SongError(f"there are no drafts yet in {rel(WORK / 'drafts')}/")
    blockers: list[str] = []
    for number, checks in draft_checks().items():
        name = drafts[number][0].name
        blockers.extend(checks.problems)
        if not allow_duplicate:
            blockers.extend(f"{problem} (or pass --allow-duplicate)" for problem in checks.duplicates)
        reads = checks.differences
        if reads is None and not single_read:
            blockers.append(f"{name}: no second read to compare with (or pass --single-read to skip it)")
        elif reads:
            blockers.append(f"{name}: the two reads disagree in {len(reads)} place(s), see python3 scan.py compare")
    if blockers:
        for blocker in blockers:
            print(f"blocked: {blocker}", file=sys.stderr)
        print("Nothing was added to the book.", file=sys.stderr)
        return 1

    first_number = next_number()
    added = []
    for offset, (path, song) in enumerate(drafts.values()):
        target = build.SONGS_DIR / f"{first_number + offset:02d}-{song.slug}.cho"
        shutil.copyfile(path, target)
        added.append((target, song))
    status_code = build.build(strict=False)
    shutil.rmtree(WORK)
    for target, song in added:
        print(f"Added {rel(target)}: {song.title}")
    print(f"The scan and the working files in {rel(WORK)}/ were deleted. Run `python3 build.py pdf` to refresh the PDF.")
    return status_code


def discard() -> int:
    if not WORK.exists():
        raise SongError("no import in progress")
    shutil.rmtree(WORK)
    print(f"Deleted {rel(WORK)}/. Nothing was added to the book.")
    return 0


# -------------------------------------------------------------------- cli --


def grid_size(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"([1-9])x([1-9])", text.lower())
    if not match:
        raise argparse.ArgumentTypeError("write the grid as COLUMNSxROWS, for example 2x3")
    return int(match.group(1)), int(match.group(2))


def add_region(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("page", type=int, help="page number, starting at 1")
    for edge in ("left", "top", "right", "bottom"):
        parser.add_argument(edge, type=float, help=f"{edge} edge in percent of the page")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import songs from a photo or PDF, with a proofreading trail.")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("open", help="start an import from photos and PDFs")
    start.add_argument("files", nargs="+", help="photos (JPG, PNG, HEIC, ...) and PDFs, in reading order")
    start.add_argument("--rotate", type=int, choices=(90, 180, 270), default=0, help="turn every page clockwise first")
    start.add_argument("--grid", type=grid_size, help="tiles per page as COLUMNSxROWS, default 2x3 (3x2 for landscape)")
    add_region(commands.add_parser("crop", help="save a zoomed crop of part of a page"))
    marker = commands.add_parser("mark", help="record where a draft song sits on the scan")
    marker.add_argument("song", type=int, help="the draft's number, the NN in drafts/NN-name.cho")
    add_region(marker)
    marker.add_argument("--reset", action="store_true", help="forget this song's earlier regions first")
    commands.add_parser("status", help="what the import holds and what is left to do")
    commands.add_parser("compare", help="list every difference between the two reads")
    commands.add_parser("review", help="write the side by side review page")
    done = commands.add_parser("accept", help="add the drafts to the book and delete the import")
    done.add_argument("--single-read", action="store_true", help="accept drafts that were only read once")
    done.add_argument("--allow-duplicate", action="store_true", help="accept a song that looks like one already in the book")
    commands.add_parser("discard", help="delete the import without adding anything")
    args = parser.parse_args(argv)
    try:
        if args.command == "open":
            return open_import(args.files, args.rotate, args.grid)
        if args.command == "crop":
            return crop(args.page, box(args.left, args.top, args.right, args.bottom))
        if args.command == "mark":
            return mark(args.song, args.page, box(args.left, args.top, args.right, args.bottom), args.reset)
        if args.command == "status":
            return status()
        if args.command == "compare":
            return compare()
        if args.command == "review":
            return review()
        if args.command == "accept":
            return accept(args.single_read, args.allow_duplicate)
        return discard()
    except SongError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
