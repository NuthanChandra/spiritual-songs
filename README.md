# ಆತ್ಮಿಕ ಹಾಡುಗಳು - Spiritual songs

56 worship songs in Kannada script, including 53 with guitar chords. The book combines the original 26 songs with selections from the CSI song sheets.

Each song is a small text file in [songs/](songs/).
One command turns them into a single self-contained page, [songbook.html](songbook.html), that works on a phone, a laptop and on paper.

## Open it

The book is live at https://nuthanchandra.github.io/spiritual-songs/ and the printout at https://nuthanchandra.github.io/spiritual-songs/songbook.pdf.
Every push to `main` runs the tests, rebuilds the page and publishes it.
The PDF is the committed one, so refresh it with `python3 build.py pdf` when the songs change.

To use it without a connection, open [songbook.html](songbook.html) in any browser.
It is one file with the fonts built in, so it works offline and can be sent to a phone as is.
[songbook.pdf](songbook.pdf) is the same book as a 28-page A4 printout.

What the page can do:

| You want to | Do this |
|---|---|
| Find a song | Search by book number, Kannada title or lyrics, romanised title, or a CSI reference such as `CSI 29`. Press `/` to jump to the box. |
| Change the chord shapes | Choose the key you want to play with `Shape key - +`. The chords above the lyrics show those shapes. |
| Play with a capo | Set `Capo fret` to the fret you use. `Sounds in` shows the key the singers hear. Am shapes at fret 2 sound in Bm. |
| Sing without chords | The note button in the top bar hides and shows all chords. |
| Read from a distance | The small and large `A` buttons change the lyric size. |
| Switch light and dark | The sun or moon button. It follows your device until you choose. |
| Print or save a PDF | The printer button, or the browser's own Print. |

Your key, capo, text size and theme choices are remembered on that device.

### Songs with a capo

Eleven songs are written in the doc as chord shapes played with a capo, for example song 24: Em shapes with the capo on fret 3, which sounds in Gm.
The page opens with the document’s capo and shapes for those songs. The CSI entries with a suggested capo also open with their guitar shapes selected.
Song 1 opens in B♭ minor with an Am shape at fret 1. Choosing fret 2 keeps the Am shape and raises the sounding key to B minor.
Printing uses whatever is on screen: the keys you picked, and only the songs that match your search.
That makes it easy to print a set list in the right keys.

## Add songs from a photo or PDF

Give Claude Code a photo, a scan or a PDF of printed songs and it adds them to the book.
The skill for it lives in [.claude/skills/add-song/](.claude/skills/add-song/SKILL.md):

```text
/add-song ~/Downloads/IMG_2041.jpg
```

Saying it in words works too: "add the songs in ~/Downloads/songs.pdf to the songbook".
One file can hold one song or many, and several files can be given at once.

What happens, in order:

1. The scan is cut into page images and overlapping zoomed tiles, so small print and handwritten chords can be read.
2. Each song is read into a draft song file, following the rules in [transcribing.md](.claude/skills/add-song/transcribing.md).
3. The drafts are linted: chords inside a letter, things that are not chords, invisible characters, chords that are unusual for the key, songs already in the book.
4. A second reader that has not seen the drafts reads the scan again from scratch.
5. The two reads are compared letter by letter and chord by chord, and every difference is settled by looking at the scan again.
6. You get a review page with each song's part of the scan next to the song as it will look in the book, and the open questions listed under it.
7. When you say yes, the songs go into `songs/` with the next free numbers, the book is rebuilt, and the scan is deleted.

Nothing is added to the book before step 7, and the scan is never kept or committed.
Readings the scan could not settle stay in the song file as `# Scan check` notes.

The steps are ordinary commands in [scan.py](scan.py), so they can also be run by hand:

| Command | What it does |
|---|---|
| `python3 scan.py open FILE ...` | Start an import. Page images go to `_import/pages/`, zoomed tiles to `_import/tiles/`. `--rotate 90` turns sideways pages. |
| `python3 scan.py crop PAGE L T R B` | Save a closer crop of part of a page. The edges are in percent of the page. |
| `python3 scan.py mark SONG PAGE L T R B` | Record where a draft song sits on the scan, for the review page. |
| `python3 scan.py status` | Show the pages, the tiles, the drafts and what is left to do. |
| `python3 scan.py compare` | List every difference between `_import/drafts/` (first read) and `_import/second/` (second read). |
| `python3 scan.py review` | Write `_import/review.html`, the side by side review page. |
| `python3 scan.py accept` | Add the drafts to `songs/`, rebuild, delete `_import/`. Refuses while the two reads disagree or a draft has warnings. |
| `python3 scan.py discard` | Delete `_import/` without adding anything. |

`scan.py` needs two Python packages, `pillow` for photos and `pypdfium2` for PDFs:

```bash
python3 -m pip install pillow pypdfium2
```

iPhone HEIC photos are converted with the `sips` tool that comes with macOS.

## Add a new song by hand

```bash
python3 build.py new silent-night
```

