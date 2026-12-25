"""Read downloaded files into data frames."""

import re
import warnings
from importlib.util import find_spec

import pandas as pd
import pyarrow.parquet as pq

from ._registry import InspercidadosError, quoted
from ._select import detect_file_type


def _text(sep, compression=None):
    def read(path):
        with warnings.catch_warnings():
            # pandas only warns when it drops values from rows longer than the header.
            warnings.simplefilter("error", pd.errors.ParserWarning)
            return pd.read_csv(
                path,
                sep=sep,
                compression=compression,
                # Like readr, only empty cells and NA are missing.
                keep_default_na=False,
                na_values=["", "NA"],
                low_memory=False,
                # Otherwise rows that end in a delimiter shift every column.
                index_col=False,
            )

    return read


def _parquet(path):
    # pandas.read_parquet() turns dates into Python objects without `.dt`.
    return pq.read_table(path).to_pandas(date_as_object=False)


def _excel(path, sheet=0):
    # Like readxl, only empty cells are missing, and text cells stay text. Without
    # dtype=object, pandas turns the text "01" into the number 1.
    table = pd.read_excel(
        path, sheet_name=sheet, keep_default_na=False, na_values=[""], dtype=object
    )
    return table.infer_objects()


def _spatial(path):
    import geopandas

    return geopandas.read_file(path)


# File type -> (package it needs beyond the core ones, function that reads a path).
_READERS = {
    "csv": (None, _text(",")),
    "tab": (None, _text("\t")),
    "csv_gz": (None, _text(",", "gzip")),
    "tab_gz": (None, _text("\t", "gzip")),
    "parquet": (None, _parquet),
    "geojson": ("geopandas", _spatial),
    "gpkg": ("geopandas", _spatial),
    "xlsx": ("openpyxl", _excel),
}


def reader_for(filename):
    """Function that reads `filename`, once the package it needs is installed."""
    file_type = detect_file_type(filename)
    if file_type == "rds":
        raise InspercidadosError(f"Python cannot read .rds files: {quoted(filename)}.")
    if file_type not in _READERS:
        raise InspercidadosError(
            f"Unsupported file type {quoted(file_type)} for {quoted(filename)}.\n"
            f"Supported types: {quoted(_READERS)}."
        )
    package, read = _READERS[file_type]
    if package and not find_spec(package):
        raise ImportError(
            f"Reading {quoted(filename)} needs {package}.\n"
            f"Install it with: pip install {package}"
        )
    return read


def read_docs(path, target):
    """Read the sheet of a documentation workbook that describes `target`.

    Workbooks hold one "Dic. <table>" sheet per data file, named after the part
    of the file name after "__". Without that sheet, the first one is read.
    """
    stem = re.sub(r"\.gz\Z", "", target)
    stem = re.sub(r"\.[A-Za-z0-9]+\Z", "", stem).rpartition("__")[2]
    with pd.ExcelFile(path) as book:
        sheet = f"Dic. {stem}"
        return _excel(book, sheet if sheet in book.sheet_names else 0)
