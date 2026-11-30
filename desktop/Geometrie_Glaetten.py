# -*- coding: utf-8 -*-
"""
Geometrie Glätten  –  JB Tools für Xilog Maestro
=================================================
Konturen aus vielen kleinen Linien (z. B. nachgezeichnete Schriftzüge)
glätten und als PGMX / XCS / DXF speichern.

  Variante A: Linien + tangentiale Bögen (Biarc)  -> wenig Elemente, ruhiges Fräsen
  Variante B: Polylinie nur aus Linien, geglättet und ausgedünnt

Öffnen: .pgmx, .xcs, .dxf
Grafik: Mausrad = Zoom, rechte/mittlere Maustaste ziehen = verschieben,
        Klick = Segment wählen -> Eigenschaften, F = Einpassen, F1 = Anleitung

Einbau in andere Tools (z. B. PGMX to XCS):
    import Geometrie_Glaetten as GG
    GG.oeffne_fenster(parent_tk, pfad)          # öffnet Fenster als Toplevel

Benötigt: Python 3.10+, numpy, scipy  (pip install numpy scipy)
"""
VERSION = "1.7"
import math, os, re, sys, zipfile, copy, json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import xml.etree.ElementTree as ET
import numpy as np
from scipy.interpolate import splprep, splev

# =====================================================================
#   Geometrie-Grundlagen
#   Segment: ('L', p0, p1)  oder  ('A', p0, p1, mitte, radius, cw)
# =====================================================================
TWO_PI = 2 * math.pi

def fl(p):
    return (float(p[0]), float(p[1]))

def seg_sweep(s):
    _, p0, p1, c, r, cw = s
    a0 = math.atan2(p0[1]-c[1], p0[0]-c[0]); a1 = math.atan2(p1[1]-c[1], p1[0]-c[0])
    sw = ((a0 - a1) if cw else (a1 - a0)) % TWO_PI
    if sw < 1e-9 and math.dist(p0, p1) < 1e-6:
        sw = TWO_PI
    return sw

def seg_len(s):
    return math.dist(s[1], s[2]) if s[0] == 'L' else s[4] * seg_sweep(s)

def tan_start(s):
    if s[0] == 'L':
        d = (s[2][0]-s[1][0], s[2][1]-s[1][1])
    else:
        _, p0, p1, c, r, cw = s
        rx, ry = p0[0]-c[0], p0[1]-c[1]
        d = (ry, -rx) if cw else (-ry, rx)
    n = math.hypot(*d) or 1
    return (d[0]/n, d[1]/n)

def tan_end(s):
    if s[0] == 'L':
        d = (s[2][0]-s[1][0], s[2][1]-s[1][1])
    else:
        _, p0, p1, c, r, cw = s
        rx, ry = p1[0]-c[0], p1[1]-c[1]
        d = (ry, -rx) if cw else (-ry, rx)
    n = math.hypot(*d) or 1
    return (d[0]/n, d[1]/n)

def knick_grad(a, b):
    """Richtungsänderung am Übergang Segment a -> b in Grad"""
    t1 = tan_end(a); t2 = tan_start(b)
    return math.degrees(abs(math.atan2(t1[0]*t2[1]-t1[1]*t2[0], t1[0]*t2[0]+t1[1]*t2[1])))

def flatten(segs, step=0.4):
    pts = []
    for s in segs:
        if s[0] == 'L':
            pts.append(s[1])
        else:
            pts += arc_pts(s, step)[:-1]
    if segs:
        pts.append(segs[-1][2])
    return pts

def arc_pts(s, step=0.4):
    _, p0, p1, c, r, cw = s
    sw = seg_sweep(s); n = max(2, min(400, int(sw * r / step) + 1))
    a0 = math.atan2(p0[1]-c[1], p0[0]-c[0]); sg = -1 if cw else 1
    return [(c[0] + r*math.cos(a0 + sg*sw*k/n), c[1] + r*math.sin(a0 + sg*sw*k/n)) for k in range(n+1)]

def dist_seg(p, s):
    if s[0] == 'L':
        ax, ay = s[1]; bx, by = s[2]; dx, dy = bx-ax, by-ay; L = dx*dx + dy*dy
        t = 0 if L == 0 else max(0.0, min(1.0, ((p[0]-ax)*dx + (p[1]-ay)*dy) / L))
        return math.hypot(p[0]-ax-t*dx, p[1]-ay-t*dy)
    _, p0, p1, c, r, cw = s
    ang = math.atan2(p[1]-c[1], p[0]-c[0]); a0 = math.atan2(p0[1]-c[1], p0[0]-c[0])
    rel = ((a0 - ang) if cw else (ang - a0)) % TWO_PI
    if rel <= seg_sweep(s) + 1e-9:
        return abs(math.dist(p, c) - r)
    return min(math.dist(p, p0), math.dist(p, p1))

def dist_path(p, segs):
    return min(dist_seg(p, s) for s in segs)

def reverse(segs):
    out = []
    for s in reversed(segs):
        out.append(('L', s[2], s[1]) if s[0] == 'L' else ('A', s[2], s[1], s[3], s[4], not s[5]))
    return out

def is_closed(segs):
    return bool(segs) and math.dist(segs[0][1], segs[-1][2]) < 1e-3

def arc_from_bulge(p0, p1, b):
    th = 4 * math.atan(b); ch = math.dist(p0, p1)
    if ch < 1e-9: return None
    r = ch / (2 * math.sin(abs(th) / 2))
    mx, my = (p0[0]+p1[0])/2, (p0[1]+p1[1])/2
    dx, dy = (p1[0]-p0[0])/ch, (p1[1]-p0[1])/ch
    h = math.sqrt(max(r*r - ch*ch/4, 0))
    # Mittelpunkt links der Sehne bei ccw (b>0) und Winkel < 180
    sgn = 1 if b > 0 else -1
    if abs(th) > math.pi: h = -h
    c = (mx - dy*h*sgn, my + dx*h*sgn)
    return ('A', p0, p1, c, r, b < 0)

def bulge(s):
    return 0.0 if s[0] == 'L' else math.tan(seg_sweep(s) / 4) * (-1 if s[5] else 1)

# =====================================================================
#   Glätten
# =====================================================================
def _turn(a, b, c):
    v1 = (b[0]-a[0], b[1]-a[1]); v2 = (c[0]-b[0], c[1]-b[1])
    return abs(math.atan2(v1[0]*v2[1]-v1[1]*v2[0], v1[0]*v2[0]+v1[1]*v2[1]))

def sample_points(segs, step=0.5):
    pts = []
    for s in segs:
        if s[0] == 'L': pts.append(s[1])
        else: pts += arc_pts(s, step)[:-1]
    return pts

def breakpoints(P, closed, corner_deg, long_line, win=1.5):
    n = len(P); bp = set()
    L = [math.dist(P[i], P[(i+1) % n]) for i in range(n)]
    for i in range(n if closed else n-1):
        if L[i] >= long_line:
            bp.add(i); bp.add((i+1) % n)
    def walk(i, d, dirn):
        s = 0; j = i
        while s < d:
            k = j + dirn
            if not closed and (k < 0 or k >= n): break
            k %= n; s += math.dist(P[j], P[k]); j = k
            if j == i: break
        return P[j]
    lim = math.radians(corner_deg)
    for i in range(n):
        if not closed and (i == 0 or i == n-1):
            bp.add(i); continue
        if _turn(walk(i, win, -1), P[i], walk(i, win, 1)) > lim and _turn(P[i-1], P[i], P[(i+1) % n]) > lim*0.6:
            bp.add(i)
    return sorted(bp)

def _arc_from(p, t, q):
    v = (q[0]-p[0], q[1]-p[1]); nrm = (-t[1], t[0])
    vn = v[0]*nrm[0] + v[1]*nrm[1]; vv = v[0]**2 + v[1]**2
    if vv < 1e-12: return None
    if abs(vn) < 1e-9 or vv / (2*abs(vn)) > 20000: return ('L', p, q)
    r = vv / (2*vn)
    return ('A', p, q, (p[0]+nrm[0]*r, p[1]+nrm[1]*r), abs(r), r < 0)

def _biarc(p0, t0, p1, t1):
    v = np.subtract(p1, p0); t0a = np.array(t0); t1a = np.array(t1)
    vt = v @ (t0a + t1a); vv = v @ v; den = 2*(1 - t0a @ t1a)
    if den < 1e-9:
        vt1 = v @ t1a
        if abs(vt1) < 1e-9: return None
        d = vv / (4*vt1)
    else:
        d = (-vt + math.sqrt(vt*vt + den*vv)) / den
    if d <= 0: return None
    pm = fl((p0 + d*t0a + np.array(p1) - d*t1a) / 2)
    a1 = _arc_from(fl(p0), fl(t0), pm)
    if a1 is None: return None
    a2 = _arc_from(pm, tan_end(a1), fl(p1))
    if a2 is None: return None
    return [a1, a2]

def _spline(P, closed, sigma):
    P = np.array(P, float)
    if closed: P = np.vstack([P, P[:1]])
    keep = [0] + [i for i in range(1, len(P)) if np.linalg.norm(P[i]-P[i-1]) > 1e-6]
    P = P[keep]; m = len(P)
    if m < 4: return None
    w = np.ones(m)
    if not closed: w[0] = w[-1] = 1000.0
    tck, _ = splprep([P[:, 0], P[:, 1]], w=w, s=m*sigma**2, per=1 if closed else 0, k=3 if m > 4 else 2)
    return tck

def _sp(tck, u): x, y = splev(u, tck); return (float(x), float(y))
def _st(tck, u):
    dx, dy = splev(u, tck, der=1); n = math.hypot(dx, dy) or 1; return (float(dx/n), float(dy/n))

def _biarc_fit(tck, u0, u1, p0, p1, tol, depth=0):
    ba = _biarc(p0, _st(tck, u0), p1, _st(tck, u1))
    ok = ba is not None
    if ok:
        ok = max(dist_path(_sp(tck, u), ba) for u in np.linspace(u0, u1, 24)[1:-1]) <= tol
        ok = ok and all(s[0] == 'L' or seg_sweep(s) < math.pi*1.2 for s in ba)
    if ok or depth > 14:
        return ba if ba else [('L', fl(p0), fl(p1))]
    um = (u0+u1)/2; pm = _sp(tck, um)
    return _biarc_fit(tck, u0, um, p0, pm, tol, depth+1) + _biarc_fit(tck, um, u1, pm, p1, tol, depth+1)

def _dp(pts, tol):
    if len(pts) < 3: return pts
    a = np.array(pts[0]); b = np.array(pts[-1]); d = b - a; L = np.linalg.norm(d)
    P = np.array(pts[1:-1])
    dist = np.linalg.norm(P-a, axis=1) if L < 1e-12 else np.abs(d[0]*(P[:, 1]-a[1]) - d[1]*(P[:, 0]-a[0])) / L
    i = int(np.argmax(dist))
    if dist[i] > tol: return _dp(pts[:i+2], tol)[:-1] + _dp(pts[i+1:], tol)
    return [pts[0], pts[-1]]

def _poly_fit(tck, u0, u1, p0, p1, tol):
    us = np.linspace(u0, u1, max(20, int((u1-u0)*4000)))
    pts = _dp([fl(p0)] + [_sp(tck, u) for u in us[1:-1]] + [fl(p1)], tol)
    return [('L', a, b) for a, b in zip(pts[:-1], pts[1:])]

