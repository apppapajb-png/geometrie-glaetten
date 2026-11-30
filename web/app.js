/* Geometrie Glätten – iPhone-Web-App (JB)
   Oberfläche + Zeichnen. Die Berechnung läuft in worker.js (Python/Pyodide). */
'use strict';
const VERSION = '2.0.1';
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

// ------------------------------------------------------------------ Worker
const worker = new Worker('worker.js?v=' + VERSION);
let pyBereit = false;
let naechsteId = 1;
const offen = new Map();
worker.onmessage = (ev) => {
  const m = ev.data;
  if (m.typ === 'status') { const pt = $('#py-text'); if (pt) pt.textContent = m.text; $('#arbeit-text').textContent = m.text; return; }
  if (m.typ === 'bereit') { pyBereit = true; infoZeile(); knoepfe(); return; }
  if (m.typ === 'fehler' && !m.id) {
    $('#t-info').textContent = '⚠︎ ' + m.text + ' – beim ersten Start ist Internet nötig. Seite neu laden.';
    return;
  }
  const p = offen.get(m.id); if (!p) return; offen.delete(m.id);
  m.ok ? p.ok(m.res) : p.err(new Error(m.text));
};
function rufe(cmd, ...args) {
  return new Promise((ok, err) => {
    const id = naechsteId++; offen.set(id, { ok, err });
    const transfer = args.filter(a => a instanceof Uint8Array).map(a => a.buffer);
    worker.postMessage({ id, cmd, args }, transfer);
  });
}
async function arbeite(text, fn) {
  $('#arbeit-text').textContent = pyBereit ? text : 'Rechen-Bibliotheken werden geladen …';
  $('#arbeit').classList.add('an');
  try { return await fn(); }
  catch (e) { meldung('⚠︎ ' + e.message, 5000); throw e; }
  finally { $('#arbeit').classList.remove('an'); }
}

// ------------------------------------------------------------------ Zustand
let doc = null;          // Antwort von bruecke.zustand()
let selK = -1, selS = -1;
let ansicht = 'beide', zeigPkt = true, zeigKn = true, modus = 'A';
let scale = 1, ox = 0, oy = 0;
const lsGet = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch { /* privat */ } };
let hgModus = lsGet('gg-hg', 'auto');

// ------------------------------------------------------------------ Farben (wie Desktop-Version)
const PAL_DUNKEL = { bg: '#1f2430', linie: '#4fa3ff', bogen: '#52d273', orig: '#7a8296', sel: '#ffd400', kurz: '#ff4d4d', ws: '#2a3142', wsrand: '#566080', knick: '#ff4dff', punkt: '#c0c8d8', akzent: '#ff8c2a', raster: '#262c3a' };
const PAL_HELL = { bg: '#eaf0f6', linie: '#1565c0', bogen: '#00897b', orig: '#9aa7b6', sel: '#ff6f00', kurz: '#d32f2f', ws: '#f3e3c3', wsrand: '#b08a50', knick: '#c2185b', punkt: '#5b6b7f', akzent: '#ff6f00', raster: '#e8ecf2' };
const HG = { 'Weiß': ['hell', '#ffffff'], 'Hell': ['hell', '#eaf0f6'], 'Dunkel': ['dunkel', '#1f2430'], 'Schwarz': ['dunkel', '#000000'] };
const dunkelMQ = matchMedia('(prefers-color-scheme: dark)');
function farben() {
  let m = hgModus;
  if (m === 'auto') m = dunkelMQ.matches ? 'Dunkel' : 'Weiß';
  const [basis, bg] = HG[m] || HG['Weiß'];
  return { ...(basis === 'hell' ? PAL_HELL : PAL_DUNKEL), bg };
}
dunkelMQ.addEventListener?.('change', () => zeichne());

