"""Cite datasets."""

import re

from ._dataverse import read_metadata
from ._registry import quoted
from ._resolve import resolve_dataset


def cite_dataset(dataset, format="text"):
    """Citation of a dataset, from its metadata on Insper Dataverse.

    Parameters
    ----------
    dataset : str
        A registered alias, a DOI, or a DOI URL.
    format : {"text", "bibtex", "ris"}
        RIS files work with Zotero, Mendeley, and EndNote.

    Returns
    -------
    str

    Examples
    --------
    >>> print(cite_dataset("pemob_anual", format="bibtex"))  # doctest: +SKIP
    """
    if format not in _FORMATS:
        raise ValueError(f"`format` must be one of {quoted(_FORMATS)}.")
    doi = resolve_dataset(dataset)
    meta = read_metadata(doi)
    return _FORMATS[format](
        meta["authors"], meta["year"], meta["title"], doi, f"https://doi.org/{doi}"
    )


def _text(authors, year, title, doi, url):
    return f"{authors} ({year}). {title}. Insper Dataverse. {url}"


def _bibtex(authors, year, title, doi, url):
    surname = re.sub("[^A-Za-z]", "", re.split("[,;]", authors)[0])
    names = re.sub("; *", " and ", authors)
    return (
        f"@dataset{{{surname}{year},\n"
        f"  author    = {{{names}}},\n"
        f"  title     = {{{title}}},\n"
        f"  year      = {{{year}}},\n"
        "  publisher = {Insper Dataverse},\n"
        f"  doi       = {{{doi}}}\n"
        "}"
    )


def _ris(authors, year, title, doi, url):
    lines = [f"AU  - {author}" for author in re.split("; *", authors)]
    return "\n".join(
        [
            "TY  - DATA",
            *lines,
            f"TI  - {title}",
            f"PY  - {year}",
            "PB  - Insper Dataverse",
            f"DO  - {url}",
            "ER  -",
        ]
    )


_FORMATS = {"text": _text, "bibtex": _bibtex, "ris": _ris}
