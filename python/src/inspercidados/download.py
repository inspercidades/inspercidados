"""Download datasets into data frames."""

import logging
import re
import warnings
from importlib.util import find_spec

from ._readers import read_docs, reader_for
from ._registry import InspercidadosError, as_list, quoted
from ._release import read_release_file, release_label
from ._resolve import registry_entry, resolve_dataset, resolve_resource_name
from ._select import effective_ext, format_priority, select_dv_file

_log = logging.getLogger("inspercidados")


def get_dataset(dataset, *, resource=None, year=None, format=None, docs=False):
    """Download a dataset into a data frame.

    Parameters
    ----------
    dataset : str
        A registered alias. See :func:`list_datasets`.
    resource : str, optional
        Name of a resource in the dataset. The default resource is used when
        omitted. See :func:`list_resources`.
    year : int or str, optional
        Year to download, for resources split into annual files.
    format : str, optional
        File format, such as "parquet", "gpkg", or "xlsx". When omitted, spatial
        resources prefer GeoPackage and the others prefer Parquet.
    docs : bool
        True also returns the documentation.

    Returns
    -------
    pandas.DataFrame or geopandas.GeoDataFrame
        Spatial files need geopandas, and Excel files need openpyxl. The
        geometry column of a GeoDataFrame is always called "geometry". The DOI
        is in ``.attrs["doi"]``, and the GitHub release that served the file, if
        any, in ``.attrs["release"]``.

        With ``docs=True``, a dict with the elements "data" and "docs".

    Examples
    --------
    >>> get_dataset("mortalidade_sp", resource="recorte_2019")  # doctest: +SKIP
    """
    entry = registry_entry(dataset)
    if entry is None:
        raise InspercidadosError(
            "get_dataset() requires a registered dataset alias.\n"
            "Run list_datasets() to see available aliases."
        )
    doi = resolve_dataset(dataset)
    resource = resolve_resource_name(entry, dataset, resource)
    definition = entry["resources"][resource]
    if format is not None and not isinstance(format, str):
        raise TypeError("`format` must be a single string or None.")

    release = definition.get("release")
    if release is None:
        raise InspercidadosError(
            f"Resource {quoted(resource)} is on Insper Dataverse, which this "
            "version cannot download from yet."
        )
    if definition.get("is_spatial") and format is None and not find_spec("geopandas"):
        warnings.warn(
            f"Dataset {quoted(dataset)} contains spatial data.\n"
            "Install geopandas to read it as a GeoDataFrame.\n"
            "Falling back to a non-spatial format.",
            stacklevel=2,
        )
    return _read_resource(definition, resource, doi, release, year, format, docs)


def _read_resource(definition, resource, doi, release, year, format, docs):
    """Read one resource from a GitHub release."""
    all_names = as_list(release["files"])
    names = [x for x in all_names if re.search(definition["file_pattern"], x)]
    if not names:
        raise InspercidadosError(
            f"No files in {quoted(doi)} matched resource {quoted(resource)}.\n"
            "The deposit may have been restructured; please report this.\n"
            f"Files present: {quoted(all_names)}"
        )

    if format is not None:
        format = format.lower()
        # A backup copy may lack some of the deposited formats.
        present = {effective_ext(name) for name in names}
        formats = [x for x in as_list(definition["formats"]) if x in present]
        if format not in formats:
            raise InspercidadosError(
                f"Format {quoted(format)} is not available for resource "
                f"{quoted(resource)}.\nAvailable formats: {quoted(formats)}"
            )
        names = [name for name in names if effective_ext(name) == format]

    spatial = definition.get("is_spatial") is True
    prefer = [format] if format else format_priority(spatial)
    target = select_dv_file(names, year=year, prefer=prefer, strict=True)

    # Find every reader before the first download, so a missing package fails early.
    read = reader_for(target)
    workbook = _find_workbook(all_names, definition) if docs else None
    if workbook:
        reader_for(workbook)

    _log.info("Downloading %s from GitHub release %s", target, release["tag"])
    data = read_release_file(release, target, read)
    data.attrs = {"doi": doi, "release": release_label(release)}
    if not docs:
        return data

    if workbook is None:
        warnings.warn(
            f"Release {quoted(release['tag'])} has no documentation workbook.",
            stacklevel=3,
        )
        return {"data": data, "docs": None}
    _log.info("Loading documentation from %s", workbook)
    table = read_release_file(release, workbook, lambda path: read_docs(path, target))
    return {"data": data, "docs": table}


def _find_workbook(names, definition):
    pattern = definition.get("documentation_pattern") or "(?i)^documenta"
    books = [x for x in names if effective_ext(x) in ("xlsx", "xls")]
    return next((x for x in books if re.search(pattern, x)), None)