// ------------------------------------------------------------------ Geometrie (Gegenstück zu Python)
// Segment: ['L', x0,y0, x1,y1]  |  ['A', x0,y0, x1,y1, cx,cy, r, cw]
const TWO_PI = Math.PI * 2;
const P0 = s => [s[1], s[2]], P1 = s => [s[3], s[4]];
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const mod = (a, n) => ((a % n) + n) % n;
function sweep(s) {
  const [cx, cy, , cw] = [s[5], s[6], s[7], s[8]];
  const a0 = Math.atan2(s[2] - cy, s[1] - cx), a1 = Math.atan2(s[4] - cy, s[3] - cx);
  let sw = mod(cw ? a0 - a1 : a1 - a0, TWO_PI);
  if (sw < 1e-9 && dist(P0(s), P1(s)) < 1e-6) sw = TWO_PI;
  return sw;
}
const segLen = s => s[0] === 'L' ? dist(P0(s), P1(s)) : s[7] * sweep(s);
function tan(s, ende) {
  let d;
  if (s[0] === 'L') d = [s[3] - s[1], s[4] - s[2]];
  else {
    const p = ende ? P1(s) : P0(s); const rx = p[0] - s[5], ry = p[1] - s[6];
    d = s[8] ? [ry, -rx] : [-ry, rx];
  }
  const n = Math.hypot(d[0], d[1]) || 1; return [d[0] / n, d[1] / n];
}
function knick(a, b) {
  const t1 = tan(a, true), t2 = tan(b, false);
  return Math.abs(Math.atan2(t1[0] * t2[1] - t1[1] * t2[0], t1[0] * t2[0] + t1[1] * t2[1])) * 180 / Math.PI;
}
function arcPts(s, step) {
  const sw = sweep(s), r = s[7]; const n = Math.max(2, Math.min(400, Math.floor(sw * r / step) + 1));
  const a0 = Math.atan2(s[2] - s[6], s[1] - s[5]), sg = s[8] ? -1 : 1; const out = [];
  for (let k = 0; k <= n; k++) { const a = a0 + sg * sw * k / n; out.push([s[5] + r * Math.cos(a), s[6] + r * Math.sin(a)]); }
  return out;
}
function distSeg(p, s) {
  if (s[0] === 'L') {
    const ax = s[1], ay = s[2], dx = s[3] - ax, dy = s[4] - ay, L = dx * dx + dy * dy;
    const t = L === 0 ? 0 : Math.max(0, Math.min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L));
    return Math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy);
  }
  const ang = Math.atan2(p[1] - s[6], p[0] - s[5]), a0 = Math.atan2(s[2] - s[6], s[1] - s[5]);
  const rel = mod(s[8] ? a0 - ang : ang - a0, TWO_PI);
  if (rel <= sweep(s) + 1e-9) return Math.abs(dist(p, [s[5], s[6]]) - s[7]);
  return Math.min(dist(p, P0(s)), dist(p, P1(s)));
}
const istZu = segs => segs.length > 0 && dist(P0(segs[0]), P1(segs[segs.length - 1])) < 1e-3;
const aktuell = k => k.neu ?? k.orig;
const segsAnzeige = k => ansicht === 'original' ? k.orig : aktuell(k);
const fz = (v, n = 3) => Number(v).toLocaleString('de-DE', { minimumFractionDigits: n, maximumFractionDigits: n });

// ------------------------------------------------------------------ Zeichnen
const cv = $('#cv'); const ctx = cv.getContext('2d');
let W = 0, H = 0, dpr = 1;
function groesse() {
  const r = cv.getBoundingClientRect(); dpr = Math.min(window.devicePixelRatio || 1, 3);
  const altW = W, altH = H; W = r.width; H = r.height;
  cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
  if (altW && doc) { ox += (W - altW) / 2; oy += (H - altH) / 2; }
  zeichne();
}
new ResizeObserver(groesse).observe(cv);
const w2s = p => [p[0] * scale + ox, -p[1] * scale + oy];
const s2w = (x, y) => [(x - ox) / scale, -(y - oy) / scale];

function einpassen() {
  if (!doc) return;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const nimm = (x, y) => { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); };
  for (const k of doc.konturen) for (const s of k.orig) { nimm(s[1], s[2]); nimm(s[3], s[4]); }
  if (doc.wp) { nimm(0, 0); nimm(doc.wp[0], doc.wp[1]); }
  if (!isFinite(x0)) return;
  const rand = 24;
  scale = Math.min((W - 2 * rand) / Math.max(x1 - x0, 1), (H - 2 * rand - 40) / Math.max(y1 - y0, 1));
  ox = W / 2 - (x0 + x1) / 2 * scale; oy = (H + 40) / 2 + (y0 + y1) / 2 * scale;
  zeichne();
}

