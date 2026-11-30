/* Web Worker: lädt Pyodide (Python im Browser) + numpy/scipy und führt den Glätt-Kern aus.
   So bleibt die Oberfläche auf dem iPhone flüssig, auch wenn das Glätten ein paar Sekunden dauert. */
const PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/';

let py = null;
let B = null; // Python-Modul "bruecke"

function melde(text) { self.postMessage({ typ: 'status', text }); }
self.melde = melde;

async function start() {
  melde('Lade Python-Laufzeit …');
  importScripts(PYODIDE_URL + 'pyodide.js');
  py = await loadPyodide({ indexURL: PYODIDE_URL });
  melde('Lade numpy + scipy (nur beim ersten Start langsam) …');
  await py.loadPackage(['numpy', 'scipy'], { messageCallback: () => {} });
  melde('Lade Glätt-Kern …');
  const v = self.location.search; // Cache-Buster aus app.js weiterreichen
  // Geometrie_Glaetten.py liegt je nach Veröffentlichung neben der App oder in ../desktop/
  const quellen = { 'Geometrie_Glaetten.py': ['Geometrie_Glaetten.py', '../desktop/Geometrie_Glaetten.py'], 'bruecke.py': ['bruecke.py'] };
  for (const [datei, wege] of Object.entries(quellen)) {
    let text = null, status = 0;
    for (const weg of wege) {
      const r = await fetch(weg + v).catch(() => null);
      if (r && r.ok) { text = await r.text(); break; }
      status = r ? r.status : 0;
    }
    if (text === null) throw new Error(datei + ' konnte nicht geladen werden (' + status + ')');
    py.FS.writeFile('/home/pyodide/' + datei, text);
  }
  await py.runPythonAsync('import sys; sys.path.insert(0, "/home/pyodide")');
  B = py.pyimport('bruecke');
  B.setze_melder(melde);
  self.postMessage({ typ: 'bereit' });
}

const bereit = start().catch(e => {
  self.postMessage({ typ: 'fehler', id: 0, text: 'Start fehlgeschlagen: ' + (e && e.message || e) });
  throw e;
});

function pyFehler(e) {
  const s = String(e && e.message || e);
  // Python-Traceback: letzte Zeile ist die eigentliche Meldung
  const zeilen = s.trim().split('\n');
  return zeilen[zeilen.length - 1].replace(/^\w+Error: /, '');
}

self.onmessage = async (ev) => {
  const { id, cmd, args = [] } = ev.data;
  try {
    await bereit;
    let res;
    switch (cmd) {
      case 'laden': res = B.laden(args[0], args[1]); break;
      case 'glaetten': res = B.glaetten(JSON.stringify(args[0]), args[1] ?? -1); break;
      case 'fuer_holz': res = B.fuer_holz(); break;
      case 'zuruecksetzen': res = B.zuruecksetzen(args[0] ?? -1); break;
      case 'rueckgaengig': res = B.rueckgaengig(); break;
      case 'umschalten': res = B.umschalten(args[0]); break;
      case 'alle_aktiv': res = B.alle_aktiv(args[0]); break;
      case 'speichern': {
        const t = B.speichern(args[0], args[1] || 'A');
        const name = t.get(0); const bytes = t.get(1).toJs(); t.destroy();
        self.postMessage({ id, ok: true, res: { name, bytes } }, [bytes.buffer]);
        return;
      }
      default: throw new Error('Unbekannter Befehl ' + cmd);
    }
    self.postMessage({ id, ok: true, res: JSON.parse(res) });
  } catch (e) {
    self.postMessage({ id, ok: false, text: pyFehler(e) });
  }
};
