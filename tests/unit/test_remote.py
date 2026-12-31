"""Single files of a DVC folder, each checked against git (T-4.8)."""

import json
from pathlib import Path

import pytest

from terrascan.ml.remote import RemoteError, fetch, md5_of


def remote(files: dict[str, bytes]) -> tuple[dict[str, bytes], str]:
    """What a DVC remote holds for a folder with these files, and the text of its .dvc file."""

    def place(md5: str) -> str:
        return f"files/md5/{md5[:2]}/{md5[2:]}"

    listing = json.dumps([{"md5": md5_of(c), "relpath": n} for n, c in files.items()]).encode()
    stored = {place(md5_of(content)): content for content in files.values()}
    stored[place(md5_of(listing)) + ".dir"] = listing
    return stored, f"outs:\n- md5: {md5_of(listing)}.dir\n  path: chips\n"


@pytest.fixture
def pointer(tmp_path: Path) -> Path:
    return tmp_path / "chips.dvc"


def test_only_the_named_files_are_fetched_and_only_once(pointer: Path) -> None:
    stored, text = remote({"v1/a.npz": b"A", "v1/b.npz": b"B"})
    pointer.write_text(text)
    assert fetch(stored.__getitem__, pointer, ["v1/a.npz"]) == 1
    assert (pointer.parent / "chips/v1/a.npz").read_bytes() == b"A"
    assert not (pointer.parent / "chips/v1/b.npz").exists()
    assert fetch(stored.__getitem__, pointer, ["v1/a.npz"]) == 0


def test_changed_content_is_refused(pointer: Path) -> None:
    stored, text = remote({"a.npz": b"A"})
    pointer.write_text(text)
    changed = {path: b"X" if content == b"A" else content for path, content in stored.items()}
    with pytest.raises(RemoteError, match="other content"):
        fetch(changed.__getitem__, pointer, ["a.npz"])
    assert not (pointer.parent / "chips/a.npz").exists()
    with pytest.raises(RemoteError, match="other content"):  # the list itself
        fetch(lambda path: b"[]", pointer, ["a.npz"])


def test_a_file_on_this_computer_is_never_replaced(pointer: Path) -> None:
    stored, text = remote({"a.npz": b"A"})
    pointer.write_text(text)
    own = pointer.parent / "chips/a.npz"
    own.parent.mkdir()
    own.write_bytes(b"mine")
    with pytest.raises(RemoteError, match="on this computer"):
        fetch(stored.__getitem__, pointer, ["a.npz"])
    assert own.read_bytes() == b"mine"


def test_unknown_names_and_ways_out_of_the_folder_are_refused(pointer: Path) -> None:
    stored, text = remote({"../out.txt": b"A"})
    pointer.write_text(text)
    with pytest.raises(RemoteError, match="outside"):
        fetch(stored.__getitem__, pointer, ["../out.txt"])
    with pytest.raises(RemoteError, match="has no"):
        fetch(stored.__getitem__, pointer, ["b.npz"])
    pointer.write_text("outs:\n- path: chips\n")
    with pytest.raises(RemoteError, match="names no folder"):
        fetch(stored.__getitem__, pointer, ["a.npz"])
