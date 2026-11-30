@echo off
chcp 65001 >nul
title Geometrie Glaetten - exe bauen
cd /d "%~dp0"

echo ============================================================
echo   Geometrie Glaetten  -  exe bauen   (JB)
echo ============================================================
echo.

if not exist "Geometrie_Glaetten.py" (
    echo FEHLER: Geometrie_Glaetten.py liegt nicht in diesem Ordner:
    echo   %CD%
    echo Bitte Geometrie_Glaetten.py und diese .bat in denselben Ordner legen.
    pause
    exit /b 1
)

rem --- Python waehlen: bevorzugt eine fertige Version (3.13 / 3.12 / 3.14) ---
set "PY="
for %%V in (3.13 3.12 3.14 3.11) do (
    if not defined PY (
        py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
    )
)
if not defined PY (
    where py >nul 2>nul && set "PY=py -3"
)
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo FEHLER: Python wurde nicht gefunden. Bitte Python 3.13 von python.org installieren.
    pause
    exit /b 1
)
echo Verwende: %PY%
%PY% --version
echo.

echo [1/2] Pakete installieren ...
%PY% -m pip install --upgrade numpy scipy pyinstaller
if errorlevel 1 (
    echo.
    echo FEHLER beim Installieren der Pakete.
    echo Tipp: Bei einer Vorab-Version von Python fehlen oft fertige Pakete.
    echo Dann Python 3.13 von python.org installieren und diese Datei erneut starten.
    pause
    exit /b 1
)
echo.

echo [2/2] exe bauen (dauert 1-3 Minuten) ...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name Geometrie_Glaetten ^
    Geometrie_Glaetten.py
if errorlevel 1 (
    echo.
    echo Erster Versuch fehlgeschlagen - neuer Versuch mit vollstaendig eingebundenem scipy ...
    %PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
        --name Geometrie_Glaetten ^
        --collect-all scipy ^
        Geometrie_Glaetten.py
    if errorlevel 1 (
        echo FEHLER beim Bauen der exe.
        pause
        exit /b 1
    )
)

echo.
echo ============================================================
echo   Fertig:  dist\Geometrie_Glaetten.exe
echo.
echo   HINWEIS: Sollte die exe beim Start einen Fehler zu "scipy"
echo   melden, diese .bat einfach noch einmal starten - beim zweiten
echo   Durchlauf wird scipy vollstaendig mit eingebunden.
echo ============================================================
explorer dist
pause