def _merge(segs, tol=0.01):
    out = []
    for s in segs:
        if out:
            p = out[-1]
            if p[0] == 'L' and s[0] == 'L':
                a, b, c = p[1], p[2], s[2]; dx, dy = c[0]-a[0], c[1]-a[1]; L = math.hypot(dx, dy)
                if L > 0 and abs(dx*(b[1]-a[1]) - dy*(b[0]-a[0]))/L < tol and \
                   (b[0]-a[0])*(c[0]-b[0]) + (b[1]-a[1])*(c[1]-b[1]) > 0:
                    out[-1] = ('L', a, c); continue
            if p[0] == 'A' and s[0] == 'A' and p[5] == s[5] and math.dist(p[3], s[3]) < tol*5 \
               and abs(p[4]-s[4]) < tol*5 and seg_sweep(p) + seg_sweep(s) < math.pi*1.5:
                out[-1] = ('A', p[1], s[2], p[3], p[4], p[5]); continue
        out.append(s)
    return out

def _fit_chunk(chunk, mode, sigma, tol):
    limit = 3*sigma + 2*tol + 0.05
    orig = [('L', p, q) for p, q in zip(chunk[:-1], chunk[1:])]
    for sg in (sigma, sigma/3, 0.0):
        try: tck = _spline(chunk, False, sg)
        except Exception: tck = None
        if tck is None: continue
        segs = (_biarc_fit(tck, 0.0, 1.0, chunk[0], chunk[-1], tol) if mode == 'A'
                else _poly_fit(tck, 0.0, 1.0, chunk[0], chunk[-1], tol))
        if max(dist_path(p, orig) for p in flatten(segs, 0.5)) <= limit and \
           max(dist_path(p, segs) for p in chunk) <= limit:
            return segs
    return orig

def zacken_finden(segs, winkel=120, max_len=1.5):
    """Rückläufer: Richtung kehrt fast um (Knick > winkel) und ein Nachbarsegment ist kurz"""
    out = []; n = len(segs); cl = is_closed(segs)
    for i in range(0 if cl else 1, n):
        a, b = segs[i-1], segs[i]
        if knick_grad(a, b) > winkel and min(seg_len(a), seg_len(b)) <= max_len:
            out.append(i)
    return out

def zacken_entfernen_pts(P, closed, winkel=120, max_len=1.5):
    """Punkte entfernen, an denen die Kontur kurz umkehrt (Spitzen/Schlaufen vom Nachzeichnen)"""
    P = [fl(p) for p in P]
    lim = math.radians(winkel)
    for _ in range(50):
        n = len(P); weg = None
        if n < 4: break
        for i in range(n if closed else n-1):
            if not closed and i == 0: continue
            a, b, c = P[i-1], P[i], P[(i+1) % n]
            if _turn(a, b, c) > lim and min(math.dist(a, b), math.dist(b, c)) <= max_len:
                weg = i; break
        if weg is None: break
        P.pop(weg)
        # doppelte Punkte aufräumen
        P = [p for j, p in enumerate(P) if j == 0 or math.dist(p, P[j-1]) > 1e-6]
    return P

def glaetten(segs_in, mode='A', sigma=0.08, tol=0.05, corner_deg=40, long_line=15.0):
    """Hauptfunktion: Kontur glätten. mode 'A' = Linien+Bögen, 'B' = nur Linien"""
    if not segs_in: return []
    closed = is_closed(segs_in)
    P = sample_points(segs_in)
    if not closed: P.append(segs_in[-1][2])
    P = zacken_entfernen_pts(P, closed)
    n = len(P)
    if n < 3: return list(segs_in)
    bps = breakpoints(P, closed, corner_deg, long_line)
    out = []
    if closed and not bps:
        try:
            tck = _spline(P, True, sigma)
        except Exception:
            tck = None
        if tck is not None:
            u = np.linspace(0, 1, 9); pts = [_sp(tck, x) for x in u]; pts[0] = pts[-1] = fl(P[0])
            for i in range(8):
                out += (_biarc_fit(tck, u[i], u[i+1], pts[i], pts[i+1], tol) if mode == 'A'
                        else _poly_fit(tck, u[i], u[i+1], pts[i], pts[i+1], tol))
            return _merge(out)
        bps = [0]
    if closed:
        bps = sorted(set(bps) | {0}) + [n]; P = P + [P[0]]
    for a, b in zip(bps[:-1], bps[1:]):
        chunk = [fl(p) for p in P[a:b+1]]
        if len(chunk) < 5:
            out += [('L', p, q) for p, q in zip(chunk[:-1], chunk[1:])]
        else:
            out += _fit_chunk(chunk, mode, sigma, tol)
    return _merge(out)

def abweichung(orig, neu):
    """max. Abstand in beide Richtungen"""
    if not orig or not neu: return 0.0
    a = max(dist_path(p, neu) for p in sample_points(orig, 1.0))
    b = max(dist_path(p, orig) for p in flatten(neu, 1.0))
    return max(a, b)

# =====================================================================
#   Lesen
# =====================================================================
XSI = '{http://www.w3.org/2001/XMLSchema-instance}type'
def _ln(t): return t.split('}')[-1]
def _ch(e, n):
    for k in e:
        if _ln(k.tag) == n: return k
def _fd(e, n):
    for k in e.iter():
        if _ln(k.tag) == n: return k
def _tx(e, n, d=None):
    k = _fd(e, n); return k.text if k is not None and k.text is not None else d

def parse_pgmx_seg(s):
    l = s.strip().split('\n'); t0, t1 = map(float, l[0].split()[1:3]); v = list(map(float, l[1].split()))
    if v[0] == 1:
        P = v[1:4]; D = v[4:7]
        return ('L', (P[0]+t0*D[0], P[1]+t0*D[1]), (P[0]+t1*D[0], P[1]+t1*D[1]))
    C = v[1:4]; N = v[4:7]; X = v[7:10]; Y = v[10:13]; r = v[13]
    pt = lambda t: (C[0] + r*(math.cos(t)*X[0] + math.sin(t)*Y[0]), C[1] + r*(math.cos(t)*X[1] + math.sin(t)*Y[1]))
    # Drehsinn aus X x Y (z-Komponente) * Parameterrichtung
    cz = X[0]*Y[1] - X[1]*Y[0]
    return ('A', pt(t0), pt(t1), (C[0], C[1]), r, cz < 0)

class Kontur:
    def __init__(self, name, segs, key=None, info=''):
        self.name = name; self.orig = list(segs); self.neu = None
        self.key = key; self.info = info; self.aktiv = True
        self.hat_boegen = any(s[0] == 'A' for s in segs)
    @property
    def aktuell(self): return self.neu if self.neu is not None else self.orig

class Dokument:
    def __init__(self):
        self.pfad = None; self.typ = None; self.konturen = []
        self.wp = None            # (dx, dy, dz)
        self.steps = []           # Bearbeitungen (PGMX)
        self.xcs_text = None; self.xcs_blocks = []

def lese_pgmx(pfad):
    d = Dokument(); d.pfad = pfad; d.typ = 'pgmx'
    z = zipfile.ZipFile(pfad)
    xn = [n for n in z.namelist() if n.lower().endswith('.xml')][0]
    r = ET.fromstring(z.read(xn))
    wp = _ch(r, 'Workpieces')
    if wp is not None and len(wp):
        w = wp[0]
        try: d.wp = (float(_tx(w, 'Length')), float(_tx(w, 'Width')), float(_tx(w, 'Depth')))
        except Exception: pass
    geo = {}
    for g in _ch(r, 'Geometries'):
        gid = _fd(g, 'ID').text; mem = _ch(g, '_serializingMembers')
        if mem is None: continue
        try: geo[gid] = [parse_pgmx_seg(x.text) for x in mem]
        except Exception: continue
    feats = {_fd(x, 'ID').text: x for x in _ch(r, 'Features')} if _ch(r, 'Features') is not None else {}
    ops = {_fd(x, 'ID').text: x for x in _ch(r, 'Operations')} if _ch(r, 'Operations') is not None else {}
    namen = {}
    wpl = _ch(r, 'Workplans')
    if wpl is not None:
        for ex in wpl.iter():
            if ex.get(XSI, '').endswith('MachiningWorkingStep'):
                try:
                    fid = [_fd(k, 'ID').text for k in ex if _ln(k.tag) == 'ManufacturingFeatureID'][0]
                    oid = [_fd(k, 'ID').text for k in ex if _ln(k.tag) == 'OperationID'][0]
                except IndexError:
                    continue
                ft = feats.get(fid); o = ops.get(oid)
                if ft is None or o is None or _ch(ft, 'GeometryID') is None: continue
                gid = _fd(_ch(ft, 'GeometryID'), 'ID').text
                st = dict(name=_tx(ex, 'Name') or 'Fräsen', gid=gid, enabled=_tx(ex, 'IsEnabled') != 'false')
                st['tool'] = _tx(_ch(o, 'ToolKey'), 'Name') if _ch(o, 'ToolKey') is not None else '-1'
                try: st['depth'] = float(_tx(ft, 'EndDepth', '0'))
                except ValueError: st['depth'] = 0
                bc = _ch(ft, 'BottomCondition')
                st['through'] = bc is not None and 'Through' in bc.get(XSI, '')
                st['side'] = (_ch(ft, 'SideOfFeature').text if _ch(ft, 'SideOfFeature') is not None else 'Center')
                st['same'] = (_ch(ft, 'IsGeomSameDirection').text != 'false') if _ch(ft, 'IsGeomSameDirection') is not None else True
                st['off'] = float(_ch(ft, 'SideOffset').text) if _ch(ft, 'SideOffset') is not None else 0
                ms = _ch(o, 'MachiningStrategy')
                st['ms'] = None if ms is None or ms.get(XSI) is None else (_tx(ms, 'AxialCuttingDepth', '0'), _tx(ms, 'AxialFinishCuttingDepth', '0'))
                ap = _ch(o, 'Approach'); rt = _ch(o, 'Retract')
                st['ap'] = None if ap is None else (_tx(ap, 'IsEnabled') == 'true', _tx(ap, 'ApproachType'), _tx(ap, 'ApproachMode'), _tx(ap, 'RadiusMultiplier', '1'))
                st['rt'] = None if rt is None else (_tx(rt, 'IsEnabled') == 'true', _tx(rt, 'RetractType'), _tx(rt, 'RetractMode'), _tx(rt, 'RadiusMultiplier', '1'), _tx(rt, 'OverLap', '0'))
                d.steps.append(st)
                namen.setdefault(gid, []).append(f"{st['name']} ({st['tool']})")
    for i, (gid, segs) in enumerate(geo.items(), 1):
        nm = ', '.join(namen.get(gid, [])) or '– ohne Bearbeitung –'
        d.konturen.append(Kontur(f'K{i}: {nm}', segs, gid, nm))
    return d