let zeichneGeplant = false;
function zeichne() {
  if (zeichneGeplant) return; zeichneGeplant = true;
  requestAnimationFrame(() => { zeichneGeplant = false; zeichneJetzt(); });
}
function zeichneJetzt() {
  const F = farben();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = F.bg; ctx.fillRect(0, 0, W, H);
  if (!doc) return;
  if (doc.wp) {
    const a = w2s([0, 0]), b = w2s([doc.wp[0], doc.wp[1]]);
    ctx.fillStyle = F.ws; ctx.strokeStyle = F.wsrand; ctx.lineWidth = 1;
    ctx.fillRect(a[0], b[1], b[0] - a[0], a[1] - b[1]); ctx.strokeRect(a[0], b[1], b[0] - a[0], a[1] - b[1]);
  }
  const kurz = zahl('#p-kurz', 1.0); const step = Math.max(0.05, 2 / scale);
  ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  const pfad = (s) => {
    ctx.beginPath();
    if (s[0] === 'L') { const a = w2s(P0(s)), b = w2s(P1(s)); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }
    else { const pts = arcPts(s, step); pts.forEach((p, i) => { const q = w2s(p); i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); }); }
    ctx.stroke();
  };
  // 1) Original grau darunter
  if (ansicht === 'beide') {
    ctx.strokeStyle = F.orig; ctx.lineWidth = 3;
    for (const k of doc.konturen) if (k.neu) for (const s of k.orig) pfad(s);
  }
  // 2) aktuelle Geometrie
  for (const k of doc.konturen) {
    const segs = segsAnzeige(k); const gew = k.i === selK;
    segs.forEach((s, i) => {
      let col = s[0] === 'L' ? F.linie : F.bogen, w = gew ? 2.2 : 1.6;
      if (segLen(s) < kurz) col = F.kurz;
      if (gew && i === selS) { col = F.sel; w = 5; }
      ctx.strokeStyle = col; ctx.lineWidth = w; pfad(s);
    });
    if (zeigPkt && scale > 0.6) {
      ctx.fillStyle = F.punkt;
      for (const s of segs) { const q = w2s(P0(s)); ctx.beginPath(); ctx.arc(q[0], q[1], 1.8, 0, TWO_PI); ctx.fill(); }
    }
    if (zeigKn) {
      const zu = istZu(segs); ctx.strokeStyle = F.knick; ctx.lineWidth = 1.8;
      for (let i = zu ? 0 : 1; i < segs.length; i++) {
        if (knick(segs[(i - 1 + segs.length) % segs.length], segs[i]) > 5) {
          const q = w2s(P0(segs[i])); ctx.beginPath(); ctx.arc(q[0], q[1], 4, 0, TWO_PI); ctx.stroke();
        }
      }
    }
  }
  // 3) Zacken
  ctx.strokeStyle = F.kurz; ctx.lineWidth = 2;
  for (const k of doc.konturen) {
    const segs = segsAnzeige(k); const idx = ansicht === 'original' ? k.zacken_orig : k.zacken;
    for (const i of idx) {
      const q = w2s(P0(segs[i])); ctx.beginPath(); ctx.arc(q[0], q[1], 9, 0, TWO_PI);
      ctx.moveTo(q[0] - 6, q[1] - 6); ctx.lineTo(q[0] + 6, q[1] + 6); ctx.moveTo(q[0] - 6, q[1] + 6); ctx.lineTo(q[0] + 6, q[1] - 6); ctx.stroke();
    }
  }
  // 4) Startpunkt + Richtung der gewählten Kontur
  const k = doc.konturen[selK];
  if (k) {
    const segs = segsAnzeige(k);
    if (segs.length) {
      const q = w2s(P0(segs[0])), t = tan(segs[0], false);
      const e = [q[0] + t[0] * 26, q[1] - t[1] * 26];
      ctx.strokeStyle = F.akzent; ctx.fillStyle = F.akzent; ctx.lineWidth = 2.2;
      ctx.beginPath(); ctx.arc(q[0], q[1], 6, 0, TWO_PI); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(q[0], q[1]); ctx.lineTo(e[0], e[1]); ctx.stroke();
      const a = Math.atan2(e[1] - q[1], e[0] - q[0]);
      ctx.beginPath(); ctx.moveTo(e[0], e[1]);
      ctx.lineTo(e[0] - 9 * Math.cos(a - 0.45), e[1] - 9 * Math.sin(a - 0.45));
      ctx.lineTo(e[0] - 9 * Math.cos(a + 0.45), e[1] - 9 * Math.sin(a + 0.45)); ctx.closePath(); ctx.fill();
    }
  }
}

