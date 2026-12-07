// Film Store in the browser. Stands in for server.py: the page calls FS.api() instead of the network.
// Everything a person saves (favourites, bag, loadouts, rolls, their own NP3 files) stays in this
// browser's localStorage. build_web.py puts the catalog, NP3 files and photo lists in FS_DATA.
window.FS = (() => {
  const D = window.FS_DATA, MAX_SLOTS = 9, IMAGE = /\.(jpe?g|nef|hif|heic|nrw)$/i;
  const BY_ID = Object.fromEntries(D.films.map(f => [f.id, f]));
  const fail = msg => { throw new Error(msg) };
  const now = () => Date.now() / 1000;
  let card = null;  // the card folder picked in this visit, so a recount does not ask again

  // ---------- storage (falls back to memory when the browser refuses, e.g. some private windows) ----------
  const mem = {};
  function read(key, fallback) {
    try { const v = localStorage.getItem(key); if (v) return JSON.parse(v) } catch (e) {}
    return key in mem ? mem[key] : fallback;
  }
  function write(key, value) {
    mem[key] = value;
    try { localStorage.setItem(key, JSON.stringify(value)) } catch (e) {}
  }
  const loadState = () => Object.assign({ loadouts: {}, roll: null, history: [], favs: [], pkgs: {} }, read('fs_state', {}));
  const saveState = st => write('fs_state', st);

  // ---------- NP3 files ----------
  const fromB64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const toB64 = bytes => { let s = ''; for (const b of bytes) s += String.fromCharCode(b); return btoa(s) };
  const own = () => read('fs_np3', {});
  function np3(id) { const b = own()[id] || D.np3[id]; return b ? fromB64(b) : null }

  // ---------- packaging ----------
  function safeName(name) {
    return String(name || '').replace(/[^\p{L}\p{N} \-_]/gu, ' ').trim().split(/\s+/).join(' ').slice(0, 60) || 'package';
  }
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const pad = n => String(n).padStart(2, '0');

  function cheatSheet(title, ids, frames) {
    const rows = ids.map((id, n) => {
      const f = BY_ID[id], cam = f.camera, i = n + 1;
      const how = np3(id) ? `On the card as PICCON${pad(i)}.NP3 &rarr; import to slot C-${i}`
        : '<b>No file yet</b> &mdash; enter by hand: ' + Object.entries(f.recipe).map(([k, v]) => `${k.replace(/_/g, ' ')} ${esc(v)}`).join(', ');
      const grain = cam.grain_intensity ? `${cam.grain_size}, intensity ${cam.grain_intensity}` : 'Off';
      return `<section><h2><span>${i}</span>${esc(f.name)} <small>${esc(f.brand)}</small></h2><p class=how>${how}</p>
<table><tr><th>Film grain</th><td>${esc(grain)}</td></tr><tr><th>White balance</th><td>${esc(cam.wb)}</td></tr>
<tr><th>Active D-Lighting</th><td>${esc(cam.adl)}</td></tr><tr><th>ISO</th><td>${esc(cam.iso)}</td></tr>
<tr><th>High ISO NR</th><td>${esc(cam.nr)}</td></tr></table></section>`;
    });
    const intro = frames ? `<p class=roll>Roll of ${frames} frames. No changing film until the counter runs out.</p>` : '';
    const date = new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
    return `<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>${esc(title)}</title><style>
body{font:16px/1.45 -apple-system,system-ui,sans-serif;max-width:640px;margin:0 auto;padding:20px;color:#1c1c1c}
h1{font-size:22px;margin:0 0 4px}.sub{color:#666;margin:0 0 18px}
section{border:1px solid #ddd;border-radius:10px;padding:14px 16px;margin:0 0 12px;break-inside:avoid}
h2{font-size:17px;margin:0 0 6px}h2 span{display:inline-block;width:26px;height:26px;line-height:26px;text-align:center;
background:#1c1c1c;color:#fff;border-radius:50%;margin-right:8px;font-size:14px}h2 small{color:#777;font-weight:400}
.how{margin:0 0 8px;color:#444;font-size:14px}table{width:100%;border-collapse:collapse;font-size:14px}
th{text-align:left;font-weight:500;color:#666;width:42%;padding:3px 0}td{padding:3px 0}
.roll{background:#fff6d6;border-radius:8px;padding:10px 12px}ol{padding-left:20px;color:#444;font-size:14px}
</style><h1>${esc(title)}</h1><p class=sub>Film Store cheat sheet &middot; ${esc(date)}</p>${intro}
<ol><li>Put the card in the camera.</li><li>Photo shooting menu &rarr; Manage Picture Control &rarr; Load/save &rarr; Copy to camera.</li>
<li>Pick each film and save it to the slot shown below.</li><li>Set the camera-side settings listed for the film you're shooting. These are not stored in the file.</li></ol>
${rows.join('\n')}`;
  }

  // A package is remembered as a name and a film list, and built again whenever it is needed.
  function register(st, title, ids, frames) {
    const name = safeName(title);
    st.pkgs[name] = { title, films: ids, frames: frames || null, at: now() };
    const keep = Object.keys(st.pkgs).sort((a, b) => st.pkgs[b].at - st.pkgs[a].at).slice(0, 12);
    st.pkgs = Object.fromEntries(keep.map(k => [k, st.pkgs[k]]));
    return name;
  }
  function build(name) {
    const p = loadState().pkgs[name];
    if (!p) fail('That package no longer exists. Prepare it again.');
    const ids = p.films.filter(id => BY_ID[id]), files = [], manual = [];
    ids.forEach((id, n) => {
      const bytes = np3(id);
      if (bytes) files.push({ name: `PICCON${pad(n + 1)}.NP3`, bytes }); else manual.push(BY_ID[id].name);
    });
    return { files, manual, sheet: new TextEncoder().encode(cheatSheet(p.title, ids, p.frames)), roll: !!p.frames };
  }
  const result = (name, b) => ({ package: name, files: b.files.map(f => f.name), manual: b.manual, card: null, backup: null });

  // ---------- zip (stored, no compression: the files are tiny) ----------
  const CRC = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ (n >>> 1) : n >>> 1; return n >>> 0 });
  function crc32(bytes) { let c = ~0; for (const b of bytes) c = CRC[(c ^ b) & 255] ^ (c >>> 8); return ~c >>> 0 }
  function zip(files) {  // [{path, bytes}]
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
      local.push(h.buffer, name, f.bytes); central.push(c.buffer, name);
      offset += 30 + name.length + n;
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
    end.setUint32(12, central.reduce((a, b) => a + b.byteLength, 0), true); end.setUint32(16, offset, true);
    return new Blob([...local, ...central, end.buffer], { type: 'application/zip' });
  }
  function save(blob, filename) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  }

  function download(name) {
    const b = build(name);
    save(zip([...b.files.map(f => ({ path: 'NIKON/CUSTOMPC/' + f.name, bytes: f.bytes })), { path: 'cheat-sheet.html', bytes: b.sheet }]), name + '.zip');
  }
  function sheet(name) {
    window.open(URL.createObjectURL(new Blob([build(name).sheet], { type: 'text/html;charset=utf-8' })), '_blank');
  }

  // ---------- memory card (File System Access API: Chrome and Edge) ----------
  async function pick(mode) {
    try { return await window.showDirectoryPicker({ id: 'filmstore-card', mode }) }
    catch (e) { if (e.name === 'AbortError') return null; throw e }
  }
  const child = (dir, name, create) => dir.getDirectoryHandle(name, { create: !!create }).catch(e => { if (create) throw e; return null });

  // Frames under DCIM. RAW+JPEG pairs count as one frame. With `since`, only files changed after that time.
  async function cardFrames(root, since) {
    const frames = [], dcim = await child(root, 'DCIM');
    if (!dcim) fail(`"${root.name}" has no DCIM folder. Pick the memory card itself.`);
    async function walk(dir, path) {
      for await (const [name, h] of dir.entries()) {
        if (h.kind === 'directory') await walk(h, path + name + '/');
        else if (IMAGE.test(name) && name[0] !== '.') {
          if (since && (await h.getFile()).lastModified <= since * 1000) continue;
          frames.push(path + name.replace(/\.[^.]+$/, ''));
        }
      }
    }
    await walk(dcim, '');
    return [...new Set(frames)];
  }

  async function writeCard(name) {
    const b = build(name), root = await pick('readwrite');
    if (!root) return null;
    if (!await child(root, 'DCIM') && !confirm(`"${root.name}" has no DCIM folder, so it does not look like a card formatted in a camera. Write the files here anyway?`)) return null;
    const dir = await child(await child(root, 'NIKON', true), 'CUSTOMPC', true);
    const old = [];  // never lose what was on the card: files about to be replaced are downloaded first
    for (const f of b.files) {
      const h = await dir.getFileHandle(f.name).catch(() => null);
      if (!h) continue;
      const bytes = new Uint8Array(await (await h.getFile()).arrayBuffer());
      if (bytes.length !== f.bytes.length || bytes.some((x, i) => x !== f.bytes[i])) old.push({ path: f.name, bytes });
    }
    if (old.length) {
      const d = new Date();
      save(zip(old), `card-backup ${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}.zip`);
    }
    const put = async (folder, fname, bytes) => {
      const w = await (await folder.getFileHandle(fname, { create: true })).createWritable();
      await w.write(bytes); await w.close();
    };
    for (const f of b.files) await put(dir, f.name, f.bytes);
    await put(root, 'film-store-cheat-sheet.html', b.sheet);
    card = root;
    const st = loadState();
    if (b.roll && st.roll && st.roll.package === name && !st.roll.finished) {
      const base = await cardFrames(root).catch(() => null);
      if (base && base.length <= 20000) { st.roll.baseline = base; saveState(st) }
    }
    return { card: root.name || 'card', backup: old.length };
  }

  function setShotIn(st, shot) {
    const roll = st.roll;
    if (!roll || roll.finished) return;
    roll.shot = Math.max(0, Math.round(shot));
    roll.counted_at = now();
    if (roll.shot >= roll.frames) {
      roll.finished = true;
      st.history.unshift({ film: roll.film, frames: roll.frames, shot: roll.shot, loaded_at: roll.loaded_at, ended_at: now(), how: 'finished' });
    }
    saveState(st);
  }
  function setShot(shot) { setShotIn(loadState(), shot) }

  // Count the active roll's frames from the card. Returns the count, or null if no card was picked.
  async function recount() {
    let root = card;
    if (root && await root.queryPermission({ mode: 'read' }) !== 'granted') root = null;
    root = root || await pick('read');
    if (!root) return null;
    card = root;
    const st = loadState(), roll = st.roll;
    if (!roll || roll.finished) return null;
    let shot;
    if (roll.baseline) { const base = new Set(roll.baseline); shot = (await cardFrames(root)).filter(f => !base.has(f)).length }
    else shot = (await cardFrames(root, roll.loaded_at)).length;
    setShotIn(st, Math.max(roll.shot || 0, shot));
    return Math.max(roll.shot || 0, shot);
  }

  // ---------- the same routes server.py answers ----------
  function filmsArg(data) {
    const ids = data.films || [];
    if (!ids.length || ids.length > MAX_SLOTS || ids.some(i => !BY_ID[i]) || new Set(ids).size !== ids.length) fail(`Pick 1 to ${MAX_SLOTS} films.`);
    return ids;
  }
  const blocked = st => !!(st.roll && !st.roll.finished);

  async function api(path, data, raw) {
    const [route, qs] = path.split('?'), q = new URLSearchParams(qs || ''), st = loadState();
    data = data || {};
    switch (route) {
      case '/api/state': {
        const mine = own();
        return { films: D.films.map(f => ({ ...f, has_np3: !!(mine[f.id] || D.np3[f.id]), own: !!mine[f.id] })),
          loadouts: st.loadouts, roll: st.roll, history: st.history.slice(0, 30), cards: [], max_slots: MAX_SLOTS,
          remote: false, web: true, can_write: !!window.showDirectoryPicker, favs: st.favs, phone_url: null };
      }
      case '/api/samples':
        return { photos: D.samples[q.get('id')] || [] };
      case '/api/np3': {  // raw file
        const id = q.get('id'), bytes = new Uint8Array(raw ? data : 0);
        if (!BY_ID[id]) fail('unknown film');
        if (bytes.length < 16 || bytes.length > 65536 || String.fromCharCode(...bytes.slice(0, 3)) !== 'NCP') fail('That does not look like a Picture Control (NP3) file.');
        write('fs_np3', { ...own(), [id]: toB64(bytes) });
        return { ok: true };
      }
      case '/api/np3/delete': {
        const mine = own(); delete mine[data.id]; write('fs_np3', mine);
        return { ok: true };
      }
      case '/api/fav': {
        if (!BY_ID[data.id]) fail('unknown film');
        st.favs = st.favs.filter(x => x !== data.id && BY_ID[x]);
        if (data.on) st.favs.push(data.id);
        saveState(st);
        return { favs: st.favs };
      }
      case '/api/loadout': {
        const ids = filmsArg(data), name = safeName(data.name);
        st.loadouts[name] = ids; saveState(st);
        return { ok: true, name };
      }
      case '/api/loadout/delete':
        delete st.loadouts[data.name]; saveState(st);
        return { ok: true };
      case '/api/package': {
        if (blocked(st)) fail('A roll is loaded. Finish it or rewind early before changing film.');
        const name = register(st, data.name || 'Camera bag', filmsArg(data));
        saveState(st);
        return result(name, build(name));
      }
      case '/api/roll/load': {
        if (blocked(st)) fail('A roll is already loaded. Finish it or rewind early first.');
        const f = BY_ID[data.film];
        if (!f || ![12, 24, 36].includes(data.frames)) fail('Pick a film and a roll length of 12, 24 or 36.');
        const name = register(st, `Roll - ${f.brand} ${f.name}`, [f.id], data.frames);
        st.roll = { film: f.id, frames: data.frames, loaded_at: now(), shot: 0, finished: false, card: null, package: name, baseline: null };
        saveState(st);
        return result(name, build(name));
      }
      case '/api/roll/rewind': {
        const roll = st.roll;
        if (roll && !roll.finished) {
          if (data.confirm !== true) fail('Confirmation required.');
          st.history.unshift({ film: roll.film, frames: roll.frames, shot: roll.shot || 0, loaded_at: roll.loaded_at, ended_at: now(), how: 'rewound early' });
        }
        st.roll = null; saveState(st);
        return { ok: true };
      }
    }
    fail('not found');
  }

  return { api, download, sheet, writeCard, recount, setShot };
})();