def lese_dxf(pfad):
    d = Dokument(); d.pfad = pfad; d.typ = 'dxf'
    raw = open(pfad, 'rb').read()
    try: txt = raw.decode('utf-8')
    except UnicodeDecodeError: txt = raw.decode('cp1252', errors='replace')
    L = txt.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    pairs = [(L[i].strip(), L[i+1].strip()) for i in range(0, len(L)-1, 2)]
    # ENTITIES-Bereich
    try:
        i0 = next(i for i in range(len(pairs)-1) if pairs[i] == ('2', 'ENTITIES'))
    except StopIteration:
        i0 = 0
    ents = []; cur = None
    for c, v in pairs[i0+1:]:
        if c == '0':
            if v == 'ENDSEC': break
            cur = {'typ': v, 'g': []}; ents.append(cur)
        elif cur is not None:
            cur['g'].append((c, v))
    loose = []
    def layer_of(e): return next((v for c, v in e['g'] if c == '8'), '0')
    def gnum(e, code, dflt=0.0):
        for c, v in e['g']:
            if c == code: return float(v)
        return dflt
    k = 0; i = 0
    while i < len(ents):
        e = ents[i]
        if e['typ'] == 'LWPOLYLINE':
            vs = []; flag = 0
            for c, v in e['g']:
                if c == '70': flag = int(v)
                elif c == '10': vs.append([float(v), 0, 0])
                elif c == '20' and vs: vs[-1][1] = float(v)
                elif c == '42' and vs: vs[-1][2] = float(v)
            k += 1; d.konturen.append(Kontur(f'K{k}: {layer_of(e)}', _verts2segs(vs, flag & 1), None, layer_of(e)))
        elif e['typ'] == 'POLYLINE':
            flag = int(gnum(e, '70', 0)); vs = []; j = i+1
            while j < len(ents) and ents[j]['typ'] == 'VERTEX':
                vs.append([gnum(ents[j], '10'), gnum(ents[j], '20'), gnum(ents[j], '42')]); j += 1
            k += 1; d.konturen.append(Kontur(f'K{k}: {layer_of(e)}', _verts2segs(vs, flag & 1), None, layer_of(e)))
            i = j
        elif e['typ'] == 'LINE':
            loose.append(('L', (gnum(e, '10'), gnum(e, '20')), (gnum(e, '11'), gnum(e, '21'))))
        elif e['typ'] == 'ARC':
            c = (gnum(e, '10'), gnum(e, '20')); r = gnum(e, '40'); a0 = math.radians(gnum(e, '50')); a1 = math.radians(gnum(e, '51'))
            loose.append(('A', (c[0]+r*math.cos(a0), c[1]+r*math.sin(a0)), (c[0]+r*math.cos(a1), c[1]+r*math.sin(a1)), c, r, False))
        i += 1
    for ch_ in _verkette(loose):
        k += 1; d.konturen.append(Kontur(f'K{k}: Linien/Bögen', ch_, None, 'LINE/ARC'))
    # Werkstück = größtes Rechteck mit Ecke 0/0, wenn vorhanden
    best = None
    for kk in d.konturen:
        if len(kk.orig) == 4 and all(s[0] == 'L' for s in kk.orig):
            xs = [s[1][0] for s in kk.orig]; ys = [s[1][1] for s in kk.orig]
            if min(xs) == 0 and min(ys) == 0 and (best is None or max(xs)*max(ys) > best[0]*best[1]):
                best = (max(xs), max(ys))
    if best: d.wp = (best[0], best[1], 0)
    return d

def _verts2segs(vs, closed):
    segs = []
    n = len(vs)
    for i in range(n if closed else n-1):
        a = vs[i]; b = vs[(i+1) % n]
        p0 = (a[0], a[1]); p1 = (b[0], b[1])
        if math.dist(p0, p1) < 1e-9: continue
        s = arc_from_bulge(p0, p1, a[2]) if abs(a[2]) > 1e-9 else None
        segs.append(s if s else ('L', p0, p1))
    return segs

def _verkette(loose, tol=0.01):
    rest = list(loose); out = []
    while rest:
        ch_ = [rest.pop(0)]
        changed = True
        while changed:
            changed = False
            for j, s in enumerate(rest):
                if math.dist(ch_[-1][2], s[1]) < tol: ch_.append(s); rest.pop(j); changed = True; break
                if math.dist(ch_[-1][2], s[2]) < tol: ch_.append(reverse([s])[0]); rest.pop(j); changed = True; break
                if math.dist(ch_[0][1], s[2]) < tol: ch_.insert(0, s); rest.pop(j); changed = True; break
                if math.dist(ch_[0][1], s[1]) < tol: ch_.insert(0, reverse([s])[0]); rest.pop(j); changed = True; break
        out.append(ch_)
    return out

_NUM = r'\s*(-?[\d.]+(?:[eE][-+]?\d+)?)\s*'
def lese_xcs(pfad):
    d = Dokument(); d.pfad = pfad; d.typ = 'xcs'
    raw = open(pfad, 'rb').read()
    for enc in ('utf-8-sig', 'cp1252'):
        try: txt = raw.decode(enc); break
        except UnicodeDecodeError: continue
    d.xcs_text = txt
    m = re.search(r'CreateFinishedWorkpieceBox\s*\(\s*"[^"]*"\s*,' + _NUM + ',' + _NUM + ',' + _NUM + r'\)', txt)
    if m: d.wp = tuple(float(x) for x in m.groups())
    lines = txt.split('\n'); pos = 0; offs = []
    for l in lines: offs.append(pos); pos += len(l) + 1
    i = 0; k = 0
    while i < len(lines):
        m = re.match(r'\s*CreatePolyline\s*\(\s*"([^"]*)"\s*,' + _NUM + ',' + _NUM, lines[i])
        if not m: i += 1; continue
        name = m.group(1); cur = (float(m.group(2)), float(m.group(3))); start = cur; segs = []
        j = i + 1
        while j < len(lines):
            l = lines[j].strip()
            if not l or l.startswith('//'):
                j += 1; continue
            ms = re.match(r'AddSegmentToPolyline\s*\(' + _NUM + ',' + _NUM, l)
            mc = re.match(r'AddArc2PointCenterToPolyline\s*\(' + _NUM + ',' + _NUM + ',' + _NUM + ',' + _NUM + r',\s*(true|false)', l, re.I)
            mr = re.match(r'AddArc2PointRadiusToPolyline\s*\(' + _NUM + ',' + _NUM + ',' + _NUM + r',\s*(true|false)\s*(?:,\s*(true|false))?', l, re.I)
            m3 = re.match(r'AddArc3PointsToPolyline\s*\(' + _NUM + ',' + _NUM + ',' + _NUM + ',' + _NUM, l)
            if ms:
                p = (float(ms.group(1)), float(ms.group(2))); segs.append(('L', cur, p)); cur = p
            elif mc:
                p = (float(mc.group(1)), float(mc.group(2))); c = (float(mc.group(3)), float(mc.group(4)))
                segs.append(('A', cur, p, c, math.dist(cur, c), mc.group(5).lower() == 'true')); cur = p
            elif mr:
                p = (float(mr.group(1)), float(mr.group(2))); r = float(mr.group(3)); cw = mr.group(4).lower() == 'true'
                big = (mr.group(5) or 'false').lower() == 'true'
                sw = 2*math.asin(min(1, math.dist(cur, p)/(2*r)))
                if big: sw = TWO_PI - sw
                b = math.tan(sw/4) * (-1 if cw else 1)
                s = arc_from_bulge(cur, p, b); segs.append(s or ('L', cur, p)); cur = p
            elif m3:
                pm = (float(m3.group(1)), float(m3.group(2))); p = (float(m3.group(3)), float(m3.group(4)))
                s = _arc3(cur, pm, p); segs.append(s or ('L', cur, p)); cur = p
            elif re.match(r'ClosePolyline', l):
                if math.dist(cur, start) > 1e-6: segs.append(('L', cur, start)); cur = start
                j += 1; break
            else:
                break
            j += 1
        k += 1
        if segs:
            d.konturen.append(Kontur(f'K{k}: {name}', segs, len(d.xcs_blocks), name))
            # Block: von CreatePolyline bis letzte Geometriezeile
            last = j - 1
            while last > i and (not lines[last].strip() or lines[last].strip().startswith('//')): last -= 1
            d.xcs_blocks.append((offs[i], offs[last] + len(lines[last]), name))
        i = j
    return d

def _arc3(a, b, c):
    ax, ay = a; bx, by = b; cx, cy = c
    dd = 2*(ax*(by-cy) + bx*(cy-ay) + cx*(ay-by))
    if abs(dd) < 1e-12: return None
    ux = ((ax*ax+ay*ay)*(by-cy) + (bx*bx+by*by)*(cy-ay) + (cx*cx+cy*cy)*(ay-by)) / dd
    uy = ((ax*ax+ay*ay)*(cx-bx) + (bx*bx+by*by)*(ax-cx) + (cx*cx+cy*cy)*(bx-ax)) / dd
    cw = ((bx-ax)*(cy-ay) - (by-ay)*(cx-ax)) < 0
    return ('A', a, c, (ux, uy), math.dist(a, (ux, uy)), cw)

def _pip(p, poly):
    x, y = p; ins = False; n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]; x2, y2 = poly[(i+1) % n]
        if (y1 > y) != (y2 > y) and x < (x2-x1)*(y-y1)/((y2-y1) or 1e-12) + x1: ins = not ins
    return ins

def lese(pfad):
    e = os.path.splitext(pfad)[1].lower()
    if e == '.pgmx': return lese_pgmx(pfad)
    if e == '.dxf': return lese_dxf(pfad)
    if e == '.xcs': return lese_xcs(pfad)
    raise ValueError('Dateityp nicht unterstützt: ' + e)

# =====================================================================
#   Schreiben
# =====================================================================
def fz(v):
    s = f"{float(v):.4f}".rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s

def _ser_pgmx(s):
    if s[0] == 'L':
        (x0, y0), (x1, y1) = s[1], s[2]; L = math.hypot(x1-x0, y1-y0) or 1e-9
        return f"8 0 {float(L)!r}\n1 {float(x0)!r} {float(y0)!r} 0 {float((x1-x0)/L)!r} {float((y1-y0)/L)!r} 0 \n"
    _, p0, p1, c, r, cw = s; sw = seg_sweep(s); a0 = math.atan2(p0[1]-c[1], p0[0]-c[0])
    if cw: t0 = (-a0) % TWO_PI; n = "0 0 -1 1 0 0 0 -1 0"
    else: t0 = a0 % TWO_PI; n = "0 0 1 1 0 0 0 1 0"
    return f"8 {float(t0)!r} {float(t0+sw)!r}\n2 {float(c[0])!r} {float(c[1])!r} 0 {n} {float(r)!r}\n"

def schreibe_pgmx(doc, ziel):
    zin = zipfile.ZipFile(doc.pfad)
    xn = [n for n in zin.namelist() if n.lower().endswith('.xml')][0]
    s = zin.read(xn).decode('utf-8')
    nid = max(int(x) for x in re.findall(r'>(\d{6,10})<', s)) + 1000
    for k in doc.konturen:
        if k.neu is None or k.key is None: continue
        m = re.search(r'<a:GeomGeometry i:type="a:GeomCompositeCurve"><Key[^>]*><ID>' + re.escape(k.key) + r'</ID>', s)
        if not m: continue
        i = m.start()
        k0 = s.index('<a:_serializingKeys', i); k1 = s.index('</a:_serializingKeys>', k0); ko = s.index('>', k0) + 1
        s = s[:ko] + ''.join(f'<b:unsignedInt>{nid+j}</b:unsignedInt>' for j in range(len(k.neu))) + s[k1:]
        nid += len(k.neu) + 10
        m0 = s.index('<a:_serializingMembers', i); m1 = s.index('</a:_serializingMembers>', m0); mo = s.index('>', m0) + 1
        s = s[:mo] + ''.join(f'<b:string>{_ser_pgmx(x)}</b:string>' for x in k.neu) + s[m1:]
    # alte Werkzeugbahnen entfernen -> Maestro berechnet neu
    s = re.sub(r'(<ToolpathList[^>]*?)>.*?</ToolpathList>', r'\1/>', s, flags=re.S)
    zout = zipfile.ZipFile(ziel, 'w', zipfile.ZIP_DEFLATED)
    for info in zin.infolist():
        data = zin.read(info.filename)
        if info.filename == xn: data = s.encode('utf-8')
        zi = zipfile.ZipInfo(info.filename, info.date_time); zi.compress_type = zipfile.ZIP_DEFLATED
        zout.writestr(zi, data)
    zout.close()

def xcs_polyline(name, segs):
    L = [f'CreatePolyline("{name}", {fz(segs[0][1][0])}, {fz(segs[0][1][1])});']
    for s in segs:
        x, y = s[2]
        if s[0] == 'L': L.append(f'AddSegmentToPolyline({fz(x)}, {fz(y)});')
        else: L.append(f'AddArc2PointCenterToPolyline({fz(x)}, {fz(y)}, {fz(s[3][0])}, {fz(s[3][1])}, {"true" if s[5] else "false"});')
    return L

