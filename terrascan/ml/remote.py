"""Single files of a DVC folder from its remote, without DVC (T-4.8).

`dvc pull` would fetch all 16 GB. The CI needs 50 tiles and two models. A .dvc file in git holds
the md5 of a list, and the list holds the md5 of every file. So each file is checked back to git.
"""

import hashlib
import json
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from terrascan.ml.register import chips_hash

Read = Callable[[str], bytes]  # the content of a path in the remote
THREADS = 8


class RemoteError(RuntimeError):
    """A file is missing or is not the one that git names."""


def md5_of(content: bytes) -> str:
    return hashlib.md5(content, usedforsecurity=False).hexdigest()


def _checked(read: Read, md5: str, suffix: str = "") -> bytes:
    content = read(f"files/md5/{md5[:2]}/{md5[2:]}{suffix}")
    if md5_of(content) != md5:
        raise RemoteError(f"{md5} has other content than its name says")
    return content


def fetch(read: Read, pointer: Path, names: Iterable[str]) -> int:
    """Write the named files of a DVC folder next to its .dvc file. Returns how many were new.

    A file that is there already must be the right one. It is never replaced.
    """
    listed = chips_hash(pointer)
    if listed is None or not listed.endswith(".dir"):
        raise RemoteError(f"{pointer.name} names no folder")
    content = json.loads(_checked(read, listed.removesuffix(".dir"), ".dir"))
    md5s = {entry["relpath"]: entry["md5"] for entry in content}
    folder = pointer.with_suffix("")

    def one(name: str) -> bool:
        if name not in md5s:
            raise RemoteError(f"{pointer.name} has no {name}")
        if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts:
            raise RemoteError(f"{name} is outside the folder")
        path = folder / name
        if path.exists():
            if md5_of(path.read_bytes()) != md5s[name]:
                raise RemoteError(f"{name} on this computer is not the one of {pointer.name}")
            return False
        file = _checked(read, md5s[name])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(file)
        return True

    with ThreadPoolExecutor(THREADS) as pool:
        return sum(pool.map(one, names))