// ------------------------------------------------------------------ Touch / Maus
const zeiger = new Map();
let geste = null;      // {typ:'pan'|'pinch', ...}
let tippStart = null, letzterTipp = 0;
cv.addEventListener('pointerdown', (e) => {
  cv.setPointerCapture(e.pointerId);
  zeiger.set(e.pointerId, [e.offsetX, e.offsetY]);
  if (zeiger.size === 1) { tippStart = { x: e.offsetX, y: e.offsetY, t: performance.now() }; geste = { typ: 'pan', x: e.offsetX, y: e.offsetY }; }
  else if (zeiger.size === 2) { tippStart = null; geste = pinchStart(); }
});
function pinchStart() {
  const [a, b] = [...zeiger.values()];
  return { typ: 'pinch', d: dist(a, b), m: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], scale, ox, oy };
}
cv.addEventListener('pointermove', (e) => {
  if (!zeiger.has(e.pointerId)) { koord(e.offsetX, e.offsetY); return; }
  zeiger.set(e.pointerId, [e.offsetX, e.offsetY]);
  if (tippStart && Math.hypot(e.offsetX - tippStart.x, e.offsetY - tippStart.y) > 8) tippStart = null;
  if (!doc || !geste) return;
  if (geste.typ === 'pan' && zeiger.size === 1) {
    ox += e.offsetX - geste.x; oy += e.offsetY - geste.y; geste.x = e.offsetX; geste.y = e.offsetY; zeichne();
  } else if (geste.typ === 'pinch' && zeiger.size >= 2) {
    const [a, b] = [...zeiger.values()];
    const f = dist(a, b) / (geste.d || 1); const m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const ns = Math.max(0.005, Math.min(5000, geste.scale * f));
    const w = [(geste.m[0] - geste.ox) / geste.scale, -(geste.m[1] - geste.oy) / geste.scale];
    scale = ns; ox = m[0] - w[0] * ns; oy = m[1] + w[1] * ns; zeichne();
  }
  koord(e.offsetX, e.offsetY);
});
function ende(e) {
  zeiger.delete(e.pointerId);
  if (zeiger.size === 1) { const [p] = [...zeiger.values()]; geste = { typ: 'pan', x: p[0], y: p[1] }; }
  else if (zeiger.size === 0) {
    geste = null;
    if (tippStart && e.type === 'pointerup' && performance.now() - tippStart.t < 350) {
      const jetzt = performance.now();
      if (jetzt - letzterTipp < 300) { einpassen(); letzterTipp = 0; }
      else { letzterTipp = jetzt; tippe(tippStart.x, tippStart.y, e.pointerType === 'touch'); }
    }
    tippStart = null;
  }
}
cv.addEventListener('pointerup', ende);
cv.addEventListener('pointercancel', ende);
cv.addEventListener('wheel', (e) => {
  e.preventDefault(); if (!doc) return;
  const f = Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015));
  const w = s2w(e.offsetX, e.offsetY); scale *= f; ox = e.offsetX - w[0] * scale; oy = e.offsetY + w[1] * scale; zeichne();
}, { passive: false });
// iOS-Safari: eigene Gesten-Events nicht als Seiten-Zoom durchlassen
for (const t of ['gesturestart', 'gesturechange', 'gestureend']) document.addEventListener(t, e => e.preventDefault());

function koord(x, y) {
  if (!doc) return; const w = s2w(x, y);
  $('#koord').textContent = `X ${fz(w[0], 2)}  Y ${fz(w[1], 2)}`;
}
function tippe(x, y, finger) {
  if (!doc) return;
  const p = s2w(x, y); const lim = (finger ? 22 : 8) / scale; let best = null;
  for (const k of doc.konturen) segsAnzeige(k).forEach((s, i) => {
    const d = distSeg(p, s); if (d < lim && (!best || d < best[0])) best = [d, k.i, i];
  });
  koord(x, y);
  if (!best) { if (selS >= 0) { selS = -1; segInfo(); zeichne(); } return; }
  const neueK = best[1] !== selK;
  selK = best[1]; selS = best[2];
  if (neueK) { konturListe(); segTabelle(); }
  segInfo(); markiereZeile(); zeichne();
}

// ------------------------------------------------------------------ Panel / Tabs
let aktTab = 'glaetten';
function zeigeTab(t) {
  aktTab = t;
  $$('nav.tabs button').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tab === t)));
  $$('.inhalt').forEach(d => d.hidden = d.id !== 'tab-' + t);
  $('#panel').classList.remove('zu');
  if (t === 'segment') { segTabelle(); segInfo(); }
}
$$('nav.tabs button').forEach(b => b.addEventListener('click', () => zeigeTab(b.dataset.tab)));
// Griff: tippen = auf/zu, ziehen = Höhe
(() => {
  const g = $('#griff'), p = $('#panel'); let y0 = null, h0 = 0, bewegt = false;
  g.addEventListener('pointerdown', e => { g.setPointerCapture(e.pointerId); y0 = e.clientY; h0 = p.getBoundingClientRect().height; bewegt = false; p.style.transition = 'none'; });
  g.addEventListener('pointermove', e => {
    if (y0 === null) return; const dy = e.clientY - y0; if (Math.abs(dy) > 4) bewegt = true;
    if (bewegt) { p.classList.remove('zu'); p.style.setProperty('--panel-h', Math.max(110, h0 - dy) + 'px'); }
  });
  const los = () => {
    if (y0 === null) return; p.style.transition = '';
    if (!bewegt) p.classList.toggle('zu');
    else if (p.getBoundingClientRect().height < 150) { p.classList.add('zu'); p.style.removeProperty('--panel-h'); }
    y0 = null;
  };
  g.addEventListener('pointerup', los); g.addEventListener('pointercancel', los);
})();

