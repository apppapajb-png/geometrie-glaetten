# -*- coding: utf-8 -*-
"""
Brücke zwischen der iPhone-Web-App und dem Glätt-Kern aus Geometrie_Glaetten.py.

Läuft in Pyodide (Python im Browser, Web Worker). Der Kern wird unverändert aus
Geometrie_Glaetten.py importiert; tkinter gibt es im Browser nicht und wird deshalb
durch ein leeres Ersatzmodul ersetzt (die Desktop-Oberfläche wird hier nie benutzt).
"""
import sys, os, json, types

if 'tkinter' not in sys.modules:
    try:
        import tkinter  # noqa: F401  (Desktop/CPython: echtes tkinter)
    except Exception:
        _tk = types.ModuleType('tkinter')
        for _n in ('ttk', 'filedialog', 'messagebox'):
            _m = types.ModuleType('tkinter.' + _n); setattr(_tk, _n, _m); sys.modules['tkinter.' + _n] = _m
        sys.modules['tkinter'] = _tk

import Geometrie_Glaetten as GG

ARBEIT = '/tmp/gg'
os.makedirs(ARBEIT, exist_ok=True)

_doc = None
_undo = []
_melde = None          # optionaler Fortschritts-Callback (wird vom Worker gesetzt)


def setze_melder(fn):
    global _melde
    _melde = fn


def _m(text):
    if _melde is not None:
        try: _melde(text)
        except Exception: pass


# ---------------------------------------------------------------- Serialisierung
def _r(v): return round(float(v), 5)

def _seg(s):
    if s[0] == 'L':
        return ['L', _r(s[1][0]), _r(s[1][1]), _r(s[2][0]), _r(s[2][1])]
    return ['A', _r(s[1][0]), _r(s[1][1]), _r(s[2][0]), _r(s[2][1]), _r(s[3][0]), _r(s[3][1]), _r(s[4]), bool(s[5])]

def zustand():
    if _doc is None:
        return json.dumps(None)
    ks = []
    for i, k in enumerate(_doc.konturen):
        a = k.aktuell
        ks.append(dict(
            i=i, name=k.name, info=k.info, aktiv=bool(k.aktiv),
            vor=len(k.orig), nach=(len(k.neu) if k.neu is not None else None),
            boegen=sum(s[0] == 'A' for s in a),
            abw=(round(getattr(k, 'abw', 0.0), 3) if k.neu is not None else None),
            zacken=GG.zacken_finden(a), zacken_orig=GG.zacken_finden(k.orig),
            orig=[_seg(s) for s in k.orig],
            neu=([_seg(s) for s in k.neu] if k.neu is not None else None),
            werkstueck=bool(GG._ist_werkstueck(k, _doc)),
        ))
    return json.dumps(dict(
        name=os.path.basename(_doc.pfad)[len('eingabe_'):], typ=_doc.typ, wp=_doc.wp,
        bearbeitungen=len(_doc.steps), konturen=ks, undo=len(_undo), version=GG.VERSION,
    ))


# ---------------------------------------------------------------- Aktionen
def laden(name, daten):
    """daten: bytes (oder Pyodide-Buffer) der Datei"""
    global _doc, _undo
    name = os.path.basename(name) or 'datei'
    pfad = os.path.join(ARBEIT, 'eingabe_' + name)
    if hasattr(daten, 'to_py'):
        daten = daten.to_py()
    with open(pfad, 'wb') as f:
        f.write(bytes(daten))
    doc = GG.lese(pfad)
    for k in doc.konturen:
        k.aktiv = not k.hat_boegen and len(k.orig) > 4 and not GG._ist_werkstueck(k, doc)
    _doc = doc; _undo = []
    return zustand()


def _merke():
    _undo.append([(None if k.neu is None else list(k.neu)) for k in _doc.konturen])
    del _undo[:-30]


def _param(p):
    p = json.loads(p) if isinstance(p, str) else dict(p)
    def num(key, d):
        try: return float(str(p.get(key, d)).replace(',', '.'))
        except ValueError: return d
    return (p.get('mode', 'A') if p.get('mode') in ('A', 'B') else 'A',
            num('sigma', 0.08), max(0.005, num('tol', 0.05)), num('eck', 40), num('lang', 15))


def glaetten(param, nur=None):
    """nur: Index einer einzelnen Kontur oder None = alle aktiven"""
    if _doc is None: return zustand()
    mode, sig, tol, eck, lang = _param(param)
    if nur is not None and nur >= 0:
        ziel = [_doc.konturen[int(nur)]]
    else:
        ziel = [k for k in _doc.konturen if k.aktiv]
    _merke()
    for n, k in enumerate(ziel, 1):
        _m(f'Glätte {n}/{len(ziel)}: {k.name}')
        k.neu = GG.glaetten(k.orig, mode, sig, tol, eck, lang)
        k.abw = GG.abweichung(k.orig, k.neu)
    return zustand()


def fuer_holz():
    """Wie der Knopf „Für Holz“: alle Konturen, Linien+Bögen, Toleranz 0,10 mm"""
    if _doc is None: return zustand()
    for k in _doc.konturen:
        k.aktiv = True
    return glaetten(dict(mode='A', sigma=0.08, tol=0.10, eck=40, lang=15))


def zuruecksetzen(nur=None):
    if _doc is None: return zustand()
    _merke()
    for k in ([_doc.konturen[int(nur)]] if nur is not None and nur >= 0 else _doc.konturen):
        k.neu = None
    return zustand()


def rueckgaengig():
    if _doc is None or not _undo: return zustand()
    st = _undo.pop()
    for k, n in zip(_doc.konturen, st):
        k.neu = n
        if n is not None: k.abw = GG.abweichung(k.orig, n)
    return zustand()


def umschalten(i):
    if _doc is None: return zustand()
    k = _doc.konturen[int(i)]; k.aktiv = not k.aktiv
    return zustand()


def alle_aktiv(wert):
    if _doc is None: return zustand()
    for k in _doc.konturen: k.aktiv = bool(wert)
    return zustand()


def speichern(art, mode='A'):
    """Gibt (Dateiname, bytes) zurück"""
    if _doc is None: raise ValueError('Keine Datei geöffnet')
    art = art.lower()
    if art == 'pgmx' and _doc.typ != 'pgmx':
        raise ValueError('PGMX kann nur gespeichert werden, wenn eine .pgmx geöffnet wurde. '
                         'Tipp: als XCS speichern und mit PGMX to XCS / XConverter umwandeln.')
    basis = os.path.splitext(os.path.basename(_doc.pfad))[0]
    if basis.startswith('eingabe_'): basis = basis[len('eingabe_'):]
    zus = '_Linien_Boegen' if mode == 'A' else '_Polylinie'
    if not any(k.neu is not None for k in _doc.konturen): zus = '_Kopie'
    name = basis + zus + '.' + art
    ziel = os.path.join(ARBEIT, 'ausgabe.' + art)
    if art == 'pgmx': GG.schreibe_pgmx(_doc, ziel)
    elif art == 'xcs': GG.schreibe_xcs(_doc, ziel, basis)
    elif art == 'dxf': GG.schreibe_dxf(_doc, ziel)
    else: raise ValueError('Unbekanntes Format: ' + art)
    with open(ziel, 'rb') as f:
        return name, f.read()
