/* Film Store - LUT maker.
 *
 * Turns a film's recipe into a 3D LUT (.cube), the one look format that nearly everything reads:
 * Lumix cameras load it from the card, and photo and video editors apply it to pictures from any camera.
 *
 * The recipes are written as Nikon Picture Control settings. Nikon does not publish what its sliders
 * do to a picture, so the maths here is an approximation of each control, not a copy of Nikon's
 * rendering. The LUT expects an ordinary finished picture (sRGB / Rec.709, full range) and returns one.
 *
 * Written into the page by server.py and build_web.py; also loads in Node for tests.
 */
(function (root) {
  'use strict';
  const SIZE = 33;
  const COLORS = { Red: 0, Orange: 30, Yellow: 60, Green: 120, Cyan: 180, Blue: 240, Purple: 270, Magenta: 300 };
  const CENTRES = Object.values(COLORS), NAMES = Object.keys(COLORS);
  // How much of each channel a black-and-white filter lets through.
  const FILTERS = { Off: [0.2126, 0.7152, 0.0722], Yellow: [0.30, 0.66, 0.04], Orange: [0.45, 0.50, 0.05], Red: [0.70, 0.28, 0.02], Green: [0.12, 0.80, 0.08] };
  // Strength of one slider step. These are judgement calls.
  const K = { contrast: 0.15, saturation: 0.12, hue: 0.45, chroma: 0.01, brightness: 0.003, grade: 0.0025, balance: 0.0025 };

  const num = t => parseFloat(String(t || '0').replace('+', '')) || 0;
  const clamp = x => x < 0 ? 0 : x > 1 ? 1 : x;
  const luma = (r, g, b) => 0.2126 * r + 0.7152 * g + 0.0722 * b;

  function hasLut(film) { return /^(Flexible Color|Monochrome|Flat Monochrome)$/.test(film.recipe.base) }

  function parse(film) {
    const r = film.recipe, L = { mono: r.base !== 'Flexible Color', flat: r.base === 'Flat Monochrome', contrast: num(r.contrast), saturation: num(r.saturation), filter: FILTERS[r.filter] || FILTERS.Off, blend: NAMES.map(() => [0, 0, 0]), zones: [[0, 0], [0, 0], [0, 0]], balance: 0, fog: film.fog || 0 };
    for (const part of (r.color_blender || '').split('·')) {
      const m = part.trim().match(/^(\w+)\s+(.*)$/); if (!m || !(m[1] in COLORS)) continue;
      const slot = L.blend[NAMES.indexOf(m[1])];
      for (const [, key, v] of m[2].matchAll(/(hue|chroma|brightness) ([+-]?\d+)/g)) slot[['hue', 'chroma', 'brightness'].indexOf(key)] = +v;
    }
    for (const [, zone, hue, c] of (r.color_grading || '').matchAll(/(\w+) (\d+)° ([+-]?\d+)/g)) {
      const i = ['Shadows', 'Midtones', 'Highlights'].indexOf(zone); if (i >= 0) L.zones[i] = [+hue, +c];
    }
    const bal = (r.color_grading || '').match(/Balance ([+-]?\d+)/); if (bal) L.balance = +bal[1];
    return L;
  }

  // S-curve (k > 0) or its flattening opposite (k < 0); stays monotonic for |k| <= 1.
  const curve = (x, k) => clamp(x - k * Math.sin(2 * Math.PI * x) / (2 * Math.PI));
  const hueOf = (r, g, b) => {
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn; if (d < 1e-6) return 0;
    const h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return (h * 60 + 360) % 360;
  };
  // A colour of the given hue with no brightness of its own: what a tint adds.
  function tint(hue) {
    const f = n => { const k = (n + hue / 60) % 6; return 1 - Math.max(0, Math.min(k, 4 - k, 1)) };
    const r = f(5), g = f(3), b = f(1), y = luma(r, g, b); return [r - y, g - y, b - y];
  }
  // Turn a colour around the grey axis by `deg` degrees.
  function rotate(r, g, b, deg) {
    const a = deg * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), t = (1 - c) / 3, u = s / Math.sqrt(3);
    return [r * (c + t) + g * (t - u) + b * (t + u), r * (t + u) + g * (c + t) + b * (t - u), r * (t - u) + g * (t + u) + b * (c + t)];
  }

  function shade(L, r, g, b) {
    if (L.mono) {
      const y = L.fog + (1 - L.fog) * curve(clamp(L.filter[0] * r + L.filter[1] * g + L.filter[2] * b), K.contrast * (L.contrast - (L.flat ? 1.5 : 0)));
      return [y, y, y];
    }
    // colour blender: each of eight colours can be turned, strengthened or brightened; greys are left alone
    const sat = Math.max(r, g, b) - Math.min(r, g, b);
    if (sat > 1e-6) {
      const h = hueOf(r, g, b); let i = CENTRES.length - 1;
      for (let j = 0; j < CENTRES.length; j++) if (h >= CENTRES[j]) i = j;
      const a = CENTRES[i], z = CENTRES[(i + 1) % CENTRES.length] + (i + 1 === CENTRES.length ? 360 : 0), w = (h - a) / (z - a);
      const A = L.blend[i], B = L.blend[(i + 1) % CENTRES.length], mix = n => A[n] * (1 - w) + B[n] * w;
      const m = Math.min(1, sat / 0.25), mask = m * m * (3 - 2 * m);
      [r, g, b] = rotate(r, g, b, K.hue * mix(0) * mask);
      const y = luma(r, g, b), c = Math.max(0, 1 + K.chroma * mix(1) * mask), d = K.brightness * mix(2) * mask;
      r = y + (r - y) * c + d; g = y + (g - y) * c + d; b = y + (b - y) * c + d;
    }
    let y = luma(r, g, b); const s = Math.max(0, 1 + K.saturation * L.saturation);
    r = y + (r - y) * s; g = y + (g - y) * s; b = y + (b - y) * s;
    const k = K.contrast * L.contrast; r = curve(clamp(r), k); g = curve(clamp(g), k); b = curve(clamp(b), k);
    // expired film: fog lifts black, which no Picture Control setting can do
    if (L.fog) { r = L.fog + (1 - L.fog) * r; g = L.fog + (1 - L.fog) * g; b = L.fog + (1 - L.fog) * b }
    // colour grading: a tint each for shadows, midtones and highlights
    y = clamp(luma(r, g, b) - K.balance * L.balance);
    const w = [(1 - y) * (1 - y), 2 * y * (1 - y), y * y];
    for (let i = 0; i < 3; i++) if (L.zones[i][1]) {
      const t = tint(L.zones[i][0]), a = K.grade * L.zones[i][1] * w[i];
      r += t[0] * a; g += t[1] * a; b += t[2] * a;
    }
    return [clamp(r), clamp(g), clamp(b)];
  }

  /** The .cube file for a film, as text. */
  function cube(film, title) {
    if (!hasLut(film)) throw new Error('No LUT for ' + film.name + ': it is built on a Nikon-only look.');
    const L = parse(film), out = ['TITLE "' + String(title || film.name).replace(/[^\x20-\x7e]|"/g, '') + '"',
      '#LUMIXPHOTOSTYLE STD', '# Film Store - ' + film.brand + ' ' + film.name + ' - for sRGB / Rec.709 pictures, full range', 'LUT_3D_SIZE ' + SIZE, ''];
    const n = SIZE - 1;
    for (let b = 0; b < SIZE; b++) for (let g = 0; g < SIZE; g++) for (let r = 0; r < SIZE; r++)
      out.push(shade(L, r / n, g / n, b / n).map(v => v.toFixed(5)).join(' '));
    return out.join('\n') + '\n';
  }

  /** File names of at most eight letters and digits (what a Lumix needs on an SD card), unique in the set. */
  function names(films) {
    const used = new Set(), out = {};
    for (const f of films) {
      const base = (f.name.replace(/[^A-Za-z0-9]/g, '') || 'FILM').toUpperCase();
      let name = base.slice(0, 8), i = 2;
      while (used.has(name)) { const tail = String(i++); name = base.slice(0, 8 - tail.length) + tail }
      used.add(name); out[f.id] = name;
    }
    return out;
  }

  // ---------- zip (stored, no compression) ----------
  const CRC = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ (n >>> 1) : n >>> 1; return n >>> 0 });
  function crc32(bytes) { let c = ~0; for (const b of bytes) c = CRC[(c ^ b) & 255] ^ (c >>> 8); return ~c >>> 0 }
  function zip(files) {  // [{path, bytes}] -> Uint8Array
    const enc = new TextEncoder(), d = new Date(), local = [], central = [];
    const time = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
    const date = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
    let offset = 0;
    for (const f of files) {
      const name = enc.encode(f.path), crc = crc32(f.bytes), n = f.bytes.length;
      const h = new DataView(new ArrayBuffer(30));
      h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x800, true);
      h.setUint16(10, time, true); h.setUint16(12, date, true); h.setUint32(14, crc, true);
      h.setUint32(18, n, true); h.setUint32(22, n, true); h.setUint16(26, name.length, true);
      const c = new DataView(new ArrayBuffer(46));
      c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x800, true);
      c.setUint16(12, time, true); c.setUint16(14, date, true); c.setUint32(16, crc, true);
      c.setUint32(20, n, true); c.setUint32(24, n, true); c.setUint16(28, name.length, true); c.setUint32(42, offset, true);
      local.push(new Uint8Array(h.buffer), name, f.bytes); central.push(new Uint8Array(c.buffer), name);
      offset += 30 + name.length + n;
    }
    const end = new DataView(new ArrayBuffer(22)), size = central.reduce((a, b) => a + b.length, 0);
    end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
    end.setUint32(12, size, true); end.setUint32(16, offset, true);
    const parts = [...local, ...central, new Uint8Array(end.buffer)], all = new Uint8Array(offset + size + 22);
    let o = 0; for (const p of parts) { all.set(p, o); o += p.length }
    return all;
  }

  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  /** The printable sheet that goes with a set of LUTs. `steps` is a list of HTML strings. */
  function sheet(title, films, fileNames, steps) {
    const rows = films.map(f => {
      const c = f.camera || {};
      return `<section><h2>${esc(f.brand)} ${esc(f.name)} <small>${esc(fileNames[f.id])}.cube</small></h2><p class=how>${esc(f.look)}</p>
<table><tr><th>ISO</th><td>${esc(c.iso || '')}</td></tr><tr><th>White balance</th><td>${esc((c.wb || '').replace(/, shift.*$/, ''))}</td></tr><tr><th>Grain</th><td>${c.grain_intensity ? esc(c.grain_size) + ', strength ' + c.grain_intensity + ' of 6' : 'Off'}</td></tr></table></section>`;
    });
    return `<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>${esc(title)}</title><style>
body{font:16px/1.45 -apple-system,system-ui,sans-serif;max-width:640px;margin:0 auto;padding:20px;color:#1c1c1c}
h1{font-size:22px;margin:0 0 4px}.sub{color:#666;margin:0 0 18px}section{border:1px solid #ddd;border-radius:10px;padding:14px 16px;margin:0 0 12px;break-inside:avoid}
h2{font-size:17px;margin:0 0 6px}h2 small{color:#777;font-weight:400}.how{margin:0 0 8px;color:#444;font-size:14px}table{width:100%;border-collapse:collapse;font-size:14px}
th{text-align:left;font-weight:500;color:#666;width:42%;padding:3px 0}td{padding:3px 0}ol{padding-left:20px;color:#444;font-size:14px}
</style><h1>${esc(title)}</h1><p class=sub>Film Store cheat sheet &middot; ${new Date().toISOString().slice(0, 10)}</p>
<ol>${steps.map(s => '<li>' + s + '</li>').join('')}<li>ISO, white balance and grain are not part of a LUT. Set them by hand; each film's values are below.</li></ol>
${rows.join('\n')}`;
  }

  /** Everything for a set of films: [{path, bytes}], ready to zip. LUT files sit at the top level. */
  function pack(title, films, steps) {
    const enc = new TextEncoder(), fileNames = names(films);
    return [...films.map(f => ({ path: fileNames[f.id] + '.cube', bytes: enc.encode(cube(f)) })),
      { path: 'cheat-sheet.html', bytes: enc.encode(sheet(title, films, fileNames, steps)) }];
  }

  function save(bytes, filename, type) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([bytes], { type: type || 'application/octet-stream' })); a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  }

  const api = { SIZE, hasLut, parse, shade, cube, names, zip, sheet, pack, save };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.LUT = api;
})(typeof window !== 'undefined' ? window : globalThis);