function zahl(sel, d) { const v = parseFloat(String($(sel).value).replace(',', '.')); return isFinite(v) ? v : d; }
function param() { return { mode: modus, sigma: zahl('#p-sig', 0.08), tol: zahl('#p-tol', 0.05), eck: zahl('#p-eck', 40), lang: zahl('#p-lang', 15) }; }

let meldTimer = 0;
function meldung(t, ms = 2600) {
  const s = $('#status'); s.textContent = t; s.classList.add('an');
  clearTimeout(meldTimer); meldTimer = setTimeout(() => s.classList.remove('an'), ms);
}
function infoZeile() {
  if (!doc) { $('#t-name').textContent = 'Geometrie Glätten'; if (pyBereit) $('#t-info').textContent = 'Bereit – Datei öffnen'; return; }
  $('#t-name').textContent = doc.name;
  const n = doc.konturen.reduce((a, k) => a + k.vor, 0);
  const txt = `${doc.konturen.length} Konturen · ${n} Segmente` + (doc.bearbeitungen ? ` · ${doc.bearbeitungen} Bearbeitungen` : '');
  if (pyBereit) $('#t-info').textContent = txt;
}
function knoepfe() {
  const da = !!doc;
  for (const id of ['#b-speichern', '#b-holz', '#b-glaetten', '#b-reset']) $(id).disabled = !da;
  $('#b-undo').disabled = !da || !doc.undo;
  $('#oben-links').hidden = $('#unten-rechts').hidden = $('#koord').hidden = !da;
  $('#leer').hidden = da;
  if (!da) return;
  const v = doc.konturen.reduce((a, k) => a + k.vor, 0), n = doc.konturen.reduce((a, k) => a + aktuell(k).length, 0);
  $('#s-vor').textContent = v; $('#s-nach').textContent = n;
  $('#s-pct').textContent = v ? (n < v ? '−' : '') + Math.round(100 * Math.abs(v - n) / v) + ' %' : '–';
}

function konturListe() {
  const ul = $('#konturliste'); ul.textContent = '';
  $('#k-leer').hidden = !!(doc && doc.konturen.length);
  if (!doc) return;
  const kurz = zahl('#p-kurz', 1.0);
  for (const k of doc.konturen) {
    const li = document.createElement('li'); if (k.i === selK) li.className = 'gewaehlt';
    const h = document.createElement('button'); h.className = 'haken'; h.setAttribute('role', 'checkbox');
    h.setAttribute('aria-checked', String(k.aktiv)); h.setAttribute('aria-label', 'Glätten an/aus');
    h.innerHTML = '<span>' + (k.aktiv ? '✓' : '') + '</span>';
    h.addEventListener('click', async (e) => { e.stopPropagation(); setzeDoc(await rufe('umschalten', k.i)); });
    const t = document.createElement('div'); t.className = 'txt';
    const b = document.createElement('b'); b.textContent = k.name;
    const sm = document.createElement('small');
    const a = aktuell(k); const nk = a.filter(s => segLen(s) < kurz).length;
    sm.textContent = `${k.vor}${k.nach != null ? ' → ' + k.nach : ''} Segm.` + (k.boegen ? ` · ${k.boegen} Bögen` : '')
      + (k.abw != null ? ` · Abw. ${fz(k.abw, 2)} mm` : '') + (nk ? ` · ${nk} kurz` : '') + (k.werkstueck ? ' · Werkstück' : '');
    t.append(b, sm); li.append(h, t);
    if (k.zacken.length) { const z = document.createElement('span'); z.className = 'badge'; z.textContent = k.zacken.length + ' Zacken'; li.append(z); }
    li.addEventListener('click', () => { selK = k.i; selS = -1; konturListe(); segTabelle(); segInfo(); zeichne(); });
    ul.append(li);
  }
}

