# Geometrie Glätten (JB)

Konturen aus vielen kleinen Linien (z. B. Schriften, die Xilog Maestro in lauter Mini-Geraden
zerlegt) in wenige saubere Bögen und Geraden umwandeln – damit Maestro beim Ausräumen /
positiven Fräsen nicht an der Datenmenge abbricht.

Liest **.pgmx / .xcs / .dxf**, speichert **.pgmx / .xcs / .dxf**.

Es gibt zwei Varianten mit demselben Rechenkern:

| | iPhone / iPad / Browser | Windows |
|---|---|---|
| Ordner | `web/` | `desktop/` |
| Start | GitHub-Pages-Link in Safari öffnen | `Geometrie_Glaetten.exe` |
| Installation | Safari → Teilen → **Zum Home-Bildschirm** | `build_Geometrie_Glaetten.bat` oder fertige exe aus *Releases* |

## iPhone-App (optimiert für iPhone 13 Pro)

1. Den Link der GitHub-Pages-Seite in **Safari** öffnen
   (`https://apppapajb-png.github.io/geometrie-glaetten/`).
2. **Teilen → Zum Home-Bildschirm**. „Glätten“ startet danach im Vollbild wie eine App.
3. Beim ersten Start werden die Rechen-Bibliotheken geladen (Python, numpy, scipy, ca. 75 MB,
   einmalig, am besten im WLAN). Danach funktioniert die App auch **offline**.
4. Datei öffnen (aus *Dateien*, iCloud, AirDrop …) → **🪵 Für Holz** → prüfen →
   Speichern → **In Dateien sichern** oder per AirDrop an den PC.

Alle Dateien bleiben auf dem Gerät – es wird nichts hochgeladen.

**Bedienung:** 1 Finger = verschieben, 2 Finger = zoomen, Tippen = Segment wählen
(Eigenschaften im Tab *Segment*), Doppeltippen = einpassen. Das untere Panel lässt sich am
Griff einklappen oder größer ziehen. Auf dem iPad/Desktop sitzt das Panel rechts.

**Funktionen:** Variante A (Linien + Bögen) / B (Polylinie), Glättung, Toleranz, Eckwinkel,
„Gerade ab“, nur gewählte Kontur, Rückgängig (30 Schritte), Zurücksetzen, Konturen an/aus,
Segmenttabelle mit Länge/Radius/Knick, Zacken-/Knick-/Kurz-Markierung, Ansicht
Original/Neu/Beide, Hintergrund Auto/Weiß/Hell/Dunkel/Schwarz.
Die Rechteck-/Lasso-Teilauswahl (→ Linie / → Bogen) gibt es nur in der Windows-Version.

### Technik

Die Oberfläche ist HTML/JS (`web/index.html`, `web/app.js`). Gerechnet wird mit dem
**unveränderten Python-Kern** aus `desktop/Geometrie_Glaetten.py`, der per
[Pyodide](https://pyodide.org) (Python als WebAssembly) in einem Web Worker läuft
(`web/worker.js`, `web/bruecke.py`). Dadurch liefern iPhone- und Windows-Version exakt
dieselben Ergebnisse. `web/sw.js` sorgt für den Offline-Betrieb.

**Veröffentlichung:** *Settings → Pages → Deploy from a branch → `main` / `(root)`*.
Die `index.html` im Hauptordner leitet zur App in `web/` weiter. Alternativ Quelle
„GitHub Actions“ wählen und den Workflow `pages.yml` per Hand starten.
Bei jedem Push prüft `test.yml` den Rechenkern.

Lokal ausprobieren:

```bash
mkdir -p _site && cp -r web/. _site/ && cp desktop/Geometrie_Glaetten.py _site/
python3 -m http.server 8000 --directory _site
```

## Windows-Version

`desktop/build_Geometrie_Glaetten.bat` doppelklicken – installiert numpy, scipy, pyinstaller
und baut `dist\Geometrie_Glaetten.exe` (Details in `desktop/LIESMICH.txt`).

Ohne eigenen Build: Tag `v…` pushen (oder *Actions → Windows-exe bauen → Run workflow*);
GitHub baut die exe und hängt sie an das Release bzw. den Workflow-Lauf.

## Test

```bash
pip install numpy scipy
python tests/test_bruecke.py
```
