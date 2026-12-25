"""Download files from a GitHub release listed in the registry."""

import tempfile
from pathlib import Path
from urllib.parse import quote

from ._http import REQUEST_ERRORS, download
from ._registry import InspercidadosError, quoted


def release_url(release, filename):
    return (
        f"https://github.com/{release['repo']}/releases/download/"
        f"{release['tag']}/{quote(filename)}"
    )


def release_label(release):
    return f"{release['repo']}@{release['tag']}"


def read_release_file(release, filename, read):
    """Download one file and return `read(path)`."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "file" + Path(filename).suffix)
        try:
            download(release_url(release, filename), path)
        except REQUEST_ERRORS as error:
            raise InspercidadosError(
                f"Could not download {quoted(filename)} from release "
                f"{quoted(release['tag'])}: {error}\n"
                "If your internet connection works, the copy may have been "
                "removed; please report this."
            ) from error
        return read(path)