const MAX_ZEILEN = 1500;
function segTabelle() {
  const tb = $('#segtab'); tb.textContent = '';
  const k = doc?.konturen[selK]; if (!k || aktTab !== 'segment') return;
  const segs = segsAnzeige(k); const zu = istZu(segs); const kurz = zahl('#p-kurz', 1.0);
  const frag = document.createDocumentFragment();
  segs.slice(0, MAX_ZEILEN).forEach((s, i) => {
    const kn = (i > 0 || zu) ? knick(segs[(i - 1 + segs.length) % segs.length], s) : 0;
    const tr = document.createElement('tr'); tr.dataset.i = i;
    tr.className = (segLen(s) < kurz ? 'kurz' : kn > 5 ? 'knick' : '') + (i === selS ? ' sel' : '');
    tr.innerHTML = `<td>${i + 1}</td><td>${s[0] === 'L' ? 'Linie' : 'Bogen'}</td><td>${fz(segLen(s))}</td><td>${s[0] === 'A' ? fz(s[7]) : ''}</td><td>${fz(kn, 1)}</td>`;
    frag.append(tr);
  });
  tb.append(frag);
  if (segs.length > MAX_ZEILEN) { const tr = document.createElement('tr'); tr.innerHTML = `<td colspan="5">… ${segs.length - MAX_ZEILEN} weitere</td>`; tb.append(tr); }
}
$('#segtab').addEventListener('click', (e) => {
  const tr = e.target.closest('tr[data-i]'); if (!tr) return;
  selS = +tr.dataset.i; segInfo(); markiereZeile(); zeichne();
});
function markiereZeile() {
  $$('#segtab tr.sel').forEach(t => t.classList.remove('sel'));
  const tr = $(`#segtab tr[data-i="${selS}"]`); if (tr) { tr.classList.add('sel'); tr.scrollIntoView({ block: 'nearest' }); }
}
function segInfo() {
  const el = $('#eig'); const k = doc?.konturen[selK];
  if (!k) { el.textContent = 'Tippe in der Grafik auf ein Segment.'; return; }
  const segs = segsAnzeige(k); const zu = istZu(segs); const n = segs.length;
  const zack = ansicht === 'original' ? k.zacken_orig : k.zacken;
  if (selS < 0 || selS >= n) {
    const L = segs.reduce((a, s) => a + segLen(s), 0);
    let kn = 0; for (let i = zu ? 0 : 1; i < n; i++) if (knick(segs[(i - 1 + n) % n], segs[i]) > 5) kn++;
    el.textContent = `Kontur: ${k.name}\n\nSegmente    : ${n}\n  Linien    : ${segs.filter(s => s[0] === 'L').length}\n  Bögen     : ${segs.filter(s => s[0] === 'A').length}\n`
      + `Länge ges.  : ${fz(L, 2)} mm\nGeschlossen : ${zu ? 'ja' : 'nein'}\nkürzestes   : ${fz(Math.min(...segs.map(segLen)), 3)} mm\n`
      + `Zacken      : ${zack.length}\nKnicke > 5° : ${kn}\n`
      + (k.abw != null ? `\nAbweichung zum Original: ${fz(k.abw, 3)} mm` : '\n(noch nicht geglättet)') + `\n\nBearbeitung: ${k.info}`;
    return;
  }
  const i = selS, s = segs[i];
  const kv = (i > 0 || zu) ? knick(segs[(i - 1 + n) % n], s) : null;
  const kn = (i < n - 1 || zu) ? knick(s, segs[(i + 1) % n]) : null;
  const z = [`Segment ${i + 1} von ${n}  (${ansicht !== 'original' && k.neu ? 'Neu' : 'Original'})`,
    `Typ        : ${s[0] === 'L' ? 'LINIE' : 'BOGEN'}`,
    `Start X/Y  : ${fz(s[1], 4)} / ${fz(s[2], 4)}`, `Ende  X/Y  : ${fz(s[3], 4)} / ${fz(s[4], 4)}`,
    `Länge      : ${fz(segLen(s), 4)} mm`];
  if (s[0] === 'L') z.push(`Winkel     : ${fz(Math.atan2(s[4] - s[2], s[3] - s[1]) * 180 / Math.PI, 3)} °`);
  else z.push(`Radius     : ${fz(s[7], 4)} mm`, `Mitte X/Y  : ${fz(s[5], 4)} / ${fz(s[6], 4)}`,
    `Öffnung    : ${fz(sweep(s) * 180 / Math.PI, 3)} °`, `Drehsinn   : ${s[8] ? 'CW, G2' : 'CCW, G3'}`, `Sehne      : ${fz(dist(P0(s), P1(s)), 4)} mm`);
  z.push(`Knick davor : ${kv == null ? '–' : fz(kv, 2) + ' °'}`, `Knick danach: ${kn == null ? '–' : fz(kn, 2) + ' °'}`);
  if (segLen(s) < zahl('#p-kurz', 1.0)) z.push('⚠︎ kurzes Segment');
  if (zack.includes(i) || zack.includes((i + 1) % n)) z.push('⚠︎ ZACKE / Rückläufer – wird beim Glätten entfernt');
  el.textContent = z.join('\n');
}
function schritt(d) {
  const k = doc?.konturen[selK]; if (!k) return; const n = segsAnzeige(k).length; if (!n) return;
  selS = selS < 0 ? (d > 0 ? 0 : n - 1) : mod(selS + d, n); segInfo(); markiereZeile(); zeichne();
}
$('#b-vor').addEventListener('click', () => schritt(-1));
$('#b-nach').addEventListener('click', () => schritt(1));
$('#b-kontur').addEventListener('click', () => { selS = -1; segInfo(); markiereZeile(); zeichne(); });

