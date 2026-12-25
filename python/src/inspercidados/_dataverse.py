"""Read file lists, metadata, and files from Insper Dataverse."""

import json
import tempfile
import warnings
from datetime import date
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote

from ._http import REQUEST_ERRORS, download, open_url
from ._registry import InspercidadosError, quoted

_API = "https://dataverse.datascience.insper.edu.br/api"


class RequestError(InspercidadosError):
    """A request to Dataverse failed. `status` is None without an HTTP answer."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class DataverseFile(NamedTuple):
    label: str
    folder: str
    id: int
    # Name of the uploaded file. Dataverse turns an uploaded table into a .tab
    # file and keeps the upload, so "dados.tab" may have been "dados.xlsx".
    uploaded: str
    # Whether the upload is known to differ from the listed file.
    converted: bool
    # Bytes to expect, or None when Dataverse does not say.
    size: int | None


def list_files(doi):
    files = []
    for item in _get_json(doi, "/files"):
        file = item["dataFile"]
        uploaded = file.get("originalFileName")
        if uploaded:
            size = file.get("originalFileSize")
        else:
            # The listed size of a converted file leaves out its header line.
            size = None if file.get("originalFileFormat") else file.get("filesize")
        files.append(
            DataverseFile(
                label=item["label"],
                folder=item.get("directoryLabel") or "",
                id=file["id"],
                uploaded=uploaded or item["label"],
                converted=bool(uploaded),
                size=size,
            )
        )
    return files


def file_url(file):
    return f"{_API}/access/datafile/{file.id}"


def read_file(file, read):
    """Download one file as it was uploaded and return `read(path)`."""
    url = file_url(file) + ("?format=original" if file.converted else "")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "file" + Path(file.uploaded).suffix)
        try:
            download(url, path, file.size)
        except REQUEST_ERRORS as error:
            raise _request_error(
                f"Could not download {quoted(file.label)}", error
            ) from error
        return read(path)


def read_metadata(doi):
    """Title, description, authors, and year of a deposit."""
    version = _get_json(doi)
    fields = {
        field["typeName"]: field["value"]
        for field in version["metadataBlocks"]["citation"]["fields"]
    }

    def nested(field, name, sep):
        return sep.join(x[name]["value"] for x in fields.get(field, []) if name in x)

    published = version.get("publicationDate") or version.get("releaseTime")
    return {
        "title": fields.get("title"),
        "description": nested("dsDescription", "dsDescriptionValue", "\n\n") or None,
        "authors": nested("author", "authorName", "; ") or "Insper Cidades",
        "year": (published or date.today().isoformat())[:4],
    }


def server_online():
    """Whether Dataverse answers. Any failure means offline."""
    try:
        # urllib raises for any error status.
        open_url(f"{_API}/info/version", timeout=5).close()
        return True
    except REQUEST_ERRORS:
        return False


def with_backup(read, definition, doi):
    """Return `read(release)`, or `read(backup)` when Dataverse is offline.

    `read` gets None to read from Dataverse. A 401 or 404 always passes through,
    so a withdrawn deposit is never served from its backup.
    """
    try:
        return read(definition.get("release"))
    except RequestError as error:
        if error.status in (401, 404) or server_online():
            raise
        if not definition.get("backup"):
            raise InspercidadosError(
                "Insper Dataverse is not responding.\n"
                f"{quoted(doi)} has no backup copy.\n"
                "Check your internet connection, or try again later."
            ) from error
    warnings.warn(
        "Insper Dataverse is not responding. Using the backup copy.", stacklevel=3
    )
    return read(definition["backup"])


def _get_json(doi, path=""):
    url = (
        f"{_API}/datasets/:persistentId/versions/:latest{path}"
        f"?persistentId=doi:{quote(doi)}"
    )
    try:
        with open_url(url) as response:
            return json.load(response)["data"]
    # ValueError and the others cover a maintenance page or an unexpected answer.
    except (*REQUEST_ERRORS, ValueError, KeyError, TypeError) as error:
        raise _request_error(f"Could not read {quoted(doi)}", error) from error


def _request_error(message, error):
    status = getattr(error, "code", None)
    message = f"{message} from Insper Dataverse: {error}"
    if status in (401, 403, 404):
        message += "\nIt may be restricted, unpublished, or withdrawn."
    return RequestError(message, status)
