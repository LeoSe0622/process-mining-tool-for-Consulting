@echo off
REM ============================================================
REM  Doppelklick-Start fuer das process-mining-tool
REM
REM  Was hier passiert:
REM  1) Ins Projektverzeichnis wechseln (funktioniert egal von wo
REM     aus die .bat gestartet wird - wichtig beim Doppelklick).
REM  2) .venv einrichten, aber nur beim allerersten Mal.
REM  3) Das Tool ausfuehren. Ziehst du eine CSV per Drag&Drop auf
REM     dieses .bat-Symbol, wird genau diese Datei analysiert.
REM     Ohne Drag&Drop: die mitgelieferten Testdaten.
REM  4) Report und beide Bilder automatisch oeffnen - kein
REM     manuelles Suchen im Explorer noetig.
REM ============================================================

setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Ersteinrichtung: virtuelle Umgebung wird angelegt ...
    python -m venv .venv
    if errorlevel 1 (
        echo FEHLER: Python wurde nicht gefunden. Ist Python installiert und im PATH?
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    echo Einrichtung abgeschlossen.
    echo.
)

set "INPUT=%~1"
if "%INPUT%"=="" set "INPUT=tests\testdaten.csv"

echo Analysiere: %INPUT%
echo.
".venv\Scripts\python.exe" -m src.webapp

if errorlevel 1 (
    echo.
    echo Es ist ein Fehler aufgetreten - siehe Meldung oben.
    pause
    exit /b 1
)

echo.
echo Oeffne Ergebnisse ...
start "" "output\report.txt"
if exist "output\prozesslandkarte.svg" start "" "output\prozesslandkarte.svg"
if exist "output\varianten_vergleich.svg" start "" "output\varianten_vergleich.svg"

echo.
echo Fertig. Dieses Fenster kann geschlossen werden.
pause