def schreibe_xcs(doc, ziel, titel=''):
    if doc.typ == 'xcs' and doc.xcs_text:
        # Original-Skript behalten, nur Polylinien-Blöcke ersetzen
        txt = doc.xcs_text; teile = []; last = 0
        repl = {k.key: k for k in doc.konturen}
        for bi, (a, b, name) in enumerate(doc.xcs_blocks):
            k = repl.get(bi)
            teile.append(txt[last:a])
            if k is not None and k.neu is not None:
                teile.append('\r\n'.join(xcs_polyline(name, k.neu)))
            else:
                teile.append(txt[a:b])
            last = b
        teile.append(txt[last:])
        open(ziel, 'w', encoding='utf-8-sig', newline='').write(''.join(teile))
        return
    wp = doc.wp or (1000, 500, 20)
    L = [f'// {titel} – geglättet mit Geometrie Glätten v{VERSION}',
         'SetMachiningParameters("IJ", 1, 11, 16973825, false);' if doc.typ == 'pgmx' else '// Nur Geometrie',
         f'CreateFinishedWorkpieceBox("Werkstück", {fz(wp[0])}, {fz(wp[1])}, {fz(wp[2] or 20)});',
         'SelectWorkplane("Top");', '']
    byk = {k.key: k for k in doc.konturen}
    if doc.typ == 'pgmx' and doc.steps:
        for i, s in enumerate(doc.steps, 1):
            k = byk.get(s['gid'])
            if k is None or not s['enabled']: continue
            segs = k.aktuell; corr = {'Right': 2, 'Left': 1}.get(s['side'], 0)
            if not s['same']:
                segs = reverse(segs); corr = {2: 1, 1: 2}.get(corr, 0)
            depth = s['depth'] + (2 if s['through'] else 0)
            L.append(f'// {i}. {s["name"]}  ({s["tool"]}, Tiefe {fz(depth)}{" = durch + 2 mm" if s["through"] else ""})')
            L += ['ResetApproachStrategy();', 'ResetRetractStrategy();']
            ap = s['ap']; rt = s['rt']
            if ap and ap[0]:
                L.append(f'SetApproachStrategy({"true" if ap[1] == "Line" else "false"}, {"true" if ap[2] == "Quote" else "false"}, {ap[3]});')
            if rt and rt[0]:
                L.append(f'SetRetractStrategy({"true" if rt[1] == "Line" else "false"}, {"true" if rt[2] == "Quote" else "false"}, {rt[3]}, {rt[4]});')
            L += xcs_polyline(f'G{i}_{s["name"]}', segs)
            if s['ms']:
                L.append(f'CreateUnidirectionalMillingStrategy(true, {s["ms"][0]}, {s["ms"][1]}, 1, true);')
            L.append(f'CreateRoughFinish("{s["name"]}", {fz(depth)}, "", TypeOfProcess.GeneralRouting, "{s["tool"]}", "-1", {corr}, -1, -1, -1, {fz(s["off"])});')
            L += ['ResetApproachStrategy();', 'ResetRetractStrategy();', '']
        frei = [k for k in doc.konturen if k.key not in {s['gid'] for s in doc.steps}]
    else:
        frei = doc.konturen
    for i, k in enumerate(frei, 1):
        if _ist_werkstueck(k, doc): continue
        L.append(f'// Geometrie ohne Bearbeitung: {k.name}')
        L += xcs_polyline(f'Geo{i}', k.aktuell); L.append('')
    open(ziel, 'w', encoding='utf-8-sig', newline='\r\n').write('\n'.join(L) + '\n')

def _ist_werkstueck(k, doc):
    if not doc.wp or len(k.orig) != 4: return False
    xs = sorted(round(s[1][0], 3) for s in k.orig); ys = sorted(round(s[1][1], 3) for s in k.orig)
    return xs[0] == 0 and ys[0] == 0 and (abs(xs[-1]-doc.wp[0]) < 0.01 or abs(xs[-1]-doc.wp[1]) < 0.01)

def schreibe_dxf(doc, ziel):
    out = []
    def g(c, v): out.append(f"{c}\n{v}")
    wp = doc.wp
    lay = ["Obere Seite", "Rechte Seite", "Linke Seite", "Vordere Seite", "Hintere Seite", "Untere Seite"]
    g(0, "SECTION"); g(2, "HEADER"); g(9, "$ACADVER"); g(1, "AC1009"); g(9, "$INSUNITS"); g(70, 4); g(0, "ENDSEC")
    g(0, "SECTION"); g(2, "TABLES"); g(0, "TABLE"); g(2, "LAYER"); g(70, len(lay))
    for n in lay: g(0, "LAYER"); g(2, n); g(70, 0); g(62, 7); g(6, "CONTINUOUS")
    g(0, "ENDTAB"); g(0, "ENDSEC"); g(0, "SECTION"); g(2, "ENTITIES")
    def poly(layer, verts, closed, color=None):
        g(0, "POLYLINE"); g(8, layer)
        if color: g(62, color)
        g(66, 1); g(10, 0); g(20, 0); g(30, 0); g(70, 1 if closed else 0)
        for (x, y, b) in verts:
            g(0, "VERTEX"); g(8, layer); g(10, fz(x)); g(20, fz(y)); g(30, 0)
            if b: g(42, f"{b:.8f}")
        g(0, "SEQEND"); g(8, layer)
    if wp and doc.typ != 'dxf':
        dx, dy, dz = wp
        for n, (w, h) in zip(lay, [(dx, dy), (dy, dz), (dy, dz), (dx, dz), (dx, dz), (dx, dy)]):
            if w > 0 and h > 0: poly(n, [(0, 0, 0), (w, 0, 0), (w, h, 0), (0, h, 0)], True, 158)
    for k in doc.konturen:
        segs = k.aktuell
        if not segs: continue
        layer = k.info if doc.typ == 'dxf' and k.info and k.info != 'LINE/ARC' else "Obere Seite"
        cl = is_closed(segs)
        verts = [(s[1][0], s[1][1], bulge(s)) for s in segs]
        if not cl: verts.append((segs[-1][2][0], segs[-1][2][1], 0))
        poly(layer, verts, cl, 158 if (doc.typ == 'dxf' and _ist_werkstueck(k, doc)) else None)
    g(0, "ENDSEC"); g(0, "EOF")
    open(ziel, 'w', encoding='cp1252', errors='replace', newline='\r\n').write("\n".join(out) + "\n")

# =====================================================================
#   Oberfläche
# =====================================================================
ICON_B64 = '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'

# Dunkles Farbschema
PAL_DUNKEL = dict(bg='#1f2430', panel='#2a3040', text='#e6e9ef', akzent='#ff8c2a', linie='#4fa3ff', bogen='#52d273',
                  orig='#7a8296', sel='#ffd400', kurz='#ff4d4d', ws='#3a4255', knick='#ff4dff',
                  feld='#353c4f', knopf='#3a4255', aktiv='#4a5878', wsrand='#566080', punkt='#c0c8d8', dunkel='#1f2430')
# Helles Farbschema (weißer/heller Hintergrund)
PAL_HELL = dict(bg='#eaf0f6', panel='#eef2f7', text='#1d2733', akzent='#ff6f00', linie='#1565c0', bogen='#00897b',
                orig='#9aa7b6', sel='#ff6f00', kurz='#d32f2f', ws='#f3e3c3', knick='#c2185b',
                feld='#ffffff', knopf='#e3f0fd', aktiv='#c9def5', wsrand='#b08a50', punkt='#5b6b7f', dunkel='#ffffff')

# Auswählbare Hintergründe:  Name -> (Basis-Palette, Zeichenflächen-Hintergrund)
HINTERGRUND = {'Weiß':   ('hell',   '#ffffff'),
               'Hell':   ('hell',   '#eaf0f6'),
               'Dunkel': ('dunkel', '#1f2430'),
               'Schwarz':('dunkel', '#000000')}

# FARBE ist die aktive Palette (wird beim Umschalten in-place ersetzt, damit alles sofort umfärbt)
FARBE = dict(PAL_DUNKEL)
FARBE_HELL = PAL_HELL        # Rückwärts-Kompatibilität (Einbau in PGMX to XCS)


def _palette_setzen(name):
    """Aktive Palette FARBE auf den gewählten Hintergrund umstellen (in-place)."""
    basis, cbg = HINTERGRUND.get(name, HINTERGRUND['Weiß'])
    pal = dict(PAL_HELL if basis == 'hell' else PAL_DUNKEL)
    pal['bg'] = cbg
    FARBE.clear(); FARBE.update(pal)
HILFE = f"""GEOMETRIE GLÄTTEN  v{VERSION}   –   Anleitung (F1)
=====================================================

WOZU?
Nachgezeichnete oder schlecht exportierte Konturen bestehen oft aus hunderten
kleinen Linien. Maestro fräst das ruckelig und langsam. Das Tool glättet die
Kontur und ersetzt sie durch wenige, saubere Elemente.

HINTERGRUND (oben rechts)
   Umschaltbar: Weiß / Hell / Dunkel / Schwarz. Standard ist Weiß. Die Linien- und
   Bogenfarben passen sich automatisch an, damit alles gut sichtbar bleibt.

KNOPF "🪵 Für Holz"
   Ein Klick: setzt gute Werte fürs Fräsen auf Holz (Linien+Bögen, Toleranz 0,10 mm) und
   glättet ALLE Konturen auf einmal. Danach wird angezeigt, wie viele Segmente vorher und
   nachher da sind. Das ist der schnelle Weg, um aus vielen kleinen Font-Linien wenige
   saubere Bögen zu machen – sonst bricht Maestro beim positiven Fräsen an der Datenmenge ab.
   Reicht es nicht, Toleranz größer stellen (0,15–0,20 mm) und nochmal drücken.

1. DATEI ÖFFNEN  (Strg+O)
   .pgmx  – Maestro-Projekt: Geometrien + Bearbeitungen werden gelesen
   .xcs   – Maestro-Skript: Polylinien werden gelesen, der Rest bleibt erhalten
   .dxf   – LWPOLYLINE, POLYLINE (auch mit Bögen), LINE + ARC (werden verkettet)

2. KONTUREN (links oben)
   Liste aller Konturen mit Anzahl Segmente vorher -> nachher und Abweichung.
   Haken "Glätten" per Doppelklick an/aus. Konturen, die schon echte Bögen
   haben (z. B. konstruierte Rahmen), sind standardmäßig AUS.

3. GLÄTTEN  (Strg+G)
   Variante A  Linien + Bögen: tangentiale Bögen, sehr wenige Elemente,
               ruhigste Maschinenbewegung (empfohlen).
   Variante B  Polylinie: nur gerade Stücke, geglättet und ausgedünnt –
               falls Maestro mit Bögen Probleme macht.
   Glättung (mm)   Wie stark Zittern/Rauschen entfernt wird (0 = keine).
                   Schriftzug aus Foto: 0,05 – 0,15.  Konstruiert: 0 – 0,02
   Toleranz (mm)   Wie genau die neuen Elemente der geglätteten Kurve folgen.
   Eckwinkel (°)   Ab diesem Knick bleibt eine Ecke scharf.
   Gerade ab (mm)  Linien ab dieser Länge bleiben unverändert.
   Nur gewählte    Glättet nur die markierte Kontur.
   "Zurücksetzen" stellt das Original wieder her.

4. GRAFIK
   Mausrad = Zoom zur Maus, rechte oder mittlere Taste ziehen = Verschieben,
   F = Einpassen, Klick = Segment wählen.
   Blau = Linie, Grün = Bogen, Grau = Original, Gelb = Auswahl,
   Rot = kurzes Segment (unter "kurz <" mm), Magenta-Punkt = Knick am Übergang.
   Anzeige: Original / Neu / Beide, Punkte ein/aus.

5. SEGMENTE + EIGENSCHAFTEN (rechts)
   Tabelle aller Segmente der gewählten Kontur: Nr, Typ, Länge, Radius, Knick.
   Klick in Tabelle oder Grafik -> Eigenschaften: Start, Ende, Länge, Radius,
   Mittelpunkt, Öffnungswinkel, Drehrichtung, Knick zum Vorgänger/Nachfolger.
   Pfeiltasten Auf/Ab = nächstes/voriges Segment.

6. SPEICHERN
   PGMX (nur wenn .pgmx geöffnet): Geometrie ersetzt, alle Bearbeitungen
        bleiben. Alte Werkzeugbahnen werden entfernt -> Maestro berechnet neu.
        Falls nicht automatisch: Bearbeitungen markieren und neu berechnen.
   XCS: aus .pgmx mit allen Fräsungen (Werkzeug, Tiefe, Seite, An-/Abfahren);
        aus .xcs werden nur die Polylinien ersetzt, Rest bleibt gleich.
   DXF: R12, Polylinien mit Bögen (Bulge) – liest Maestro direkt.

7. MEHRFACHAUSWAHL
   Knöpfe "▭ Rechteck" / "◯ Lasso" (Anzeige-Zeile) wählen die Form.
   Linke Maustaste in der Grafik ziehen  = Bereich wählen (neue Auswahl)
   Shift + ziehen                       = zur Auswahl hinzufügen
   Strg  + ziehen                       = jeweils andere Form (Rechteck <-> Lasso)
   Shift/Strg + Klick                   = einzelnes Segment dazu / weg
   Strg+A                      = ganze gewählte Kontur wählen
   Esc                         = Auswahl aufheben
   Gewählte Segmente sind gelb; rechts stehen Anzahl, Länge, Konturen.
   Aktionen (Knopfleiste "Auswahl" oder Doppelklick rechts in der Grafik):
     glätten   – nur den gewählten Bereich glätten (Endpunkte bleiben fest)
     → Linie   – Bereich durch EINE Linie ersetzen (z. B. wackelige Gerade)
     → Bogen   – Bereich durch EINEN Bogen über Anfang/Mitte/Ende ersetzen
     ganze Kontur(en) glätten – alle Konturen, die in der Auswahl vorkommen
   Strg+Z = Rückgängig (bis 30 Schritte), auch nach "Glätten".

ZACKEN / RÜCKLÄUFER
   Beim Nachzeichnen entstehen manchmal winzige Spitzen, an denen die Linie
   kurz umkehrt (Knick > 120°, Segment <= 1,5 mm). Maestro zeigt dort eine
   kleine Schlaufe, die Fräse macht eine Zacke. Die Spalte "Zacken" und rote
   Kreuze in der Grafik zeigen sie an; "Glätten" entfernt sie automatisch.
   Mit "Anzeige: Original" sieht man sie im Original.

TIPPS
 * Zuerst Variante A probieren, Abweichung in der Liste prüfen (< 0,3 mm ist
   bei Schriftzügen unsichtbar).
 * Knick-Punkte zeigen, wo die Kontur nicht tangential ist – nach A sollten
   nur noch echte Ecken einen Knick haben.
 * Durchfräsungen (Außenkontur) bekommen in der XCS Tiefe + 2 mm.
"""

