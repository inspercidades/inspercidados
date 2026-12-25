import re

import pytest

from inspercidados import InspercidadosError, _select
from inspercidados._select import (
    detect_file_type,
    effective_ext,
    format_priority,
    select_dv_file,
)

FILES = ["Documentacao.xlsx", "pemob_2022.tab", "pemob_2023.tab", "pemob_2023.xlsx"]


@pytest.mark.parametrize(
    ("name", "ext", "file_type"),
    [
        ("a.parquet", "parquet", "parquet"),
        ("a.pq", "pq", "parquet"),
        ("a.TSV", "tsv", "tab"),
        ("a.json", "json", "geojson"),
        ("a.csv.gz", "csv", "csv_gz"),
        ("a.tab.GZ", "tab", "tab_gz"),
        ("a.tsv.gz", "tsv", "tab_gz"),
        ("a.txt.gz", "txt", "gz"),
        ("b.RDS", "rds", "rds"),
        ("README.txt", "txt", "unknown"),
        ("README", "", "unknown"),
        # Differs from R: openpyxl cannot read .xls.
        ("a.xls", "xls", "unknown"),
    ],
)
def test_file_types(name, ext, file_type):
    assert effective_ext(name) == ext
    assert detect_file_type(name) == file_type


def test_default_formats(monkeypatch):
    # Differs from R, which prefers RDS over Parquet.
    monkeypatch.setattr(_select, "find_spec", lambda name: object())
    text = ["parquet", "tab", "csv"]
    assert format_priority(True) == ["gpkg", "geojson", *text, "xlsx"]
    assert format_priority(False) == [*text, "gpkg", "geojson", "xlsx"]

    # Without geopandas, spatial formats are skipped.
    monkeypatch.setattr(_select, "find_spec", lambda name: None)
    assert format_priority(True) == format_priority(False) == [*text, "xlsx"]


def test_default_formats_choose_the_file():
    # The formats of embarques_mensais, linhas_motiva, and estacoes_motiva.
    assert select_dv_file(["a.rds", "a.xlsx", "a.tab"], strict=True) == "a.tab"
    # An empty list means no preference, as in R.
    with pytest.warns(UserWarning, match="No file matched the preferred"):
        assert select_dv_file(["a.xlsx", "a.tab"], prefer=[]) == "a.xlsx"


def test_only_leading_words_mark_documentation():
    files = ["Metodologia.csv", "dados_metodologia.csv"]
    assert select_dv_file(files) == "dados_metodologia.csv"


@pytest.mark.parametrize("year", [2023, 2023.0, "2023"])
def test_one_format_and_one_year(year):
    assert select_dv_file(FILES, year=year, prefer="xlsx") == "pemob_2023.xlsx"


def test_warnings_and_errors_name_the_files():
    with pytest.warns(UserWarning, match='using "pemob_2022.tab"'):
        select_dv_file(FILES, prefer=["tab"])
    with pytest.raises(InspercidadosError, match="Multiple files remain"):
        select_dv_file(FILES, prefer=["tab"], strict=True)
    with pytest.raises(InspercidadosError, match="only documentation"):
        select_dv_file(["Documentacao.xlsx"])
    with pytest.raises(InspercidadosError, match='"notes.pdf"'):
        select_dv_file(["notes.pdf"])


@pytest.mark.parametrize(
    "selector",
    [
        {"filename": ["a.csv", "b.csv"]},
        {"filename": ""},
        {"file_pattern": 1},
        {"file_pattern": ""},
        {"file_pattern": "["},
        {"year": [2022, 2023]},
        {"year": True},
        {"year": 2023.5},
        {"year": ""},
    ],
    ids=str,
)
def test_malformed_selectors(selector):
    with pytest.raises((TypeError, ValueError), match=re.escape(next(iter(selector)))):
        select_dv_file(FILES, **selector)
