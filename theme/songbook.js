// Songbook behaviour: search, transpose, capo, chords on or off, text size, theme.
// Everything here is optional polish. The page reads and prints fine without it.
(() => {
  const root = document.documentElement;
  const STORE = 'songbook:' + root.dataset.book;
  const SCALES = [0.85, 0.925, 1, 1.1, 1.2, 1.35, 1.5];

  const state = { theme: null, chords: true, scale: 1, songs: {} };
  try { Object.assign(state, JSON.parse(localStorage.getItem(STORE))); } catch (e) { /* private mode or blocked */ }
  const save = () => { try { localStorage.setItem(STORE, JSON.stringify(state)); } catch (e) { /* not fatal */ } };
  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => [...scope.querySelectorAll(selector)];

  // ---- chords -------------------------------------------------------------
  const SHARP = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
  const FLAT = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B'];
  const PITCH = { C: 0, 'B#': 0, 'C#': 1, Db: 1, D: 2, 'D#': 3, Eb: 3, E: 4, Fb: 4, F: 5, 'E#': 5, 'F#': 6, Gb: 6, G: 7, 'G#': 8, Ab: 8, A: 9, 'A#': 10, Bb: 10, B: 11, Cb: 11 };
  const PART = /^([A-G][#b]?)(.*)$/;

  // Move a chord by a number of semitones. "D/F#" style chords move both halves.
  function shift(chord, semitones, flats) {
    if (!semitones) return chord;
    return chord.split('/').map((part) => {
      const m = PART.exec(part);
      if (!m) return part;
      const pitch = (((PITCH[m[1]] + semitones) % 12) + 12) % 12;
      return (flats ? FLAT : SHARP)[pitch] + m[2];
    }).join('/');
  }

  // Keys that are conventionally spelled with flats (F, Bb, Eb, Ab, Db and their relative minors).
  function usesFlats(key) {
    const m = PART.exec(key || '');
    if (!m) return false;
    const minor = /^m(?!aj)/.test(m[2]);
    return [5, 10, 3, 8, 1].includes((PITCH[m[1]] + (minor ? 3 : 0)) % 12);
  }

  const spell = (chord, semitones) => shift(chord, semitones, usesFlats(shift(chord, semitones, false)));

  function renderSong(song) {
    const saved = state.songs[song.id] || {};
    const transpose = saved.t || 0;
    const capo = saved.c ?? Number(song.dataset.capo);
    // What you finger is the sounding chord lowered by the capo position.
    const move = transpose - capo;
    const flats = usesFlats(shift(song.dataset.key, move, false));
    for (const el of $$('.ch', song)) el.textContent = shift(el.dataset.c, move, flats);

    const set = (selector, text) => { const el = $(selector, song); if (el) el.textContent = text; };
    // With a known key the stepper shows the key you end up in, otherwise the number of semitones moved.
    const key = spell(song.dataset.key, transpose);
    const offset = transpose > 0 ? '+' + transpose : String(transpose).replace('-', '−');
    set('.keyv', key);
    set('.tv', song.hasAttribute('data-keyed') ? key : offset);
    set('.cv', capo);
    set('.capov', capo);
    const capoTag = $('.capotag', song);
    if (capoTag) capoTag.hidden = capo === 0;
    const reset = $('.reset', song);
    if (reset) reset.hidden = transpose === 0 && capo === Number(song.dataset.capo);
    const limit = (act, off) => { const b = $(`[data-act="${act}"]`, song); if (b) b.disabled = off; };
    limit('t-', transpose <= -11); limit('t+', transpose >= 11);
    limit('c-', capo <= 0); limit('c+', capo >= 11);
  }

  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-act]');
    if (!button) return;
    const song = button.closest('.song');
    const saved = state.songs[song.id] || {};
    const transpose = saved.t || 0;
    const capo = saved.c ?? Number(song.dataset.capo);
    const next = {
      't-': { t: transpose - 1, c: capo }, 't+': { t: transpose + 1, c: capo },
      'c-': { t: transpose, c: capo - 1 }, 'c+': { t: transpose, c: capo + 1 },
    }[button.dataset.act];
    if (next) state.songs[song.id] = next; else delete state.songs[song.id];
    save();
    renderSong(song);
  });

  // ---- search -------------------------------------------------------------
  const input = $('#q');
  const empty = $('#empty');
  const normalise = (text) => text.normalize('NFC').toLowerCase().replace(/[\u200c\u200d]/g, '').replace(/\s+/g, ' ').trim();

  function filter() {
    const query = normalise(input.value);
    const byNumber = /^\d+$/.test(query);
    let shown = 0;
    for (const song of $$('.song')) {
      const hit = !query || (byNumber ? song.dataset.n.startsWith(query) : song.dataset.q.includes(query));
      song.hidden = !hit;
      $(`.toc li[data-n="${song.dataset.n}"]`).hidden = !hit;
      if (hit) shown += 1;
    }
    $('.toc').hidden = shown === 0;
    empty.hidden = shown !== 0;
    $('b', empty).textContent = input.value.trim();
  }
  input.addEventListener('input', filter);
  document.addEventListener('keydown', (event) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    if (event.key === '/' && !typing) { event.preventDefault(); input.focus(); input.select(); }
    if (event.key === 'Escape' && document.activeElement === input) { input.value = ''; filter(); input.blur(); }
  });

  // ---- display settings ---------------------------------------------------
  const media = matchMedia('(prefers-color-scheme: dark)');
  function applyDisplay() {
    root.dataset.theme = state.theme || (media.matches ? 'dark' : 'light');
    root.dataset.chords = state.chords ? 'on' : 'off';
    root.style.setProperty('--scale', state.scale);
    const chords = $('#b-chords');
    chords.setAttribute('aria-pressed', String(state.chords));
    const at = SCALES.indexOf(state.scale);
    $('#b-smaller').disabled = at <= 0;
    $('#b-larger').disabled = at === SCALES.length - 1;
  }
  const resize = (step) => {
    const at = SCALES.indexOf(state.scale);
    state.scale = SCALES[Math.min(SCALES.length - 1, Math.max(0, (at < 0 ? 2 : at) + step))];
    save(); applyDisplay();
  };
  $('#b-chords').addEventListener('click', () => { state.chords = !state.chords; save(); applyDisplay(); });
  $('#b-smaller').addEventListener('click', () => resize(-1));
  $('#b-larger').addEventListener('click', () => resize(1));
  $('#b-theme').addEventListener('click', () => { state.theme = root.dataset.theme === 'dark' ? 'light' : 'dark'; save(); applyDisplay(); });
  $('#b-print').addEventListener('click', () => window.print());
  media.addEventListener('change', applyDisplay);

  if (!SCALES.includes(state.scale)) state.scale = 1;
  applyDisplay();
  $$('.song').forEach(renderSong);
  filter();
})();