function setzeDoc(d, passen = false) {
  doc = d;
  if (!doc) { selK = selS = -1; }
  else {
    if (selK >= doc.konturen.length || selK < 0) selK = doc.konturen.length ? 0 : -1;
    const k = doc.konturen[selK]; if (k && selS >= segsAnzeige(k).length) selS = -1;
  }
  infoZeile(); knoepfe(); konturListe(); segTabelle(); segInfo();
  passen ? einpassen() : zeichne();
}

// ------------------------------------------------------------------ Datei öffnen
const dateiInput = $('#datei');
const oeffnen = () => { dateiInput.value = ''; dateiInput.click(); };
$('#b-oeffnen').addEventListener('click', oeffnen);
$('#b-oeffnen2').addEventListener('click', oeffnen);
dateiInput.addEventListener('change', async () => {
  const f = dateiInput.files[0]; if (!f) return;
  const ext = f.name.split('.').pop().toLowerCase();
  if (!['pgmx', 'xcs', 'dxf'].includes(ext)) { meldung('Bitte eine .pgmx, .xcs oder .dxf wählen'); return; }
  await ladeBytes(f.name, new Uint8Array(await f.arrayBuffer()));
});
async function ladeBytes(name, bytes) {
  try {
    const d = await arbeite('Öffne ' + name + ' …', () => rufe('laden', name, bytes));
    selK = 0; selS = -1; setzeDoc(d, true); zeigeTab('glaetten');
    meldung(`${d.konturen.length} Konturen geladen`);
  } catch { /* Meldung schon angezeigt */ }
}
$('#b-beispiel').addEventListener('click', async () => {
  const r = await fetch('beispiel.dxf'); await ladeBytes('beispiel.dxf', new Uint8Array(await r.arrayBuffer()));
});

// ------------------------------------------------------------------ Glätten
$$('#modus button').forEach(b => b.addEventListener('click', () => {
  modus = b.dataset.v; $$('#modus button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
  $('#p-tol').value = modus === 'A' ? '0,05' : '0,08';
}));
async function aktion(text, cmd, ...args) {
  if (!doc) return;
  try {
    const vorher = doc.konturen.reduce((a, k) => a + aktuell(k).length, 0);
    setzeDoc(await arbeite(text, () => rufe(cmd, ...args)));
    return vorher;
  } catch { return null; }
}
$('#b-glaetten').addEventListener('click', async () => {
  const nur = $('#p-nursel').checked ? selK : -1;
  if (nur < 0 && !doc.konturen.some(k => k.aktiv)) { meldung('Keine Kontur aktiv – im Tab „Konturen“ Haken setzen'); return; }
  if (await aktion('Glätte …', 'glaetten', param(), nur) == null) return;
  const v = doc.konturen.reduce((a, k) => a + k.vor, 0), n = doc.konturen.reduce((a, k) => a + aktuell(k).length, 0);
  meldung(`Geglättet (Variante ${modus}): ${v} → ${n} Segmente`);
});
$('#b-holz').addEventListener('click', async () => {
  modus = 'A'; $$('#modus button').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.v === 'A')));
  $('#p-sig').value = '0,08'; $('#p-tol').value = '0,10'; $('#p-eck').value = '40'; $('#p-lang').value = '15'; $('#p-nursel').checked = false;
  if (await aktion('Für Holz optimieren …', 'fuer_holz') == null) return;
  const v = doc.konturen.reduce((a, k) => a + k.vor, 0), n = doc.konturen.reduce((a, k) => a + aktuell(k).length, 0);
  meldung(`Für Holz optimiert: ${v} → ${n} Segmente (−${v ? Math.round(100 * (v - n) / v) : 0} %). „Rückgängig“ möglich`, 4500);
});
$('#b-undo').addEventListener('click', async () => { if (await aktion('Rückgängig …', 'rueckgaengig') != null) meldung('Rückgängig gemacht'); });
$('#b-reset').addEventListener('click', async () => {
  if (await aktion('Zurücksetzen …', 'zuruecksetzen', $('#p-nursel').checked ? selK : -1) != null) meldung('Original wiederhergestellt');
});
$('#b-alle-an').addEventListener('click', () => aktion('…', 'alle_aktiv', true));
$('#b-alle-aus').addEventListener('click', () => aktion('…', 'alle_aktiv', false));

