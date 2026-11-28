---
name: add-song
description: Add songs to this songbook from a photo, scan or PDF of printed lyrics, with or without handwritten chords. Reads the scan twice independently, compares the two reads, shows a side by side review page, and adds the songs to the book once the user approves. Use when the user gives a picture or PDF of one or more songs and wants them in the songbook.
argument-hint: <photo-or-pdf> [more files...]
---

# Add songs from a photo or PDF

Files to import: $ARGUMENTS

The songbook folder is the one that holds `build.py` and `scan.py`, three levels above this file (`${CLAUDE_SKILL_DIR}/../../..`).
Run every command below from that folder.
If no file was given, ask the user for the path and stop.

The scripts do everything mechanical: page images, zoomed tiles, lint, comparing two reads, the review page, adding to the book.
Your part is the reading, and the rules for it are in [transcribing.md](transcribing.md).
Read that file before you transcribe anything.

Work through the steps in order.
Do not skip the second read or the review, even for one short song: they are the reason this skill exists.

## 1. Open the scan

```bash
python3 scan.py open "FILE" ["FILE" ...]
```

Give several files in reading order.
Each PDF page and each photo becomes a page in `_import/pages/`, with overlapping zoomed tiles in `_import/tiles/`.

- If it says an import is already in progress, run `python3 scan.py status`, tell the user what is there, and ask whether to continue it or discard it. Never discard an import you did not start in this conversation without being told to.
- If it says a package is missing, run the `pip install` command it prints, then try again.
- An iPhone HEIC photo is converted with macOS's `sips`, which cannot run inside a sandbox. If the error says so, run that same `open` command once outside the sandbox.
- Look at every `_import/pages/pN.jpg`. If a page is sideways or upside down, run `python3 scan.py discard` and open again with `--rotate 90`, `180` or `270` (clockwise).

## 2. Find the songs

List the songs in reading order: page by page, and on a page with columns, down the left column before the right.
Number them 01, 02, 03 and so on.
Record where each one sits, in percent of the page, with a little margin so handwriting above the first line is inside:

```bash
python3 scan.py mark 1 1 0 0 50 45       # song 1: page 1, left 0, top 0, right 50, bottom 45
python3 scan.py mark 2 1 0 44 50 100
python3 scan.py mark 2 1 50 0 100 20     # song 2 continues at the top of the right column
```

A song that runs on into the next column or page gets one `mark` per piece.
A photo of a single song still gets one mark that covers the song.

## 3. First read

For each song, read it from the tiles, never from the whole page image, where the writing is too small.
`python3 scan.py status` lists every tile and the part of the page it covers.
For anything small, faint or handwritten, make a closer crop and read that:

```bash
python3 scan.py crop 1 50 60 90 78       # prints the path of the picture to look at
```

Use a crop for every line that has chords.
Write each song to `_import/drafts/NN-short-name.cho`, where NN is its number from step 2 and short-name is the first few words in English letters, lowercase, joined by hyphens (`03-aa-ondu-dinadalli.cho`).

## 4. Lint the drafts

```bash
python3 build.py check _import/drafts/*.cho
```

- Fix every `warning`. `python3 build.py letters "ಪದ"` shows where a chord may go in a word.
- For every `hint`, crop that chord closely and look again. Change it only if the scan shows something else. If the scan is unclear, keep your best reading and add a `# Scan check:` note as transcribing.md describes.
- A warning that a draft "starts with the same words" as a song in the book means it is probably already there. Keep going, and raise it with the user in step 7.

## 5. Second read, independent of the first

Start a fresh subagent with the Agent tool and give it only this, with the two paths filled in:

> You are the second, independent reader of a scanned song sheet.
> Work in the folder SONGBOOK_FOLDER.
> First read SKILL_FOLDER/transcribing.md and follow it exactly.
> Run `python3 scan.py status` to see the pages, the tiles, and where each numbered song sits on the scan.
> For each numbered song NN, read it from the tiles in `_import/tiles/` and from closer crops made with `python3 scan.py crop PAGE LEFT TOP RIGHT BOTTOM`, and write your transcription to `_import/second/NN-song.cho`.
> Do not open anything in `_import/drafts/`, and do not run `scan.py compare` or `scan.py review`: your read is only useful if it is independent.
> Then run `python3 build.py check _import/second/*.cho` and fix every warning except "starts with the same words".
> Report the files you wrote and every spot you could not read with confidence.

Do not tell it what you read, what you were unsure about, or which chords to expect.
If you cannot start a subagent, do the second read yourself from the scan alone without reopening your drafts, and say in your final report that the second read was not independent.

## 6. Compare and settle

```bash
python3 scan.py compare
```

For every difference, crop that spot of the scan, look, and decide what is actually there.
Do not settle a difference by choosing the likelier spelling or the more usual chord without looking.
Then edit whichever file is wrong so both say the same.
Where the scan cannot settle it, put the best reading in both files and a `# Scan check:` note in the draft.
Repeat until `compare` says the two reads agree for every song, then run step 4's check on the drafts once more.

## 7. Show the review page and wait

```bash
python3 scan.py review
```

This writes `_import/review.html`: each song's part of the scan next to the song as it will look in the book, with the checks under it.
Show that page to the user (send or open the file if you can, otherwise give its path).
Tell them, briefly: which songs were found and the numbers they will get, every `# Scan check` note and remaining hint in plain words, any lines you joined, and any song that looks like one already in the book.
Then ask whether to add the songs, and stop until they answer.

If they ask for a correction, make it in both the draft and the second read so the two still agree, rebuild the review page, and ask again.

## 8. Add to the book

Only after the user says yes:

```bash
python3 scan.py accept
python3 build.py pdf
python3 build.py check
```

`accept` moves the drafts into `songs/` with the next free song numbers, rebuilds `songbook.html`, and deletes `_import/` with the scan in it.
Pass `--allow-duplicate` only if the user said to add a song that is already in the book.
`build.py pdf` needs Chrome, Chromium or Edge; if it cannot run, say so and leave the PDF as it was.
Report the new song numbers and file names, and repeat the scan-check notes so the user knows what to verify by ear.

If the user decides not to add anything, run `python3 scan.py discard`.

## Ground rules

- During an import, write only inside `_import/`. `accept` is the only thing that touches `songs/`.
- Never fill in text or chords you cannot read. Write your best reading and flag it.
- `songbook.html` and `songbook.pdf` are generated. Never edit them by hand.
- Nothing here commits to git. Leave that to the user.
