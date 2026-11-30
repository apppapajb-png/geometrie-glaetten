"""Schnelltest der Web-Brücke mit CPython (ohne tkinter, wie im Browser)."""
import os, sys, json, builtins
HIER = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HIER, '..', 'web'), os.path.join(HIER, '..', 'desktop')]

_imp = builtins.__import__
def _ohne_tk(name, *a, **k):
    if name == 'tkinter' and 'tkinter' not in sys.modules:
        raise ImportError('kein tkinter (wie im Browser)')
    return _imp(name, *a, **k)
builtins.__import__ = _ohne_tk
import bruecke as B
builtins.__import__ = _imp

daten = open(os.path.join(HIER, '..', 'web', 'beispiel.dxf'), 'rb').read()
z = json.loads(B.laden('beispiel.dxf', daten))
assert z['name'] == 'beispiel.dxf' and len(z['konturen']) == 4, z['name']
vor = sum(k['vor'] for k in z['konturen'])
z = json.loads(B.fuer_holz())
nach = sum(k['nach'] for k in z['konturen'])
assert nach < vor / 3, (vor, nach)
assert all(k['abw'] < 0.5 for k in z['konturen'])
z = json.loads(B.rueckgaengig()); assert all(k['neu'] is None for k in z['konturen'])
z = json.loads(B.glaetten({'mode': 'B', 'tol': '0,08'}))
for art in ('xcs', 'dxf'):
    name, b = B.speichern(art, 'B'); assert name.endswith('.' + art) and len(b) > 1000
name, b = B.speichern('dxf')
z = json.loads(B.laden(name, b)); assert sum(k['vor'] for k in z['konturen']) < vor
try:
    B.speichern('pgmx'); raise AssertionError('pgmx aus dxf darf nicht gehen')
except ValueError:
    pass
print(f'OK – {vor} → {nach} Segmente (Für Holz)')