class GlaettenApp:
    def __init__(self, master, pfad=None, eingebettet=False):
        self.m = master; self.doc = None; self.sel_k = None; self.sel_s = None
        self.scale = 1.0; self.ox = 0; self.oy = 0; self._drag = None
        self.eingebettet = eingebettet
        if eingebettet:
            FARBE.update(FARBE_HELL)      # in PGMX to XCS: helle Oberfläche wie das Hauptprogramm
        self.msel = set()          # Mehrfachauswahl: {(kontur_index, segment_index)}
        self.undo = []; self._band = None; self._bandpts = []; self._press = None
        master.title(f'Geometrie Glätten v{VERSION} – JB')
        try:
            # eingebettet: Icon nur für dieses Fenster (sonst ändert sich das Icon des Hauptprogramms)
            self._icon = tk.PhotoImage(master=master, data=ICON_B64); master.iconphoto(not eingebettet, self._icon)
        except Exception:
            pass
        # Hintergrund: eigenständig standardmäßig hell/weiß; eingebettet das Schema des Hosts lassen
        self.bg_mode = 'Dunkel' if eingebettet else 'Weiß'
        if not eingebettet:
            _palette_setzen(self.bg_mode)
        master.geometry('1400x850'); master.configure(bg=FARBE['bg'])
        self._style(); self._bau()
        for seq, fn in [('<Control-o>', lambda e: self.oeffnen()), ('<Control-g>', lambda e: self.glaetten()),
                        ('<F1>', lambda e: self.hilfe()), ('<KeyPress-f>', lambda e: self.einpassen()),
                        ('<Up>', lambda e: self.schritt(-1)), ('<Down>', lambda e: self.schritt(1)),
                        ('<Control-z>', lambda e: self.rueckgaengig()), ('<Escape>', lambda e: self.auswahl_leeren()),
                        ('<Control-a>', lambda e: self.alles_waehlen())]:
            master.bind(seq, fn)
        if pfad: master.after(100, lambda: self.laden(pfad))

    # ---------- Aufbau ----------
    def _style(self):
        st = ttk.Style(self.m)
        if self.eingebettet:
            # in einem anderen Tool (z. B. PGMX to XCS): dessen Farbschema NICHT umstellen,
            # nur die eigenen Knopf-Stile anlegen
            st.configure('Klein.TButton', padding=(2, 2))
            st.configure('Akzent.TButton', background=FARBE['akzent'], foreground=FARBE['dunkel'], font=('Segoe UI', 9, 'bold'))
            st.map('Akzent.TButton', background=[('active', '#ffa552')])
            return
        try: st.theme_use('clam')
        except tk.TclError: pass
        st.configure('.', background=FARBE['panel'], foreground=FARBE['text'], fieldbackground=FARBE['feld'], font=('Segoe UI', 9))
        st.configure('Treeview', background=FARBE['feld'], foreground=FARBE['text'], rowheight=20)
        st.map('Treeview', background=[('selected', FARBE['aktiv'])])
        st.configure('Treeview.Heading', background=FARBE['knopf'], foreground=FARBE['text'])
        st.configure('TButton', padding=5, background=FARBE['knopf'])
        st.map('TButton', background=[('active', FARBE['aktiv'])])
        st.configure('Klein.TButton', padding=(2, 2))
        st.configure('Akzent.TButton', background=FARBE['akzent'], foreground=FARBE['dunkel'], font=('Segoe UI', 9, 'bold'))
        st.map('Akzent.TButton', background=[('active', '#ffa552')])
        st.configure('TLabelframe', background=FARBE['panel']); st.configure('TLabelframe.Label', background=FARBE['panel'], foreground=FARBE['akzent'])
        st.configure('TRadiobutton', background=FARBE['panel']); st.configure('TCheckbutton', background=FARBE['panel'])
        st.configure('TCombobox', fieldbackground=FARBE['feld'], background=FARBE['knopf'], foreground=FARBE['text'])

    def _set_bg(self, mode=None):
        """Hintergrund/Farbschema der Oberfläche umstellen (hell/weiß ⇄ dunkel/schwarz)."""
        if self.eingebettet:
            return
        if mode is None:
            mode = self.v_bg.get()
        _palette_setzen(mode)
        self.bg_mode = mode
        self._style()                       # ttk-Stile neu aus FARBE aufbauen
        try:
            self.m.configure(bg=FARBE['bg'])
            self.cv.configure(bg=FARBE['bg'])
            self._logo.configure(bg=FARBE['akzent'], fg=FARBE['dunkel'])
            for b in (self.btn_rect, self.btn_lasso):
                b.configure(bg=FARBE['knopf'], fg=FARBE['text'], selectcolor=FARBE['akzent'],
                            activebackground=FARBE['aktiv'])
            self.txt_eig.configure(bg=FARBE['feld'], fg=FARBE['text'])
        except Exception:
            pass
        self.zeichne()

    def _bau(self):
        top = ttk.Frame(self.m, padding=4); top.pack(fill='x')
        logo = tk.Label(top, text=' JB ', bg=FARBE['akzent'], fg=FARBE['dunkel'], font=('Segoe UI', 11, 'bold')); logo.pack(side='left', padx=(0, 6))
        self._logo = logo
        ttk.Button(top, text='📂 Öffnen', command=self.oeffnen).pack(side='left')
        ttk.Button(top, text='💾 PGMX', command=lambda: self.speichern('pgmx')).pack(side='left', padx=(6, 0))
        ttk.Button(top, text='💾 XCS', command=lambda: self.speichern('xcs')).pack(side='left', padx=2)
        ttk.Button(top, text='💾 DXF', command=lambda: self.speichern('dxf')).pack(side='left')
        ttk.Button(top, text='?  Anleitung (F1)', command=self.hilfe).pack(side='right')
        if not self.eingebettet:
            self.v_bg = tk.StringVar(value=self.bg_mode)
            cbbg = ttk.Combobox(top, textvariable=self.v_bg, width=8, state='readonly',
                                values=list(HINTERGRUND.keys()))
            cbbg.pack(side='right', padx=(0, 8)); cbbg.bind('<<ComboboxSelected>>', lambda e: self._set_bg())
            ttk.Label(top, text='Hintergrund:').pack(side='right', padx=(0, 3))
        top = ttk.Frame(self.m, padding=(4, 0, 4, 4)); top.pack(fill='x')
        self.v_mode = tk.StringVar(value='A')
        ttk.Radiobutton(top, text='A  Linien + Bögen', variable=self.v_mode, value='A', command=self._mode_tol).pack(side='left')
        ttk.Radiobutton(top, text='B  Polylinie', variable=self.v_mode, value='B', command=self._mode_tol).pack(side='left', padx=(4, 8))
        self.v_sig = tk.StringVar(value='0.08'); self.v_tol = tk.StringVar(value='0.05')
        self.v_eck = tk.StringVar(value='40'); self.v_lang = tk.StringVar(value='15'); self.v_kurz = tk.StringVar(value='1.0')
        for lab, var, w in [('Glättung mm', self.v_sig, 5), ('Toleranz mm', self.v_tol, 5), ('Eckwinkel °', self.v_eck, 4), ('Gerade ab mm', self.v_lang, 4)]:
            ttk.Label(top, text=lab).pack(side='left', padx=(4, 2)); ttk.Entry(top, textvariable=var, width=w).pack(side='left')
        self.v_nursel = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text='nur gewählte', variable=self.v_nursel).pack(side='left', padx=6)
        ttk.Button(top, text='✨ Glätten', style='Akzent.TButton', command=self.glaetten).pack(side='left', padx=2)
        ttk.Button(top, text='🪵 Für Holz', command=self.fuer_holz).pack(side='left', padx=2)
        ttk.Button(top, text='↺ Zurücksetzen', command=self.zuruecksetzen).pack(side='left', padx=2)
        ttk.Button(top, text='⟲ Rückgängig', command=self.rueckgaengig).pack(side='left', padx=2)


        pw = ttk.PanedWindow(self.m, orient='horizontal'); pw.pack(fill='both', expand=True)
        # links: Konturen + Grafik
        links = ttk.Frame(pw); pw.add(links, weight=4)
        kf = ttk.Labelframe(links, text='Konturen  (Doppelklick = Glätten an/aus)'); kf.pack(fill='x', padx=4, pady=2)
        self.tk_list = ttk.Treeview(kf, columns=('g', 'vor', 'nach', 'bo', 'abw', 'kurz', 'zack'), show='tree headings', height=6)
        for c, t, w in [('#0', 'Kontur', 380), ('g', 'Glätten', 60), ('vor', 'Segm. vorher', 90), ('nach', 'nachher', 70),
                        ('bo', 'davon Bögen', 80), ('abw', 'Abw. mm', 70), ('kurz', 'kurz', 50), ('zack', 'Zacken', 55)]:
            self.tk_list.heading(c, text=t); self.tk_list.column(c, width=w, anchor='w' if c == '#0' else 'center')
        self.tk_list.pack(fill='x')
        self.tk_list.bind('<<TreeviewSelect>>', self._k_sel); self.tk_list.bind('<Double-1>', self._k_toggle)
        ansicht = ttk.Frame(links); ansicht.pack(fill='x', padx=4)
        self.v_ans = tk.StringVar(value='beide'); self.v_pkt = tk.BooleanVar(value=True); self.v_kn = tk.BooleanVar(value=True)
        ttk.Label(ansicht, text='Anzeige:').pack(side='left')
        for t in ('Original', 'Neu', 'beide'):
            ttk.Radiobutton(ansicht, text=t, variable=self.v_ans, value=t.lower() if t != 'beide' else 'beide', command=self.zeichne).pack(side='left')
        ttk.Checkbutton(ansicht, text='Punkte', variable=self.v_pkt, command=self.zeichne).pack(side='left', padx=6)
        ttk.Checkbutton(ansicht, text='Knicke', variable=self.v_kn, command=self.zeichne).pack(side='left')
        ttk.Label(ansicht, text=' kurz<').pack(side='left'); e = ttk.Entry(ansicht, textvariable=self.v_kurz, width=4); e.pack(side='left')
        e.bind('<Return>', lambda ev: (self._liste(), self.zeichne()))
        ttk.Label(ansicht, text='mm ').pack(side='left')
        ttk.Button(ansicht, text='⤢ Einpassen', command=self.einpassen).pack(side='left')
        ttk.Separator(ansicht, orient='vertical').pack(side='left', fill='y', padx=6)
        ttk.Label(ansicht, text='Auswahl:').pack(side='left')
        self.v_selmode = tk.StringVar(value='rechteck')
        self.btn_rect = tk.Radiobutton(ansicht, text='▭ Rechteck', variable=self.v_selmode, value='rechteck', indicatoron=False,
                                       bg=FARBE['knopf'], fg=FARBE['text'], selectcolor=FARBE['akzent'], activebackground=FARBE['aktiv'],
                                       relief='flat', padx=6, pady=2, command=self._selmode_hint)
        self.btn_lasso = tk.Radiobutton(ansicht, text='◌ Lasso', variable=self.v_selmode, value='lasso', indicatoron=False,
                                        bg=FARBE['knopf'], fg=FARBE['text'], selectcolor=FARBE['akzent'], activebackground=FARBE['aktiv'],
                                        relief='flat', padx=6, pady=2, command=self._selmode_hint)
        self.btn_rect.pack(side='left', padx=1); self.btn_lasso.pack(side='left', padx=(1, 6))
        ttk.Button(ansicht, style='Klein.TButton', width=7, text='glätten', command=self.auswahl_glaetten).pack(side='left', padx=1)
        ttk.Button(ansicht, style='Klein.TButton', width=7, text='→ Linie', command=lambda: self.auswahl_ersetzen('L')).pack(side='left', padx=1)
        ttk.Button(ansicht, style='Klein.TButton', width=7, text='→ Bogen', command=lambda: self.auswahl_ersetzen('A')).pack(side='left', padx=1)
        self.lbl_maus = ttk.Label(ansicht, text=''); self.lbl_maus.pack(side='right')
        self.cv = tk.Canvas(links, bg=FARBE['bg'], highlightthickness=0); self.cv.pack(fill='both', expand=True, padx=4, pady=4)
        self.cv.bind('<Configure>', lambda e: self.zeichne())
        self.cv.bind('<MouseWheel>', self._wheel); self.cv.bind('<Button-4>', lambda e: self._zoom(e, 1.2)); self.cv.bind('<Button-5>', lambda e: self._zoom(e, 1/1.2))
        for b in ('<ButtonPress-2>', '<ButtonPress-3>'): self.cv.bind(b, self._pan0)
        for b in ('<B2-Motion>', '<B3-Motion>'): self.cv.bind(b, self._pan)
        self.cv.bind('<ButtonPress-1>', self._b1_down); self.cv.bind('<B1-Motion>', self._b1_move)
        self.cv.bind('<ButtonRelease-1>', self._b1_up); self.cv.bind('<Motion>', self._maus)
        self.menu = tk.Menu(self.m, tearoff=0)
        for t, fn in [('Auswahl glätten', self.auswahl_glaetten), ('Auswahl → eine Linie', lambda: self.auswahl_ersetzen('L')),
                      ('Auswahl → ein Bogen (3 Punkte)', lambda: self.auswahl_ersetzen('A')), (None, None),
                      ('Ganze Kontur(en) der Auswahl glätten', self.auswahl_konturen_glaetten),
                      ('Auswahl aufheben (Esc)', self.auswahl_leeren), (None, None), ('Rückgängig (Strg+Z)', self.rueckgaengig)]:
            if t is None: self.menu.add_separator()
            else: self.menu.add_command(label=t, command=fn)
        self.cv.bind('<Double-Button-3>', lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        # rechts: Segmente + Eigenschaften
        rechts = ttk.Frame(pw); pw.add(rechts, weight=1)
        sf = ttk.Labelframe(rechts, text='Segmente der gewählten Kontur'); sf.pack(fill='both', expand=True, padx=4, pady=2)
        self.tk_seg = ttk.Treeview(sf, columns=('typ', 'len', 'rad', 'kn'), show='headings')
        for c, t, w in [('typ', 'Typ', 50), ('len', 'Länge', 70), ('rad', 'Radius', 70), ('kn', 'Knick °', 60)]:
            self.tk_seg.heading(c, text=t); self.tk_seg.column(c, width=w, anchor='center')
        sb = ttk.Scrollbar(sf, command=self.tk_seg.yview); self.tk_seg.configure(yscrollcommand=sb.set)
        self.tk_seg.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        self.tk_seg.bind('<<TreeviewSelect>>', self._s_sel)
        ef = ttk.Labelframe(rechts, text='Eigenschaften'); ef.pack(fill='x', padx=4, pady=2)
        self.txt_eig = tk.Text(ef, height=17, width=40, bg=FARBE['feld'], fg=FARBE['text'], font=('Consolas', 10), relief='flat')
        self.txt_eig.pack(fill='both')
        self.status = ttk.Label(self.m, text='Datei öffnen (Strg+O) – Hilfe mit F1', anchor='w'); self.status.pack(fill='x')

    def _mode_tol(self):
        self.v_tol.set('0.05' if self.v_mode.get() == 'A' else '0.08')

    # ---------- Datei ----------
    def oeffnen(self):
        p = filedialog.askopenfilename(filetypes=[('Maestro / CAD', '*.pgmx *.xcs *.dxf'), ('PGMX', '*.pgmx'), ('XCS', '*.xcs'), ('DXF', '*.dxf'), ('Alle', '*.*')])
        if p: self.laden(p)

    def laden(self, pfad):
        try:
            self.doc = lese(pfad)
        except Exception as ex:
            messagebox.showerror('Fehler beim Öffnen', f'{pfad}\n\n{ex}'); return
        for k in self.doc.konturen:
            k.aktiv = not k.hat_boegen and len(k.orig) > 4 and not _ist_werkstueck(k, self.doc)
        self.sel_k = self.doc.konturen[0] if self.doc.konturen else None; self.sel_s = None
        self._liste(); self.einpassen(); self._seg_liste()
        n = sum(len(k.orig) for k in self.doc.konturen)
        self.status.config(text=f'{os.path.basename(pfad)}  –  {len(self.doc.konturen)} Konturen, {n} Segmente'
                                + (f', {len(self.doc.steps)} Bearbeitungen' if self.doc.steps else ''))

    def speichern(self, art):
        if not self.doc: return
        if art == 'pgmx' and self.doc.typ != 'pgmx':
            messagebox.showinfo('PGMX', 'PGMX kann nur gespeichert werden, wenn eine .pgmx geöffnet wurde.\n'
                                'Tipp: als XCS speichern und mit PGMX to XCS / XConverter umwandeln.'); return
        basis = os.path.splitext(os.path.basename(self.doc.pfad))[0]
        zus = '_Linien_Boegen' if self.v_mode.get() == 'A' else '_Polylinie'
        if not any(k.neu is not None for k in self.doc.konturen): zus = '_Kopie'
        p = filedialog.asksaveasfilename(defaultextension='.' + art, initialfile=basis + zus + '.' + art,
                                         initialdir=os.path.dirname(self.doc.pfad), filetypes=[(art.upper(), '*.' + art)])
        if not p: return
        if os.path.abspath(p) == os.path.abspath(self.doc.pfad):
            messagebox.showwarning('Speichern', 'Bitte nicht die Originaldatei überschreiben – anderen Namen wählen.'); return
        try:
            if art == 'pgmx': schreibe_pgmx(self.doc, p)
            elif art == 'xcs': schreibe_xcs(self.doc, p, basis)
            else: schreibe_dxf(self.doc, p)
        except Exception as ex:
            messagebox.showerror('Fehler beim Speichern', str(ex)); return
        hin = '\n\nHinweis: Werkzeugbahnen wurden entfernt – Maestro berechnet sie neu.' if art == 'pgmx' else ''
        self.status.config(text=f'Gespeichert: {p}')
        if messagebox.askyesno('Gespeichert', f'{p}{hin}\n\nOrdner öffnen?'):
            try: os.startfile(os.path.dirname(p))
            except Exception: pass

    # ---------- Glätten ----------
    def _num(self, v, d):
        try: return float(v.get().replace(',', '.'))
        except ValueError: return d

    def glaetten(self):
        if not self.doc: return
        mode = self.v_mode.get(); sig = self._num(self.v_sig, 0.08); tol = max(0.005, self._num(self.v_tol, 0.05))
        eck = self._num(self.v_eck, 40); lang = self._num(self.v_lang, 15)
        ziel = [self.sel_k] if self.v_nursel.get() and self.sel_k else [k for k in self.doc.konturen if k.aktiv]
        self._merke(); self.msel.clear()
        self.m.config(cursor='watch'); self.m.update()
        try:
            for i, k in enumerate(ziel, 1):
                self.status.config(text=f'Glätte {i}/{len(ziel)}: {k.name}'); self.m.update()
                k.neu = glaetten(k.orig, mode, sig, tol, eck, lang)
                k.abw = abweichung(k.orig, k.neu)
        finally:
            self.m.config(cursor='')
        self.sel_s = None; self._liste(); self._seg_liste(); self.zeichne()
        v = sum(len(k.orig) for k in self.doc.konturen); n = sum(len(k.aktuell) for k in self.doc.konturen)
        self.status.config(text=f'Geglättet (Variante {mode}):  {v} → {n} Segmente gesamt')

    def fuer_holz(self):
        """Ein-Klick-Vorgabe: alle Konturen datensparend glätten (gut fürs Fräsen auf Holz)."""
        if not self.doc:
            messagebox.showinfo('Für Holz optimieren', 'Erst eine Datei öffnen (Strg+O).'); return
        # gute Werte fürs Holzfräsen: Linien+Bögen, Toleranz 0,10 mm (auf Holz unsichtbar)
        self.v_mode.set('A'); self.v_sig.set('0,08'); self.v_tol.set('0,10')
        self.v_eck.set('40'); self.v_lang.set('15'); self.v_nursel.set(False)
        for k in self.doc.konturen:
            k.aktiv = True
        self.glaetten()
        v = sum(len(k.orig) for k in self.doc.konturen)
        n = sum(len(k.aktuell) for k in self.doc.konturen)
        pct = 0 if v <= 0 else round(100 * (v - n) / v)
        self.status.config(text=f'Für Holz optimiert:  {v} → {n} Segmente gesamt  (−{pct} %)')
        messagebox.showinfo('Für Holz optimieren',
                            f'Alle Konturen wurden datensparend geglättet (Toleranz 0,10 mm,\n'
                            f'Linien + Bögen). Die Form bleibt erhalten.\n\n'
                            f'Segmente vorher:   {v}\nSegmente nachher:  {n}   (−{pct} %)\n\n'
                            f'Weniger Segmente = weniger Daten fürs Ausräumen/positive Fräsen in Maestro.\n'
                            f'Reicht es noch nicht, Toleranz größer wählen (z. B. 0,15–0,20 mm) und erneut '
                            f'„Für Holz“ drücken. Alles mit Strg+Z umkehrbar.')

    def zuruecksetzen(self):
        if not self.doc: return
        self._merke(); self.msel.clear()
        for k in ([self.sel_k] if self.v_nursel.get() and self.sel_k else self.doc.konturen): k.neu = None
        self._liste(); self._seg_liste(); self.zeichne()

    # ---------- Listen ----------
    def _kurz(self): return self._num(self.v_kurz, 1.0)

    def _liste(self):
        t = self.tk_list; t.delete(*t.get_children())
        if not self.doc: return
        for i, k in enumerate(self.doc.konturen):
            a = k.aktuell
            t.insert('', 'end', iid=str(i), text=k.name, values=(
                '✔' if k.aktiv else '–', len(k.orig), len(k.neu) if k.neu is not None else '', sum(s[0] == 'A' for s in a),
                f"{getattr(k, 'abw', 0):.2f}" if k.neu is not None else '', sum(seg_len(s) < self._kurz() for s in a),
                len(zacken_finden(a)) or ''), tags=('zack',) if zacken_finden(a) else ())
        t.tag_configure('zack', foreground=FARBE['kurz'])
        if self.sel_k in self.doc.konturen:
            t.selection_set(str(self.doc.konturen.index(self.sel_k)))

    def _k_sel(self, e=None):
        s = self.tk_list.selection()
        if not s or not self.doc: return
        k = self.doc.konturen[int(s[0])]
        if k is not self.sel_k:
            self.sel_k = k; self.sel_s = None; self._seg_liste(); self.zeichne()

    def _k_toggle(self, e):
        it = self.tk_list.identify_row(e.y)
        if not it: return
        k = self.doc.konturen[int(it)]; k.aktiv = not k.aktiv; self._liste()

    def _seg_liste(self):
        t = self.tk_seg; t.delete(*t.get_children()); self._eig()
        if not self.sel_k: return
        segs = self._segs_anzeige(); n = len(segs); cl = is_closed(segs)
        for i, s in enumerate(segs):
            kn = knick_grad(segs[i-1], s) if (i > 0 or cl) else 0
            tags = ('kurz',) if seg_len(s) < self._kurz() else (('knick',) if kn > 5 else ())
            t.insert('', 'end', iid=str(i), values=(
                'Linie' if s[0] == 'L' else 'Bogen', f'{seg_len(s):.3f}', f'{s[4]:.3f}' if s[0] == 'A' else '', f'{kn:.1f}'), tags=tags)
        t.tag_configure('kurz', foreground=FARBE['kurz']); t.tag_configure('knick', foreground=FARBE['knick'])

    def _segs_anzeige(self):
        if not self.sel_k: return []
        return self.sel_k.orig if self.v_ans.get() == 'original' else self.sel_k.aktuell

    def _s_sel(self, e=None):
        s = self.tk_seg.selection()
        if not s: return
        i = int(s[0])
        if i != self.sel_s:
            self.sel_s = i; self._eig(); self.zeichne()

    def schritt(self, d):
        if self.m.focus_get() in (self.tk_list,): return
        segs = self._segs_anzeige()
        if not segs: return
        i = 0 if self.sel_s is None else (self.sel_s + d) % len(segs)
        self.sel_s = i; self.tk_seg.selection_set(str(i)); self.tk_seg.see(str(i)); self._eig(); self.zeichne()

    def _eig(self):
        T = self.txt_eig; T.config(state='normal'); T.delete('1.0', 'end')
        segs = self._segs_anzeige()
        if self.sel_k is None:
            T.insert('end', 'Keine Kontur gewählt.'); T.config(state='disabled'); return
        k = self.sel_k
        if self.sel_s is None or self.sel_s >= len(segs):
            L = sum(seg_len(s) for s in segs)
            T.insert('end', f"Kontur: {k.name}\n\nSegmente    : {len(segs)}\n  Linien    : {sum(s[0]=='L' for s in segs)}\n"
                            f"  Bögen     : {sum(s[0]=='A' for s in segs)}\nLänge ges.  : {L:.2f} mm\n"
                            f"Geschlossen : {'ja' if is_closed(segs) else 'nein'}\n"
                            f"kürzestes   : {min((seg_len(s) for s in segs), default=0):.3f} mm\n"
                            f"Zacken     : {len(zacken_finden(segs))}  (Rückläufer)\n"
                            f"Knicke > 5° : {sum(knick_grad(segs[i-1], segs[i]) > 5 for i in range(1 if not is_closed(segs) else 0, len(segs)))}\n"
                            + (f"\nAbweichung zum Original: {k.abw:.3f} mm" if k.neu is not None else '\n(noch nicht geglättet)')
                            + f"\n\nBearbeitung: {k.info}")
            T.config(state='disabled'); return
        i = self.sel_s; s = segs[i]; n = len(segs); cl = is_closed(segs)
        kv = knick_grad(segs[i-1], s) if (i > 0 or cl) else None
        kn = knick_grad(s, segs[(i+1) % n]) if (i < n-1 or cl) else None
        z = [f"Segment {i+1} von {n}   ({'Neu' if self.v_ans.get() != 'original' and k.neu is not None else 'Original'})",
             f"Typ        : {'LINIE' if s[0]=='L' else 'BOGEN'}",
             f"Start  X   : {s[1][0]:10.4f}", f"       Y   : {s[1][1]:10.4f}",
             f"Ende   X   : {s[2][0]:10.4f}", f"       Y   : {s[2][1]:10.4f}",
             f"Länge      : {seg_len(s):10.4f} mm"]
        if s[0] == 'L':
            z.append(f"Winkel     : {math.degrees(math.atan2(s[2][1]-s[1][1], s[2][0]-s[1][0])):10.3f} °")
        else:
            z += [f"Radius     : {s[4]:10.4f} mm", f"Mitte  X   : {s[3][0]:10.4f}", f"       Y   : {s[3][1]:10.4f}",
                  f"Öffnung    : {math.degrees(seg_sweep(s)):10.3f} °", f"Drehsinn   : {'im Uhrzeigersinn (CW, G2)' if s[5] else 'gegen Uhrzeiger (CCW, G3)'}",
                  f"Sehne      : {math.dist(s[1], s[2]):10.4f} mm"]
        z += [f"Knick davor: {'–' if kv is None else f'{kv:8.2f} °'}", f"Knick danach:{'–' if kn is None else f'{kn:8.2f} °'}"]
        if seg_len(s) < self._kurz(): z.append('⚠ kurzes Segment')
        if i in zacken_finden(segs) or ((i+1) % n) in zacken_finden(segs): z.append('⚠ ZACKEN / Rückläufer – wird beim Glätten entfernt')
        T.insert('end', '\n'.join(z)); T.config(state='disabled')

    # ---------- Grafik ----------
    def w2s(self, p): return (p[0]*self.scale + self.ox, -p[1]*self.scale + self.oy)
    def s2w(self, x, y): return ((x - self.ox)/self.scale, -(y - self.oy)/self.scale)

    def einpassen(self):
        if not self.doc: return
        pts = [p for k in self.doc.konturen for s in k.orig for p in (s[1], s[2])]
        if self.doc.wp: pts += [(0, 0), (self.doc.wp[0], self.doc.wp[1])]
        if not pts: return
        x0 = min(p[0] for p in pts); x1 = max(p[0] for p in pts); y0 = min(p[1] for p in pts); y1 = max(p[1] for p in pts)
        W = max(self.cv.winfo_width(), 200); H = max(self.cv.winfo_height(), 200)
        self.scale = 0.92 * min(W/max(x1-x0, 1), H/max(y1-y0, 1))
        self.ox = W/2 - (x0+x1)/2*self.scale; self.oy = H/2 + (y0+y1)/2*self.scale
        self.zeichne()

    def _wheel(self, e): self._zoom(e, 1.2 if e.delta > 0 else 1/1.2)
    def _zoom(self, e, f):
        wx, wy = self.s2w(e.x, e.y); self.scale *= f
        self.ox = e.x - wx*self.scale; self.oy = e.y + wy*self.scale; self.zeichne()
    def _pan0(self, e): self._drag = (e.x, e.y)
    def _pan(self, e):
        if self._drag:
            self.ox += e.x - self._drag[0]; self.oy += e.y - self._drag[1]; self._drag = (e.x, e.y); self.zeichne()
    def _maus(self, e):
        x, y = self.s2w(e.x, e.y); self.lbl_maus.config(text=f'X {x:8.2f}   Y {y:8.2f}')

    # ---------- Mehrfachauswahl ----------
    def _selmode_hint(self):
        m = 'Rechteck' if self.v_selmode.get() == 'rechteck' else 'Lasso'
        self.status.config(text=f'Auswahl-Werkzeug: {m} – mit linker Maustaste in der Grafik ziehen '
                                '(Shift = hinzufügen, Strg = andere Form), Klick = einzelnes Segment, Esc = aufheben')

    def _b1_down(self, e):
        self._press = (e.x, e.y, e.state); self._bandpts = [(e.x, e.y)]; self._band = False

    def _form(self):
        lasso = self.v_selmode.get() == 'lasso'
        if self._press and self._press[2] & 0x0004: lasso = not lasso      # Strg = andere Form
        return 'lasso' if lasso else 'rechteck'

    def _b1_move(self, e):
        if not self._press: return
        x0, y0 = self._press[:2]
        if not self._band and math.hypot(e.x-x0, e.y-y0) < 5: return
        self._band = True
        self._bandpts.append((e.x, e.y)); self.cv.delete('band')
        if self._form() == 'rechteck':
            self.cv.create_rectangle(x0, y0, e.x, e.y, outline=FARBE['sel'], dash=(4, 3), width=1.5, tags='band')
        elif len(self._bandpts) > 1:
            self.cv.create_line(*[c for p in self._bandpts for c in p], x0, y0, fill=FARBE['sel'], dash=(4, 3), width=1.5, tags='band')

    def _b1_up(self, e):
        if not self._press: return
        x0, y0, st = self._press; form = self._form(); band = self._band
        self._press = None; self._band = False; self.cv.delete('band')
        add = bool(st & 0x0001)          # Shift = hinzufügen
        if band:
            if form == 'rechteck':
                xa, xb = sorted((x0, e.x)); ya, yb = sorted((y0, e.y))
                inside = lambda p: xa <= p[0] <= xb and ya <= p[1] <= yb
            else:
                poly = self._bandpts + [(x0, y0)]
                inside = lambda p: _pip(p, poly)
            self._region_select(inside, add=add)
            n = len(self.msel)
            self.status.config(text=f'{n} Segmente gewählt – Aktionen: glätten / → Linie / → Bogen, Esc = aufheben')
            return
        self._klick(e, add=bool(st & 0x0005))

    def _segs_von(self, k):
        return k.orig if self.v_ans.get() == 'original' else k.aktuell

    def _region_select(self, inside, add=True):
        if not self.doc: return
        if not add: self.msel.clear()
        for ki, k in enumerate(self.doc.konturen):
            for i, s in enumerate(self._segs_von(k)):
                mid = arc_pts(s, 1e9)[1] if s[0] == 'A' else ((s[1][0]+s[2][0])/2, (s[1][1]+s[2][1])/2)
                if inside(self.w2s(mid)): self.msel.add((ki, i))
        self._auswahl_info(); self.zeichne()

    def auswahl_leeren(self):
        self.msel.clear(); self._auswahl_info(); self.zeichne()

    def alles_waehlen(self):
        if not self.doc or not self.sel_k: return
        ki = self.doc.konturen.index(self.sel_k)
        self.msel |= {(ki, i) for i in range(len(self._segs_von(self.sel_k)))}
        self._auswahl_info(); self.zeichne()

    def _auswahl_info(self):
        if not self.msel:
            self._eig(); return
        segs = [self._segs_von(self.doc.konturen[ki])[i] for ki, i in self.msel if i < len(self._segs_von(self.doc.konturen[ki]))]
        ks = sorted({ki for ki, _ in self.msel})
        T = self.txt_eig; T.config(state='normal'); T.delete('1.0', 'end')
        T.insert('end', f"MEHRFACHAUSWAHL\n\nSegmente    : {len(segs)}\n  Linien    : {sum(s[0]=='L' for s in segs)}\n"
                        f"  Bögen     : {sum(s[0]=='A' for s in segs)}\nLänge ges.  : {sum(seg_len(s) for s in segs):.3f} mm\n"
                        f"kürzestes   : {min(seg_len(s) for s in segs):.3f} mm\nKonturen    : {len(ks)}\n"
                        + ''.join(f"   {self.doc.konturen[ki].name[:34]}\n" for ki in ks[:8]) +
                        "\nAktionen: Knopfleiste 'Auswahl' oder\nDoppelklick rechts in der Grafik.\nEsc = Auswahl aufheben")
        T.config(state='disabled')

    def _merke(self):
        self.undo.append([(k.neu if k.neu is None else list(k.neu)) for k in self.doc.konturen])
        self.undo = self.undo[-30:]

    def rueckgaengig(self):
        if not self.doc or not self.undo: 
            self.status.config(text='Nichts rückgängig zu machen'); return
        st = self.undo.pop()
        for k, n in zip(self.doc.konturen, st): k.neu = n
        for k in self.doc.konturen:
            if k.neu is not None: k.abw = abweichung(k.orig, k.neu)
        self.msel.clear(); self.sel_s = None; self._liste(); self._seg_liste(); self.zeichne()
        self.status.config(text='Rückgängig gemacht')

    def _laeufe(self):
        """Auswahl je Kontur in zusammenhängende Läufe [(ki, start, ende_inkl)] zerlegen (auf aktueller Geometrie)"""
        out = []
        for ki in sorted({ki for ki, _ in self.msel}):
            k = self.doc.konturen[ki]; n = len(k.aktuell)
            idx = sorted(i for kk, i in self.msel if kk == ki and i < n)
            if not idx: continue
            runs = []; a = b = idx[0]
            for i in idx[1:]:
                if i == b + 1: b = i
                else: runs.append([a, b]); a = b = i
            runs.append([a, b])
            # über den Startpunkt hinweg verbinden (geschlossene Kontur)
            if len(runs) > 1 and is_closed(k.aktuell) and runs[0][0] == 0 and runs[-1][1] == n-1:
                runs[0] = [runs[-1][0] - n, runs[0][1]]; runs.pop()
            out += [(ki, a, b) for a, b in runs]
        return out

    def _ersetze_laeufe(self, fn):
        if not self.doc or not self.msel:
            messagebox.showinfo('Auswahl', 'Zuerst Segmente wählen:\n Shift + Ziehen = Rechteck\n Strg + Ziehen = Lasso\n Shift/Strg + Klick = einzelne hinzufügen'); return
        if self.v_ans.get() == 'original':
            self.v_ans.set('beide')
        alle = self._laeufe(); self._merke(); geaendert = 0
        for ki in sorted({r[0] for r in alle}):
            k = self.doc.konturen[ki]; segs = list(k.aktuell); n = len(segs)
            laeufe = [[a, b] for kk, a, b in alle if kk == ki]
            wrap = [r for r in laeufe if r[0] < 0]
            if wrap:   # Kontur so drehen, dass der Lauf über den Startpunkt bei 0 beginnt
                rot = wrap[0][0] % n; segs = segs[rot:] + segs[:rot]
                laeufe = [[(a - rot) % n, (a - rot) % n + (b - a)] for a, b in laeufe]
            for a, b in sorted(laeufe, key=lambda r: -r[0]):
                neu = fn(segs[a:b+1])
                if neu:
                    segs = segs[:a] + neu + segs[b+1:]; geaendert += 1
            k.neu = segs; k.abw = abweichung(k.orig, k.neu)
        self.msel.clear(); self.sel_s = None; self._liste(); self._seg_liste(); self.zeichne()
        self.status.config(text=f'{geaendert} Bereich(e) geändert – Rückgängig mit Strg+Z')

    def auswahl_glaetten(self):
        mode = self.v_mode.get(); sig = self._num(self.v_sig, 0.08); tol = max(0.005, self._num(self.v_tol, 0.05))
        eck = self._num(self.v_eck, 40); lang = self._num(self.v_lang, 15)
        def fn(teil):
            if len(teil) < 2: return None
            neu = glaetten(teil, mode, sig, tol, eck, lang)
            # Endpunkte exakt halten
            if neu and math.dist(neu[0][1], teil[0][1]) < 1e-3 and math.dist(neu[-1][2], teil[-1][2]) < 1e-3:
                return neu
            return None
        self._ersetze_laeufe(fn)

    def auswahl_ersetzen(self, art):
        def fn(teil):
            p0 = teil[0][1]; p1 = teil[-1][2]
            if art == 'L' or len(teil) == 1 and teil[0][0] == 'L' and art == 'L':
                return [('L', p0, p1)]
            pts = flatten(teil, 0.2); L = [0]
            for a, b in zip(pts[:-1], pts[1:]): L.append(L[-1] + math.dist(a, b))
            half = L[-1] / 2; j = min(range(len(L)), key=lambda i: abs(L[i]-half))
            s = _arc3(p0, pts[j], p1)
            return [s] if s and s[4] < 1e5 else [('L', p0, p1)]
        self._ersetze_laeufe(fn)

    def auswahl_konturen_glaetten(self):
        if not self.msel: return
        ks = {ki for ki, _ in self.msel}
        alt = self.v_nursel.get()
        self._merke()
        mode = self.v_mode.get(); sig = self._num(self.v_sig, 0.08); tol = max(0.005, self._num(self.v_tol, 0.05))
        for ki in ks:
            k = self.doc.konturen[ki]
            k.neu = glaetten(k.orig, mode, sig, tol, self._num(self.v_eck, 40), self._num(self.v_lang, 15)); k.abw = abweichung(k.orig, k.neu)
        self.msel.clear(); self._liste(); self._seg_liste(); self.zeichne()

    def _klick(self, e, add=False):
        if not self.doc: return
        p = self.s2w(e.x, e.y); lim = 8 / self.scale; best = None
        orig = self.v_ans.get() == 'original'
        for k in self.doc.konturen:
            segs = k.orig if orig else k.aktuell
            for i, s in enumerate(segs):
                d = dist_seg(p, s)
                if d < lim and (best is None or d < best[0]): best = (d, k, i)
        if not best:
            if not add and self.msel: self.auswahl_leeren()
            return
        _, k, i = best
        if add:
            key = (self.doc.konturen.index(k), i)
            self.msel.symmetric_difference_update({key}); self._auswahl_info(); self.zeichne(); return
        if self.msel: self.msel.clear()
        if k is not self.sel_k:
            self.sel_k = k; self.tk_list.selection_set(str(self.doc.konturen.index(k))); self._seg_liste()
        self.sel_s = i; self.tk_seg.selection_set(str(i)); self.tk_seg.see(str(i)); self._eig(); self.zeichne()

    def zeichne(self):
        cv = self.cv; cv.delete('all')
        if not self.doc:
            cv.create_text(cv.winfo_width()/2, cv.winfo_height()/2, text='Datei öffnen (Strg+O)', fill=FARBE['orig'], font=('Segoe UI', 14))
            return
        if self.doc.wp:
            a = self.w2s((0, 0)); b = self.w2s((self.doc.wp[0], self.doc.wp[1]))
            cv.create_rectangle(a[0], b[1], b[0], a[1], fill=FARBE['ws'], outline=FARBE['wsrand'])
        ans = self.v_ans.get(); kurz = self._kurz(); step = max(0.05, 2/self.scale)
        def draw(segs, mode, sel, ki=-1):
            for i, s in enumerate(segs):
                if s[0] == 'L': pts = [s[1], s[2]]
                else: pts = arc_pts(s, step)
                xy = [c for p in pts for c in self.w2s(p)]
                if mode == 'orig':
                    col = FARBE['orig']; w = 3 if ans == 'beide' else 1.5
                else:
                    col = FARBE['linie'] if s[0] == 'L' else FARBE['bogen']; w = 1.5
                    if seg_len(s) < kurz: col = FARBE['kurz']
                if sel and i == self.sel_s and (mode == 'neu' or ans == 'original'):
                    col = FARBE['sel']; w = 4
                if (mode == 'neu' or ans == 'original') and (ki, i) in self.msel:
                    col = FARBE['sel']; w = 3.5
                cv.create_line(*xy, fill=col, width=w)
            if mode != 'orig' or ans == 'original':
                if self.v_pkt.get() and self.scale > 0.6:
                    r = 2
                    for s in segs:
                        x, y = self.w2s(s[1]); cv.create_oval(x-r, y-r, x+r, y+r, fill=FARBE['punkt'], outline='')
                if self.v_kn.get():
                    cl = is_closed(segs)
                    for i in range(0 if cl else 1, len(segs)):
                        if knick_grad(segs[i-1], segs[i]) > 5:
                            x, y = self.w2s(segs[i][1]); cv.create_oval(x-4, y-4, x+4, y+4, outline=FARBE['knick'], width=2)
        zk = []
        for k in self.doc.konturen:
            sg = k.orig if ans == 'original' else k.aktuell
            zk += [sg[i][1] for i in zacken_finden(sg)]
        for ki, k in enumerate(self.doc.konturen):
            sel = k is self.sel_k
            if ans in ('original', 'beide') and (ans == 'original' or k.neu is not None):
                draw(k.orig, 'orig' if ans == 'beide' else 'neu', sel and ans == 'original', ki if ans == 'original' else -1)
            if ans in ('neu', 'beide'):
                draw(k.aktuell, 'neu', sel, ki)
        for p in zk:
            x, y = self.w2s(p)
            cv.create_oval(x-9, y-9, x+9, y+9, outline=FARBE['kurz'], width=2)
            cv.create_line(x-6, y-6, x+6, y+6, fill=FARBE['kurz'], width=2); cv.create_line(x-6, y+6, x+6, y-6, fill=FARBE['kurz'], width=2)
        if self.sel_k:  # Startpunkt + Richtung der gewählten Kontur
            segs = self._segs_anzeige()
            if segs:
                x, y = self.w2s(segs[0][1]); t = tan_start(segs[0])
                cv.create_oval(x-6, y-6, x+6, y+6, outline=FARBE['akzent'], width=2)
                cv.create_line(x, y, x+t[0]*25, y-t[1]*25, fill=FARBE['akzent'], width=2, arrow='last')

    # ---------- Hilfe ----------
    def hilfe(self):
        w = tk.Toplevel(self.m); w.title('Anleitung – Geometrie Glätten'); w.geometry('820x700'); w.configure(bg=FARBE['bg'])
        t = tk.Text(w, bg=FARBE['panel'], fg=FARBE['text'], font=('Consolas', 10), wrap='word', padx=12, pady=10)
        sb = ttk.Scrollbar(w, command=t.yview); t.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y'); t.pack(fill='both', expand=True)
        t.insert('end', HILFE); t.config(state='disabled')
        w.bind('<Escape>', lambda e: w.destroy())


def oeffne_fenster(parent=None, pfad=None):
    """Zum Einbau in andere Tools: öffnet das Glätten-Fenster als Toplevel."""
    top = tk.Toplevel(parent) if parent is not None else tk.Tk()
    app = GlaettenApp(top, pfad, eingebettet=parent is not None)
    return app

def main():
    root = tk.Tk()
    GlaettenApp(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()

if __name__ == '__main__':
    main()
