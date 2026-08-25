"""Pytest-Konfiguration: Projektwurzel auf den Importpfad, gemeinsame Fixtures.

Alle Tests arbeiten ausschließlich gegen ``tests/testdaten.csv``. Diese Datei ist
klein, handgeschrieben und unveränderlich; ihr Sollergebnis ist in
``tests/testdaten_README.md`` dokumentiert. Ein Test gegen einen großen, echten
Datensatz würde eine Test-Lücke nicht erkennen, sobald sich die Datei ändert.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

TESTDATEN = PROJECT_ROOT / "tests" / "testdaten.csv"


@pytest.fixture(scope="session")
def testdaten_pfad() -> Path:
    """Die einzige Datengrundlage der Testsuite."""
    assert TESTDATEN.is_file(), f"Referenzdatei fehlt: {TESTDATEN}"
    return TESTDATEN


@pytest.fixture()
def ingest(testdaten_pfad):
    """Eingelesenes Log im Standardmodus (Duplikate entfernt)."""
    from src.ingest import load_event_log

    return load_event_log(testdaten_pfad)


@pytest.fixture()
def ingest_mit_duplikaten(testdaten_pfad):
    """Eingelesenes Log mit beibehaltenen Duplikatzeilen."""
    from src.ingest import load_event_log

    return load_event_log(testdaten_pfad, keep_duplicates=True)