This creates a `silent-night.cho` file from the template, prefixed with the next free song number.
Open that file, replace the sample lines with your song, then rebuild:

```bash
python3 build.py
```

Refresh `songbook.html` and the song is in the book and in the contents.
To refresh the PDF as well:

```bash
python3 build.py pdf
```

Building the book needs Python 3.11 or newer and nothing else.
The `pdf` command additionally needs Chrome, Chromium or Edge installed.

To remove a song, delete its file and rebuild.
To reorder songs, rename the files: the number at the start of the file name is the song number.

## How a song file is written

Song files use the [ChordPro](https://www.chordpro.org/) format, so they also open in other chord apps.
This is all of [songs/_template.cho](songs/_template.cho):

```text
{title: ಹಾಡಿನ ಶೀರ್ಷಿಕೆ}
{key: D}

{start_of_chorus}
[D]ಪಲ್ಲವಿಯ ಮೊದಲ [G]ಸಾಲು
[A]ಪಲ್ಲವಿಯ ಎರಡನೇ [D]ಸಾಲು (2)
{end_of_chorus}

{start_of_verse}
[D]ಮೊದಲ ಚರಣದ ಮೊದಲ [Bm]ಸಾಲು
[G]ಮೊದಲ ಚರಣದ ಎರಡನೇ [A]ಸಾಲು
{end_of_verse}
{chorus: ಪಲ್ಲವಿಯ ಮೊದಲ}
```

| Write this | To get this |
|---|---|
| `{title: ...}` | The song title, shown on the song and in the contents. |
| `{key: D}` | The key the chords are written in. Optional, but it makes the `Shape key` control show real key names. |
| `{capo: 2}` | A capo position the song starts with. Optional. See the note on capo songs below. |
| `[D]` before a letter | The chord D above that letter. |
| `{start_of_chorus}` ... `{end_of_chorus}` | A chorus, aligned with the verse text. |
| `{start_of_verse}` ... `{end_of_verse}` | A verse. Verses are numbered automatically. |
| `{start_of_bridge}` ... `{end_of_bridge}` | A bridge or second refrain. |
| `{chorus: first words}` | The "back to the chorus" cue under the section before it. |
| `(2)` at the end of a line | A repeat mark. |
| A line that is only chords, like `[E] [A] [B7]` | An instrumental chord row. |
| `{comment: ...}` between sections | A short visible note, such as "slow down here". |
| A line starting with `#` | A private note. It never appears in the book. |

Lines outside any section are shown as a plain stanza, which suits short songs with no verses.

### Chords in a song with a capo

The chords in a song file are always the chords as they sound, not the shapes.
`{capo: 3}` then tells the page to show the shapes for a capo on fret 3.
So a song played as Em shapes with the capo on fret 3 is written in Gm: `{key: Gm}`, `{capo: 3}`, and `[Gm]` where you finger Em.
Each capo song file says at the top which shapes it uses.
To see the chords as written in the song file, set `Capo fret` to 0 and choose the file’s key under `Shape key`.

### Placing chords in Kannada text

A chord goes between letters, never inside one.
A Kannada letter is often several keystrokes: a consonant, a joiner, a vowel sign.
`ದಿನದ[G]ಲ್ಲಿ` is right.
`ದಿನದಲ್[G]ಲಿ` splits the letter ಲ್ಲಿ in two and would render broken.
You do not have to check this by eye: `python3 build.py` warns about it and tells you the file and line.
To see where chords may go in a word, ask for its letters:

```bash
python3 build.py letters "ದಿನದಲ್ಲಿ"
```

That prints `ದಿ | ನ | ದ | ಲ್ಲಿ`, and a chord may go at any `|`.

The build also warns about a missing `{end_of_...}`, a misspelled directive, anything in square brackets that is not a chord, and invisible characters that crept in with pasted text.
Warnings do not stop the build.
`python3 build.py --strict` does stop on them, which is useful before sharing the book.

## Check the songs

```bash
python3 build.py check
```

This lints every song without building, or only the files you name (`python3 build.py check songs/27-silent-night.cho`).
It reports three kinds of line:

| Line starts with | Meaning |
|---|---|
| `warning:` | Something to fix: the build warnings above, plus two songs that start with the same words. The command fails when there is one. |
| `hint:` | A chord that is unusual for the song's `{key: ...}`, such as `F#` in the key of D where `F#m` is the usual chord. Songs do borrow chords, so this is only a prompt to look at that chord again. |
| `note:` | A `# Scan check` comment in a song file: a reading of the original that could go more than one way. |

## Change the look or the wording

| File | What it controls |
|---|---|
| [songbook.toml](songbook.toml) | Book title, subtitle, and the words used on the page (ಹಾಡು, ಪರಿವಿಡಿ, ಪಲ್ಲವಿ). |
| [theme/songbook.css](theme/songbook.css) | Colours, sizes and the print layout. The two colour blocks at the top are the light and dark themes. |
| [theme/page.html](theme/page.html) | The page skeleton: top bar, cover, contents. |
| [theme/songbook.js](theme/songbook.js) | Search, transposing, capo and the display buttons. |
| [theme/review.css](theme/review.css) | The extra styling of the import review page. |
| [theme/fonts/](theme/fonts/) | Noto Serif Kannada, embedded into the page at build time. |

`songbook.html` and `songbook.pdf` are generated.
Edit the files above and rebuild instead of editing them by hand.

## Where the songs came from

Songs 27–56 come from the selected CSI song sheets. CSI 6 and 29 share book entry 42. CSI 59 uses the existing arrangement in book entry 22. You can search for a CSI number to open its song. A song file can carry several references, as in `{meta: csi 6 29}`.

Book songs 36, 45 and 49 (CSI 25, 10 and 18) have lyrics only. The [CSI chord check](CSI-chord-check.md) lists the passages checked, the suggested capos and the changes that still need confirmation. The other CSI arrangements cite their music source in the song file. Arrangement notes are kept in source comments. Where a matching publication or performance was found, the song file links it in a `# Lyric comparison` comment. Readings that still need confirmation are marked `# Scan check`.

Songs 1–26 come from the Google Doc "Spiritual Songs", a two column document with 26 numbered songs.
The lyrics were copied by a script from the doc's text export, not retyped, and are kept as written, including spellings.
A second script, which shares no code with the first, compared every song file with the doc again: the letters of the lyrics in order, and the chords in order as the page shows them.
All 26 songs match.

Songs 15 and 17 had only a key in the doc. Their song files now include chord charts in those keys.
Song 15 uses an F major arrangement adapted to the Kannada words. The timing of the chorus changes is approximate. [KLIFE Church chart](https://klifechurch.com/enakkai-jeevan-vittavarae/)
Song 17 follows a romanised Kannada chart in E minor. [Guvna Guitars chart](https://guvnaguitars.com/tab/ashrayavu-neene-yesayya/)

What was changed on the way in:

| In the doc | In the book |
|---|---|
| Song titles from the doc's index and headings | Used as they are, without the song number. |
| A key or capo in the heading, such as `Em(Capo 3rd fret)` or `Gm/Em Capo(3rd fret)` | `{key: ...}` and `{capo: ...}`. See "Songs with a capo". |
| No key in the heading (songs 1 to 13 and 22) | The key is taken from the chords: the chord the opening stanza ends on, or the first chord. |
| `tempo 135` in the heading of song 8 | Shown under the title. |
| Repeat marks written as `(2)`, `=2`, `\|2\|`, `\|\|2\|\|`, `- 2`, `-2` and `[3]` | The book's repeat mark. |
| A repeat mark in the middle of a line (song 11, verse 2) | The line is split there, so each half carries its own repeat mark. |
| Refrain cues such as `\|\| ಏನಾದರು \|\|`, `//ಎಬಿನೇಜರೇ//`, `(ನಿನ್ನಲ್ಲಿಯೇ-)` and `– ಆರಾಧನೆ` | The "back to the chorus" cue under that stanza. |
| Verse numbers, and the labels `ಪ\|\|` and `ಪಲ್ಲವಿ :` | Numbered verses and a chorus set in the same type as the verses. |
| `(4) G C` at the end of a line in song 3 | The repeat mark stays on the line, and `G C` becomes a chord row under it. |
| `\|\| ... \|\|` around the second refrain of song 19 | A bridge, without the bars. |
| A missing space before `[Em]` in song 24 (`ದೇವಾ[Em]ಕಾಪಾಡಿದೆ`) | The space is added, as in the line that repeats it. |
| Invisible characters in songs 20 and 25 | Removed. |

The line end marks `\|\|` and `\|` inside verses are kept as written.

Stanzas are sectioned only where the doc says so.
A song with numbered verses or refrain cues gets a chorus and verses.
A song the doc writes as plain stanzas (songs 1, 2, 7, 9, 10, 16, 18, 20 and 25) stays as plain stanzas.

Songs 8, 11, 12, 13, 14 and 23 have their chords on a line of their own above the lyrics in the doc.
For those, each chord was placed by its position on the doc's PDF page: on the letter under the chord's left edge, or on the start of a word when the chord begins just in front of that word.
The doc lines chords up with spaces, so a chord there can be one letter away from where it is played.
To move one, edit the song file and rebuild.

`python3 build.py check` gives eight hints about chords that are unusual for their key.
All eight are as the doc has them.

## Tests

```bash
python3 -m unittest -v
```

The tests cover the song file parser, chord placement checks, the lint rules, the page output, and that every song in `songs/` and the template build without warnings.
They also cover the import: opening photos and PDFs, comparing two reads, the review page, and accepting or discarding.
Tests that need a package or tool that is not installed are skipped and say which one.

## Licence note

The embedded font is Noto Serif Kannada, used under the SIL Open Font License 1.1.
The licence text is in [theme/fonts/OFL.txt](theme/fonts/OFL.txt).
