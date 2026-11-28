# Reading a scan into a song file

These rules are for anyone, person or model, who turns a scanned song into a `.cho` file.
Two readers who follow them should produce the same file, which is what `scan.py compare` checks.

The one principle: write what is on the paper.
Do not correct it, complete it or improve it.
When the paper is unclear, write your best reading and say so in a note.

## The file

The format is ChordPro, described in the songbook's `README.md` under "How a song file is written".
`songs/_template.cho` is a complete small example.

```text
{title: ಆ ಒಂದು ದಿನದಲ್ಲಿ}
{key: D}

{start_of_chorus}
[D]ಆ ಒಂದು ದಿನದ[G]ಲ್ಲಿ
[Bm]ಬೇತ್ಲೆಹೇಮಿನ[Em]ಲ್ಲಿ ಯೇಸು ಜನಿಸಿ[Bm]ದನು (2)
{end_of_chorus}

{start_of_verse}
[D]ಆ ರಾತ್ರಿಯ[G]ಲ್ಲಿ ಕುರುಬರು
{end_of_verse}
{chorus: ಆ ಒಂದು ದಿನದಲ್ಲಿ}
```

## Title and key

- If the print gives the song a title, use it.
- If the print only numbers the songs, the title is the first line of the lyrics, without chords and without a repeat mark. Leave the print's song number out.
- Add `{key: ...}` only when the song has chords: use the chord the chorus (or the song) ends on, and if that is unclear, the first chord. A song without chords has no key line.

## Lyrics

- Copy the lyrics letter for letter, including spellings that look wrong and unusual punctuation such as `ಅ...ಅ...ಅ...`.
- One printed line is one line in the file.
- The exception is a line the print broke only because the column was too narrow, usually with the leftover words indented on the next line. Join those back into one line, and mention every join in your report.
- A repeat mark printed at the end of a line, such as `(2)`, stays at the end of that line: `ಯೇಸು ಪ್ರಭುವು ಹುಟ್ಟಿದನು (2)`.

For Kannada, most mistakes are in three places, so look at each of them in a close crop:

- Vowel length. Short and long forms differ by a small stroke: ಎ and ಏ, ಒ and ಓ, ಕಿ and ಕೀ, ಕೆ and ಕೇ, ಕೊ and ಕೋ, ಕು and ಕೂ.
- Stacked letters. If two consonants are printed as one stacked letter (ಸ್ಮ), type the consonant, the virama `್`, then the next consonant. If the print shows the first consonant with a visible virama and the next one beside it (ಸ್‌ಮ), type a zero width non-joiner (U+200C) after the virama.
- Anusvara and similar small marks: ಂ, ಃ, and the dots of ellipses.

## Sections

- The unnumbered opening stanza that the song returns to is the chorus: wrap it in `{start_of_chorus}` and `{end_of_chorus}`.
- Each numbered stanza is a verse: wrap it in `{start_of_verse}` and `{end_of_verse}`. Do not type the number, verses are numbered automatically.
- A short cue printed after a verse, usually the first words of the chorus in brackets like `(ಜನಿಸಿದ)`, becomes `{chorus: ಜನಿಸಿದ}` on the line after `{end_of_verse}`. Copy the cue words as printed, without the brackets.
- A second refrain that is neither the chorus nor a numbered verse is a bridge: `{start_of_bridge}` and `{end_of_bridge}`.
- A song printed as one block with no numbered stanzas gets no section lines at all.

## Chords

- Write only chords that are on the paper, handwritten or printed. Never add a chord because the harmony seems to need it, and never copy chords from one verse to another.
- Write each chord as it is written. If the paper says `F#`, write `[F#]`, even where `F#m` would be the usual chord. Unusual does not mean wrong.
- A chord goes in square brackets directly before the letter it is written above. Go by the left edge of the chord: the letter under its first character.
- A chord must sit between letters, never inside one. `ದಿನದ[G]ಲ್ಲಿ` is right, `ದಿನದಲ್[G]ಲಿ` cuts ಲ್ಲಿ in half. `python3 build.py letters "ದಿನದಲ್ಲಿ"` prints the letters of a word.
- Chords written after the last word of a line go at the end of the line, separated by spaces: `ತಂದ [Bm]ವಾರ್ತೆಯಾ [Bm] [D]`.
- A row of chords with no lyrics under it is a line of its own: `[E] [A] [B7]`.
- If a chord is written in a way the file format cannot hold, such as two alternatives `D|Bm`, write the nearest form that it can (`[D/Bm]`) and add a scan-check note.

## When the paper is unclear

Keep your best reading in the song, and put a note on the line directly above the section it is in:

```text
# Scan check: the chord over "ಸಮಾಧಾನ" in line 2 is read as E but could be G.
{start_of_verse}
```

A note starts with `# Scan check` and says where, what you read, and what else it could be.
Lines starting with `#` never appear in the book.
Use a note for anything you would not bet on: an overwritten chord, a chord squeezed between two syllables, a smudged letter.
Do not use notes for things you are sure of.

## How to read

- Read from the zoomed tiles and from closer crops, not from the whole page image.
- Make a close crop for every line that has chords, and for every word you hesitate over.
- After writing a song, go through it once more against the scan, line by line from the last line to the first. Reading backwards stops you from seeing what you expect to see.
