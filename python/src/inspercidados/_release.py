"""Download files from a GitHub release listed in the registry."""

import shutil
import tempfile
import urllib.request
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote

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
            _download(release_url(release, filename), path)
        except (OSError, HTTPException) as error:
            raise InspercidadosError(
                f"Could not download {quoted(filename)} from release "
                f"{quoted(release['tag'])}: {error}\n"
                "If your internet connection works, the copy may have been "
                "removed; please report this."
            ) from error
        return read(path)


def _download(url, path):
    # The timeout covers each wait for data, not the whole download.
    with urllib.request.urlopen(url, timeout=60) as response, path.open("wb") as file:
        shutil.copyfileobj(response, file)
        expected = response.headers.get("Content-Length")
    # Python does not complain when the connection closes early.
    if expected is not None and path.stat().st_size != int(expected):
        raise OSError(f"got {path.stat().st_size} of {expected} bytes")
