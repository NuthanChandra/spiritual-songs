// Songbook behaviour: search, transpose, capo, chords on or off, text size, theme.
// Everything here is optional polish. The page reads and prints fine without it.
(() => {
  const root = document.documentElement;
  const STORE = 'songbook:' + root.dataset.book;
  const SCALES = [0.775, 0.85, 0.925, 1, 1.1, 1.2, 1.35, 1.5];

  const state = { theme: null, chords: true, scale: 1, songs: {} };
  try { Object.assign(state, JSON.parse(localStorage.getItem(STORE))); } catch (e) { /* private mode or blocked */ }
  const save = () => { try { localStorage.setItem(STORE, JSON.stringify(state)); } catch (e) { /* not fatal */ } };
  // In the first edition the CSI songs occupied different book numbers.
  if (state.numberingVersion == null) {
    const previousNumbers = [
      39, 37, 41, 43, 45, 49, 55, 34, 42, 44, 46, 56,
      27, 28, 29, 30, 31, 32, 33, 35, 36, 38, 40, 47,
      48, 50, 51, 52, 53, 54,
    ];
    const previousSettings = { ...state.songs };
    previousNumbers.forEach((oldNumber, index) => {
      const key = 'song-' + (27 + index);
      const saved = previousSettings['song-' + oldNumber];
      if (saved) state.songs[key] = saved;
      else delete state.songs[key];
    });
    state.numberingVersion = 2;
    save();
  }
  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => [...scope.querySelectorAll(selector)];

  // ---- chords -------------------------------------------------------------
  const LETTERS = 'CDEFGAB';
  const NATURAL = [0, 2, 4, 5, 7, 9, 11];
  // Use common guitar key names when a move gives us a choice, e.g. Db major or C# minor.
  const MAJOR_KEYS = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'];
  const MINOR_KEYS = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'G#', 'A', 'Bb', 'B'];
  const MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11];
  const MINOR_SCALE = [0, 2, 3, 5, 7, 8, 10];
  const PART = /^([A-G])([#b]?)(.*)$/;
  const mod12 = (n) => ((n % 12) + 12) % 12;
  const pitchOf = (letter, accidental) =>
    mod12(NATURAL[LETTERS.indexOf(letter)] + ({ '#': 1, 'b': -1, '': 0 })[accidental]);

  function transposition(key, semitones) {
    const tonic = PART.exec(key);
    if (!tonic || mod12(semitones) === 0) return { key, chord: (chord) => chord };

    const sourcePitch = pitchOf(tonic[1], tonic[2]);
    const minor = /^(?:m(?!aj)|-)/.test(tonic[3]);
    const target = (minor ? MINOR_KEYS : MAJOR_KEYS)[mod12(sourcePitch + semitones)];
    const scale = minor ? MINOR_SCALE : MAJOR_SCALE;
    const sourceLetter = LETTERS.indexOf(tonic[1]);
    const targetLetter = LETTERS.indexOf(target[0]);

    function movePart(part) {
      const note = PART.exec(part);
      if (!note) return part;
      const pitch = pitchOf(note[1], note[2]);
      // A scale has one of each letter. Keep that degree in the new key, even
      // when the source chart used an equivalent spelling (e.g. A# for Bb in F).
      const degree = scale.indexOf(mod12(pitch - sourcePitch));
      const steps = degree >= 0 ? degree : LETTERS.indexOf(note[1]) - sourceLetter;
      const letter = (targetLetter + steps + 7) % 7;
      const accidental = mod12(pitch + semitones - NATURAL[letter] + 6) - 6;
      const sign = accidental < 0 ? 'b' : '#';
      return LETTERS[letter] + sign.repeat(Math.abs(accidental)) + note[3];
    }

    return { key: target + tonic[3], chord: (chord) => chord.split('/').map(movePart).join('/') };
  }

  function songSettings(song) {
    const originalCapo = Number(song.dataset.capo);
    const saved = state.songs[song.id] || {};
    const capo = saved.c ?? originalCapo;
    let steps = saved.shapeSteps ?? 0;
    if (saved.shapeSteps == null && Number.isInteger(saved.t)) {
      // Older charts saved the selected sounding key. For a custom setup,
      // keep that selection in the newly labelled shape-key control.
      const custom = saved.t !== 0 || capo !== originalCapo;
      steps = custom && song.hasAttribute('data-keyed') ? (saved.t + originalCapo) % 12 : saved.t;
    }
    return { steps, capo, originalCapo };
  }

  function renderSong(song) {
    const { steps, capo, originalCapo } = songSettings(song);
    // Stored chords are concert pitches at the original capo. Convert those
    // to shapes once, then apply the player's chosen shape transposition.
    const shapeMove = steps - originalCapo;
    const shapes = transposition(song.dataset.key, shapeMove);
    for (const el of $$('.ch', song)) el.textContent = shapes.chord(el.dataset.c);

    const set = (selector, text) => { const el = $(selector, song); if (el) el.textContent = text; };
    const keyed = song.hasAttribute('data-keyed');
    const offset = steps > 0 ? '+' + steps : String(steps).replace('-', '−');
    set('.tv', keyed ? shapes.key : offset);
    set('.keyv', transposition(song.dataset.key, shapeMove + capo).key);
    set('.cv', capo);
    set('.capov', capo);
    const capoTag = $('.capotag', song);
    if (capoTag) capoTag.hidden = capo === 0;
    const reset = $('.reset', song);
    if (reset) reset.hidden = steps === 0 && capo === originalCapo;
    const limit = (act, off) => { const b = $(`[data-act="${act}"]`, song); if (b) b.disabled = off; };
    limit('t-', !keyed && steps <= -11); limit('t+', !keyed && steps >= 11);
    limit('c-', capo <= 0); limit('c+', capo >= 11);
  }

  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-act]');
    if (!button) return;
    const song = button.closest('.song');
    const { steps, capo } = songSettings(song);
    const act = button.dataset.act;
    if (act === 'reset') {
      delete state.songs[song.id];
    } else {
      const nextSteps = steps + (act === 't+' ? 1 : act === 't-' ? -1 : 0);
      const nextCapo = capo + (act === 'c+' ? 1 : act === 'c-' ? -1 : 0);
      state.songs[song.id] = {
        shapeSteps: song.hasAttribute('data-keyed') ? nextSteps % 12 : nextSteps,
        c: nextCapo,
      };
    }
    save();
    renderSong(song);
  });

  // ---- search -------------------------------------------------------------
  const input = $('#q');
  const empty = $('#empty');
  const normalise = (text) => text.normalize('NFC').toLowerCase().replace(/[\u200c\u200d]/g, '').replace(/\s+/g, ' ').trim();

  function filter() {
    const query = normalise(input.value);
    const csi = /^csi\s*#?\s*(\d+)$/.exec(query);
    const byNumber = /^\d+$/.test(query);
    let shown = 0;
    for (const song of $$('.song')) {
      const hit = csi ? (song.dataset.csi || '').split(' ').includes(csi[1]) :
        !query || (byNumber ? song.dataset.n.startsWith(query) : song.dataset.q.includes(query));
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
    state.scale = SCALES[Math.min(SCALES.length - 1, Math.max(0, at + step))];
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
