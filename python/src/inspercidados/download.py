"""Download datasets into data frames."""

import logging
import re
import warnings
from functools import partial
from importlib.util import find_spec

from ._dataverse import list_files, read_file, read_metadata, with_backup
from ._readers import read_docs, reader_for
from ._registry import InspercidadosError, as_list, quoted
from ._release import read_release_file, release_label
from ._resolve import find_resource, resolve_dataset
from ._select import (
    check_year,
    detect_file_type,
    effective_ext,
    format_priority,
    select_dv_file,
)

_log = logging.getLogger("inspercidados")


def get_dataset(dataset, *, resource=None, year=None, format=None, docs=False):
    """Download a dataset into a data frame.

    When Insper Dataverse is offline, datasets with a backup copy on GitHub are
    read from it, with a warning.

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
        geometry column of a GeoDataFrame is always called "geometry". The parquet
        file of a spatial resource gives a plain data frame, with the geometry as
        WKB bytes. The DOI
        is in ``.attrs["doi"]``, and the GitHub release that served the file, if
        any, in ``.attrs["release"]``.

        With ``docs=True``, a dict with the elements "data" and "docs". The
        documentation is the dictionary workbook as a data frame, or a dict with
        the Dataverse metadata when the dataset has no workbook. A dataset read
        from GitHub without a workbook has None.

    Examples
    --------
    >>> get_dataset("pemob_anual", year=2023)  # doctest: +SKIP
    >>> get_dataset("qualidade_ar_mare", resource="pontos")  # doctest: +SKIP
    """
    doi, resource, definition = find_resource("get_dataset", dataset, resource)
    # Checked before any request, so an outage does not hide a mistake.
    year = check_year(year)
    if format is not None:
        if not isinstance(format, str):
            raise TypeError("`format` must be a single string or None.")
        format = format.lower()
        formats = as_list(definition["formats"])
        if format not in formats:
            raise _unavailable(format, resource, formats)
        if format == "rds":
            others = [x for x in formats if x != "rds"]
            raise InspercidadosError(
                f"Python cannot read .rds files.\nAvailable formats: {quoted(others)}"
            )

    if definition.get("is_spatial") and format is None and not find_spec("geopandas"):
        warnings.warn(
            f"Dataset {quoted(dataset)} contains spatial data.\n"
            "Install geopandas to read it as a GeoDataFrame.\n"
            "Looking for a non-spatial format instead.",
            stacklevel=2,
        )
    read = partial(
        _read_resource,
        definition,
        resource,
        doi,
        year=year,
        format=format,
        docs=docs,
    )
    return with_backup(read, definition, doi)


def get_dataverse(x, *, filename=None, file_pattern=None, year=None, files=False):
    """Download a file from any deposit on Insper Dataverse.

    :func:`get_dataset` is the better choice for registered datasets, because it
    knows which file to pick. This function lists the deposit and applies the same
    format preference to whatever it finds.

    Parameters
    ----------
    x : str
        A DOI ("10.60873/FK2/AOLEOI"), a DOI URL, a Dataverse page URL that contains
        ``persistentId=doi:...``, or a registered alias.
    filename : str, optional
        Name of the file to download.
    file_pattern : str, optional
        Regular expression that the file name must match.
    year : int or str, optional
        Year that the file name must contain.
    files : bool
        True returns the names of the files and downloads nothing. A name used in
        more than one folder comes with its folder.

    Returns
    -------
    pandas.DataFrame, geopandas.GeoDataFrame, or list of str
        The DOI is in ``.attrs["doi"]``.

    Examples
    --------
    >>> get_dataverse("10.60873/FK2/YWXLQS", files=True)  # doctest: +SKIP
    """
    doi = resolve_dataset(x)
    year = check_year(year)
    _log.info("Fetching file list for %s", doi)
    listing = list_files(doi)
    labels = [file.label for file in listing]
    # Files in different folders can share a name.
    names = [
        f"{file.folder}/{file.label}"
        if file.folder and labels.count(file.label) > 1
        else file.label
        for file in listing
    ]
    if files:
        return names

    spatial = any(effective_ext(name) in ("gpkg", "geojson") for name in names)
    target = select_dv_file(
        names,
        year=year,
        filename=filename,
        file_pattern=file_pattern,
        prefer=format_priority(spatial),
    )
    if detect_file_type(target) == "rds":
        others = [name for name in names if detect_file_type(name) != "rds"]
        raise InspercidadosError(
            f"Python cannot read .rds files, such as {quoted(target)}.\n"
            f"Other files in this deposit: {quoted(others) or 'none'}"
        )
    file = listing[names.index(target)]
    read = reader_for(file.uploaded)
    _log.info("Downloading %s", target)
    data = read_file(file, read)
    data.attrs = {"doi": doi}
    return data


def _read_resource(definition, resource, doi, release, *, year, format, docs):
    """Read one resource from a GitHub release, or from Dataverse without one."""
    if release:
        all_names = as_list(release["files"])
    else:
        _log.info("Fetching file list for %s", doi)
        listing = list_files(doi)
        all_names = [file.label for file in listing]
    names = [x for x in all_names if re.search(definition["file_pattern"], x)]
    if not names:
        raise InspercidadosError(
            f"No files in {quoted(doi)} matched resource {quoted(resource)}.\n"
            "The deposit may have been restructured; please report this.\n"
            f"Files present: {quoted(all_names)}"
        )

    if format is not None:
        # A backup copy may lack some of the deposited formats.
        present = {effective_ext(name) for name in names}
        formats = [x for x in as_list(definition["formats"]) if x in present]
        if format not in formats:
            raise _unavailable(format, resource, formats)
        names = [name for name in names if effective_ext(name) == format]

    spatial = definition.get("is_spatial") is True
    prefer = [format] if format else format_priority(spatial)
    target = select_dv_file(names, year=year, prefer=prefer, strict=True)

    def fetch(name, read):
        if release:
            return read_release_file(release, name, read)
        return read_file(listing[all_names.index(name)], read)

    # Find every reader before the first download, so a missing package fails early.
    uploaded = target if release else listing[all_names.index(target)].uploaded
    read = reader_for(uploaded)
    workbook = _find_workbook(all_names, definition) if docs else None
    if workbook:
        reader_for(workbook)

    source = f"GitHub release {release['tag']}" if release else "Insper Dataverse"
    _log.info("Downloading %s from %s", target, source)
    data = fetch(target, read)
    data.attrs = {"doi": doi}
    if release:
        data.attrs["release"] = release_label(release)
    if not docs:
        return data

    if workbook:
        _log.info("Loading documentation from %s", workbook)
        table = fetch(workbook, lambda path: read_docs(path, target))
    elif release:
        warnings.warn(
            f"Release {quoted(release['tag'])} has no documentation workbook.",
            # Skips with_backup() and get_dataset().
            stacklevel=4,
        )
        table = None
    else:
        _log.info("Fetching documentation from Dataverse metadata")
        url = f"https://doi.org/{doi}"
        table = {**read_metadata(doi), "doi": doi, "url": url}
    return {"data": data, "docs": table}


def _unavailable(format, resource, formats):
    return InspercidadosError(
        f"Format {quoted(format)} is not available for resource "
        f"{quoted(resource)}.\nAvailable formats: {quoted(formats)}"
    )


def _find_workbook(names, definition):
    pattern = definition.get("documentation_pattern") or "(?i)^documenta"
    books = [x for x in names if effective_ext(x) in ("xlsx", "xls")]
    return next((x for x in books if re.search(pattern, x)), None)