// ------------------------------------------------------------------ Ansicht
$$('#ansicht button').forEach(b => b.addEventListener('click', () => {
  ansicht = b.dataset.v; $$('#ansicht button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
  const k = doc?.konturen[selK]; if (k && selS >= segsAnzeige(k).length) selS = -1;
  segTabelle(); segInfo(); zeichne();
}));
$('#c-pkt').addEventListener('click', e => { zeigPkt = !zeigPkt; e.currentTarget.setAttribute('aria-pressed', String(zeigPkt)); zeichne(); });
$('#c-kn').addEventListener('click', e => { zeigKn = !zeigKn; e.currentTarget.setAttribute('aria-pressed', String(zeigKn)); zeichne(); });
$('#b-einpassen').addEventListener('click', einpassen);
$('#p-kurz').addEventListener('change', () => { konturListe(); segTabelle(); segInfo(); zeichne(); });
function setzeHg(m) {
  hgModus = m; lsSet('gg-hg', m);
  $$('#hintergrund button').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.v === m))); zeichne();
}
$$('#hintergrund button').forEach(b => b.addEventListener('click', () => setzeHg(b.dataset.v)));
setzeHg(hgModus);

// ------------------------------------------------------------------ Speichern
let fertigeDatei = null;
function blatt(id, an) { $(id).classList.toggle('an', an); }
$$('.blatt-hg').forEach(hg => {
  hg.addEventListener('click', e => { if (e.target === hg || e.target.closest('[data-zu]')) hg.classList.remove('an'); });
});
$('#b-hilfe').addEventListener('click', () => blatt('#hilfe-hg', true));
$('#b-speichern').addEventListener('click', () => {
  if (!doc) return;
  $('#speichern-wahl').hidden = false; $('#speichern-fertig').hidden = true;
  $('#sv-pgmx').disabled = doc.typ !== 'pgmx';
  $('#sv-hinweis').textContent = doc.typ !== 'pgmx' ? 'PGMX nur, wenn eine .pgmx geöffnet wurde – sonst XCS speichern und mit PGMX to XCS / XConverter umwandeln.' : '';
  blatt('#speichern-hg', true);
});
$$('#speichern-wahl [data-art]').forEach(b => b.addEventListener('click', async () => {
  const art = b.dataset.art;
  let r; try { r = await arbeite('Erzeuge ' + art.toUpperCase() + ' …', () => rufe('speichern', art, modus)); } catch { return; }
  const typ = { pgmx: 'application/zip', xcs: 'text/plain', dxf: 'application/dxf' }[art];
  fertigeDatei = new File([r.bytes], r.name, { type: typ });
  $('#sv-name').textContent = r.name; $('#sv-groesse').textContent = fz(r.bytes.length / 1024, 1) + ' KB';
  const a = $('#sv-laden'); if (a.href) URL.revokeObjectURL(a.href);
  a.href = URL.createObjectURL(fertigeDatei); a.download = r.name;
  $('#sv-pgmx-hinweis').hidden = art !== 'pgmx';
  $('#sv-teilen').hidden = !(navigator.canShare && navigator.canShare({ files: [fertigeDatei] }));
  $('#speichern-wahl').hidden = true; $('#speichern-fertig').hidden = false;
}));
$('#sv-teilen').addEventListener('click', async () => {
  // direkt im Tipp aufrufen – iOS verlangt eine frische Nutzer-Geste für navigator.share
  try { await navigator.share({ files: [fertigeDatei], title: fertigeDatei.name }); blatt('#speichern-hg', false); meldung('Gespeichert: ' + fertigeDatei.name); }
  catch (e) { if (e.name !== 'AbortError') meldung('Teilen nicht möglich – „Herunterladen“ verwenden'); }
});

// ------------------------------------------------------------------ Tastatur (iPad mit Tastatur / Desktop)
document.addEventListener('keydown', (e) => {
  if (e.target.matches('input')) return;
  const strg = e.ctrlKey || e.metaKey;
  if (strg && e.key.toLowerCase() === 'o') { e.preventDefault(); oeffnen(); }
  else if (strg && e.key.toLowerCase() === 'z') { e.preventDefault(); if (!$('#b-undo').disabled) $('#b-undo').click(); }
  else if (strg && e.key.toLowerCase() === 'g') { e.preventDefault(); if (!$('#b-glaetten').disabled) $('#b-glaetten').click(); }
  else if (e.key === 'f') einpassen();
  else if (e.key === 'F1') { e.preventDefault(); blatt('#hilfe-hg', true); }
  else if (e.key === 'ArrowDown') schritt(1);
  else if (e.key === 'ArrowUp') schritt(-1);
  else if (e.key === 'Escape') $$('.blatt-hg').forEach(h => h.classList.remove('an'));
});

// ------------------------------------------------------------------ Offline (Service Worker)
$('#v-info').textContent = 'Version ' + VERSION + ' · Rechenkern wie Desktop-Version 1.7';
if ('serviceWorker' in navigator && location.protocol === 'https:') {
  navigator.serviceWorker.register('sw.js').catch(() => {});
}
knoepfe(); zeichne();
