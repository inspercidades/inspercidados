"""List datasets, resources, and projects."""

import re
import warnings
import webbrowser

import pandas as pd

from ._registry import (
    InspercidadosError,
    as_list,
    quoted,
    read_projects,
    read_registry,
)
from ._resolve import registry_entry, resolve_dataset
from ._select import compile_pattern

_STATUSES = {
    "active": {"active"},
    "catalogued": {"active", "unpublished"},
    "all": {"active", "unpublished", "retired"},
}


def _joined(value):
    return ", ".join(map(str, as_list(value))) or None


def _keep(rows, columns, pattern, name):
    """Rows where any of `columns` matches `pattern`, ignoring case."""
    if pattern is None:
        return rows
    regex = compile_pattern(pattern, name, re.IGNORECASE)
    return [r for r in rows if any(r[c] and regex.search(r[c]) for c in columns)]


def list_datasets(
    search=None,
    theme=None,
    region=None,
    project=None,
    spatial=None,
    include="active",
):
    """List the available datasets, one row per dataset.

    Parameters
    ----------
    search : str, optional
        Regular expression (Python `re` syntax) matched against the alias, title,
        description, theme, region, and keywords. Case is ignored.
    theme, region, project : str, optional
        Regular expressions matched against one column each.
    spatial : bool, optional
        True keeps only spatial datasets, and False only the others.
    include : {"active", "catalogued", "all"}
        "active" lists datasets that can be downloaded. "catalogued" adds
        studies whose data are not public. "all" also adds retired aliases.

    Returns
    -------
    pandas.DataFrame

    Examples
    --------
    >>> list_datasets(search="mobilidade")  # doctest: +SKIP
    """
    if include not in _STATUSES:
        raise ValueError(f"`include` must be one of {quoted(_STATUSES)}.")
    if spatial not in (True, False, None):
        raise TypeError("`spatial` must be True, False, or None.")
    columns = ["alias", "title", "description", "theme", "region", "project"]
    columns += ["access", "is_spatial", "formats", "keywords", "doi"]
    rows = [
        {column: entry.get(column) for column in columns}
        | {
            "alias": alias,
            "is_spatial": entry.get("is_spatial") is True,
            "formats": _joined(entry.get("formats")),
        }
        for alias, entry in read_registry().items()
        if (entry.get("status") or "active") in _STATUSES[include]
    ]
    text = ["alias", "title", "description", "theme", "region", "keywords"]
    rows = _keep(rows, text, search, "search")
    rows = _keep(rows, ["theme"], theme, "theme")
    rows = _keep(rows, ["region"], region, "region")
    rows = _keep(rows, ["project"], project, "project")
    if spatial is not None:
        rows = [row for row in rows if row["is_spatial"] == bool(spatial)]
    if not rows:
        warnings.warn("No datasets matched.", stacklevel=2)
    return pd.DataFrame(rows, columns=columns).astype({"is_spatial": bool})


def list_resources(dataset):
    """List the logical resources of one dataset.

    Parameters
    ----------
    dataset : str
        A registered alias. See :func:`list_datasets`.

    Returns
    -------
    pandas.DataFrame

    Examples
    --------
    >>> list_resources("qualidade_ar_mare")  # doctest: +SKIP
    """
    entry = registry_entry(dataset)
    if entry is None:
        raise InspercidadosError(
            "list_resources() requires a registered dataset alias.\n"
            "Run list_datasets() to see available aliases."
        )
    # Raises for retired and unpublished aliases, which have no resources.
    resolve_dataset(dataset)
    rows = [
        {
            "resource": name,
            "title": resource["title"],
            "is_spatial": resource.get("is_spatial") is True,
            "years": _joined(resource.get("years")),
            "formats": _joined(resource.get("formats")),
            "default": resource.get("default") is True,
        }
        for name, resource in entry["resources"].items()
    ]
    return pd.DataFrame(rows)


def list_projects(project=None):
    """List the studies behind the datasets, with their repositories.

    Parameters
    ----------
    project : str, optional
        Regular expression matched against the project slug and title.

    Returns
    -------
    pandas.DataFrame

    Examples
    --------
    >>> list_projects("pemob")  # doctest: +SKIP
    """
    columns = ["project", "title", "repo_url", "visibility", "n_datasets", "datasets"]
    rows = [
        {
            "project": slug,
            "title": entry.get("title"),
            "repo_url": entry.get("repo_url"),
            "visibility": entry.get("visibility"),
            "n_datasets": len(as_list(entry.get("datasets"))),
            "datasets": ", ".join(as_list(entry.get("datasets"))),
        }
        for slug, entry in read_projects().items()
    ]
    rows = _keep(rows, ["project", "title"], project, "project")
    if not rows:
        warnings.warn(f"No projects matched {quoted(project)}.", stacklevel=2)
    return pd.DataFrame(rows, columns=columns)


def open_project(x, open=True):
    """Print a study and its datasets, and open its repository.

    Parameters
    ----------
    x : str
        A project slug or a dataset alias.
    open : bool
        Whether to open the repository in the browser. Pass False in scripts.

    Returns
    -------
    str or None
        The repository URL, or None when the code is not published.

    Examples
    --------
    >>> open_project("pemob", open=False)  # doctest: +SKIP
    """
    if not isinstance(x, str):
        raise TypeError("`x` must be a single string.")
    projects = read_projects()
    if x in projects:
        slug = x
    elif (entry := registry_entry(x)) is not None:
        slug = entry.get("project")
    else:
        raise InspercidadosError(
            f"{quoted(x)} is neither a dataset alias nor a project slug.\n"
            "Run list_datasets() or list_projects()."
        )
    if slug not in projects:
        raise InspercidadosError(
            f"No project is registered for {quoted(x)}.\n"
            "Run list_projects() to see the studies available."
        )

    project = projects[slug]
    url = project.get("repo_url")
    print(project.get("title") or slug)
    print(f"Project: {slug}")
    if project.get("datasets"):
        print(f"Datasets: {_joined(project['datasets'])}")
    if url is None:
        print("The processing code for this study is not published yet.")
        return None
    print(f"Repository: {url}")
    if project.get("visibility") == "private":
        warnings.warn(
            "This repository is private. Opening it needs an Insper Cidades "
            "GitHub account.",
            stacklevel=2,
        )
    if open:
        webbrowser.open(url)
    return url
