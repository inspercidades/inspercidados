"""Query parquet files with DuckDB without downloading them."""

import logging
import re
from functools import cache

from ._dataverse import RequestError, file_url, list_files, with_backup
from ._registry import InspercidadosError, as_list, quoted
from ._release import release_url
from ._resolve import registry_entry, resolve_dataset, resolve_resource_name
from ._select import check_year, effective_ext

_log = logging.getLogger("inspercidados")


def query_dataset(dataset, *, resource=None, year=None):
    """Open a dataset as a lazy DuckDB relation, without downloading it.

    DuckDB reads only the columns and rows that a query needs, straight from
    Insper Dataverse, so a large dataset can be filtered and summarised without
    loading it into memory. It needs duckdb and works only for resources with
    parquet files. When Insper Dataverse is offline, datasets with a backup copy on
    GitHub are read from it, with a warning.

    Parameters
    ----------
    dataset : str
        A registered alias. See :func:`list_datasets`.
    resource : str, optional
        Name of a resource in the dataset. The default resource is used when
        omitted. See :func:`list_resources`.
    year : int or str, optional
        Year to read, for resources split into annual files. When omitted, all
        years are combined into one table.

    Returns
    -------
    duckdb.DuckDBPyRelation
        Turn it into a data frame with ``.df()``, or query it with SQL through
        ``.query(name, sql)``. Geometry columns hold WKB bytes.

    Examples
    --------
    >>> itbi = query_dataset("itbi_sp")  # doctest: +SKIP
    >>> itbi.query("itbi", "SELECT count(*) AS n FROM itbi").df()  # doctest: +SKIP
    """
    try:
        import duckdb  # noqa: F401
    except ImportError:
        raise ImportError(
            "query_dataset() needs duckdb.\nInstall it with: pip install duckdb"
        ) from None

    entry = registry_entry(dataset)
    if entry is None:
        raise InspercidadosError(
            "query_dataset() requires a registered dataset alias.\n"
            "Run list_datasets() to see available aliases."
        )
    doi = resolve_dataset(dataset)
    resource = resolve_resource_name(entry, dataset, resource)
    definition = entry["resources"][resource]
    year = check_year(year)
    if "parquet" not in as_list(definition["formats"]):
        raise InspercidadosError(
            f"Resource {quoted(resource)} of {quoted(dataset)} has no parquet file.\n"
            f"Use get_dataset({quoted(dataset)}) instead."
        )
    return with_backup(
        lambda release: _open_parquet(definition, doi, release, year), definition, doi
    )


def _open_parquet(definition, doi, release, year):
    """Open the parquet files of one resource from Dataverse or a release."""
    import duckdb

    if release:
        _log.info("Reading from GitHub release %s", release["tag"])
        urls = {name: release_url(release, name) for name in as_list(release["files"])}
    else:
        _log.info("Fetching file list for %s", doi)
        # gbrecs=true keeps queries out of the download counts.
        urls = {x.label: file_url(x) + "?gbrecs=true" for x in list_files(doi)}

    names = [
        name
        for name in urls
        if re.search(definition["file_pattern"], name)
        and effective_ext(name) in ("parquet", "pq")
        and (year is None or year in name)
    ]
    if not names:
        raise InspercidadosError(
            "No parquet file matched this resource"
            + (f" and `year` {quoted(year)}" if year else "")
            + f".\nFiles present: {quoted(urls)}"
        )

    try:
        return _connection().read_parquet(
            [urls[name] for name in names], union_by_name=True
        )
    # A failed request. HTTPException is one of these and carries the status.
    except duckdb.IOException as error:
        source = f"release {quoted(release['tag'])}" if release else "Insper Dataverse"
        message = f"Could not open {quoted(names)} from {source}: {error}"
        if release:
            raise InspercidadosError(message) from error
        raise RequestError(message, getattr(error, "status_code", None)) from error


@cache
def _connection():
    import duckdb

    connection = duckdb.connect()
    # Some deposited GeoParquet files lack the version DuckDB requires. Reading
    # geometry as plain WKB bytes skips that check.
    connection.execute("SET enable_geoparquet_conversion = false")
    return connection
