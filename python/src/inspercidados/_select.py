"""Choose which file of a deposit to download."""

import operator
import re
import warnings
from importlib.util import find_spec

from ._registry import InspercidadosError, as_list, quoted

_FILE_TYPES = {
    "rds": "rds",
    "csv": "csv",
    "tab": "tab",
    "tsv": "tab",
    "parquet": "parquet",
    "pq": "parquet",
    "gpkg": "gpkg",
    "geojson": "geojson",
    "json": "geojson",
    "xlsx": "xlsx",
}

_DATA_EXTS = {
    "rds",
    "csv",
    "tab",
    "tsv",
    "parquet",
    "pq",
    "gpkg",
    "geojson",
    "xlsx",
    "xls",
}


def _file_ext(name):
    found = re.search(r"\.([A-Za-z0-9]+)\Z", name)
    return found[1].lower() if found else ""


def effective_ext(name):
    """Extension in lower case, looking through a trailing .gz."""
    return _file_ext(re.sub(r"\.gz\Z", "", name, flags=re.IGNORECASE))


def detect_file_type(name):
    ext = effective_ext(name)
    if _file_ext(name) == "gz":
        return f"{_FILE_TYPES[ext]}_gz" if ext in ("csv", "tab", "tsv") else "gz"
    return _FILE_TYPES.get(ext, "unknown")


def format_priority(is_spatial=False):
    """Preferred formats in order, without those that cannot be read.

    R prefers RDS over Parquet, but Python has no RDS reader.
    """
    spatial = ["gpkg", "geojson"] if find_spec("geopandas") else []
    if is_spatial:
        return [*spatial, "parquet", "tab", "csv", "xlsx"]
    return ["parquet", "tab", "csv", *spatial, "xlsx"]


def compile_pattern(pattern, name, flags=0):
    if not isinstance(pattern, str):
        raise TypeError(f"`{name}` must be a single string or None.")
    try:
        return re.compile(pattern, flags)
    except re.error as error:
        raise ValueError(f"`{name}` must be a valid regular expression.") from error


def check_year(year):
    """`year` as text, or None."""
    if year is None:
        return None
    try:
        if isinstance(year, bool) or year == "":
            raise TypeError
        # pandas turns integer columns with missing values into floats.
        if isinstance(year, float) and year.is_integer():
            year = int(year)
        # index() accepts int and NumPy integers.
        year = year if isinstance(year, str) else str(operator.index(year))
    except TypeError:
        raise TypeError("`year` must be a single year or None.") from None
    # File names are searched for the year, and "20" would match all of them.
    if not re.fullmatch(r"\d{4}", year):
        raise ValueError(f"`year` must have four digits, not {quoted(year)}.")
    return year


def select_dv_file(
    file_names,
    year=None,
    filename=None,
    file_pattern=None,
    prefer=None,
    strict=False,
):
    """Pick one file. The first format in `prefer` with a match wins.

    When several files tie, `strict` raises instead of warning and taking the
    first one.
    """
    year = check_year(year)
    if file_pattern == "":
        raise ValueError("`file_pattern` must be a single non-empty string or None.")
    if file_pattern is not None:
        file_pattern = compile_pattern(file_pattern, "file_pattern")
    if filename is not None:
        if not isinstance(filename, str):
            raise TypeError("`filename` must be a single non-empty string or None.")
        if not filename:
            raise ValueError("`filename` must be a single non-empty string or None.")
        if filename not in file_names:
            raise InspercidadosError(
                f"File {quoted(filename)} not found in this deposit.\n"
                f"Available files: {quoted(file_names)}"
            )
        return filename

    data = [name for name in file_names if effective_ext(name) in _DATA_EXTS]
    if not data:
        raise InspercidadosError(
            f"No data files found in this deposit.\nAll files: {quoted(file_names)}"
        )

    # Documentation workbooks share the deposit with the data and must never
    # be returned as the dataset itself.
    docs = re.compile(r"documenta|metadados|readme|metodologia", re.IGNORECASE)
    candidates = [name for name in data if not docs.match(name.rpartition("/")[2])]
    if not candidates:
        raise InspercidadosError(
            "This deposit contains only documentation files, no data.\n"
            f"Files present: {quoted(data)}\n"
            "Pass `filename` to download one of them anyway."
        )

    if file_pattern is not None:
        matched = [name for name in candidates if file_pattern.search(name)]
        if not matched:
            raise InspercidadosError(
                f"No files matched pattern {quoted(file_pattern.pattern)}.\n"
                f"Available data files: {quoted(candidates)}"
            )
        candidates = matched

    if year is not None:
        matched = [name for name in candidates if year in name]
        if not matched:
            raise InspercidadosError(
                f"No files matched `year` {quoted(year)}.\n"
                f"Available data files: {quoted(candidates)}"
            )
        candidates = matched

    if len(candidates) == 1:
        return candidates[0]

    for ext in format_priority() if prefer is None else as_list(prefer):
        hits = [name for name in candidates if effective_ext(name) == ext]
        if len(hits) > 1:
            if strict:
                raise InspercidadosError(
                    "Multiple files remain after applying the dataset selectors.\n"
                    "Use `year`, `resource`, or `format` to be more specific.\n"
                    f"Matched files: {quoted(hits)}"
                )
            warnings.warn(
                f"Multiple {quoted(ext)} files found; using {quoted(hits[0])}.\n"
                "Use `filename`, `year`, or `file_pattern` to be specific.\n"
                f"Matched files: {quoted(hits)}",
                stacklevel=3,
            )
        if hits:
            return hits[0]

    if strict:
        raise InspercidadosError(
            "No file matched the requested or readable formats.\n"
            f"Available files: {quoted(candidates)}"
        )
    warnings.warn(
        f"No file matched the preferred formats; using {quoted(candidates[0])}.\n"
        f"Available files: {quoted(candidates)}",
        stacklevel=3,
    )
    return candidates[0]
