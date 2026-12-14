"""Integration tests for the pertrackart command and import listener.

These run the real plugin against a real temporary beets library and real
audio files, then assert the embedded artwork was stripped from (or preserved
in) the files on disk. Unlike the helper-function unit tests in
test_pertrackart.py, these exercise item.try_write() for real, so they catch
integration mistakes such as writing to the wrong file.
"""

from __future__ import annotations

import hashlib
import shutil
import struct
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from mediafile import MediaFile, Image, ImageType

import beets
from beets.library import Item, Library

from beetsplug.pertrackart import PerTrackArtPlugin

FIXTURE = Path(__file__).parent / "rsrc" / "silence.mp3"


def png(color: tuple[int, int, int]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return (
            struct.pack(">I", len(data))
            + body
            + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
        )

    header = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(b"\x00" + bytes(color)))
    return b"\x89PNG\r\n\x1a\n" + header + idat + chunk(b"IEND", b"")


RED = png((255, 0, 0))
BLUE = png((0, 0, 255))
GREEN = png((0, 255, 0))

# Each album: (album name, per-track embedded images).
LIBRARY_SPEC = [
    ("Shared Album", [[RED], [RED], [RED]]),
    ("Unique Album", [[RED], [BLUE], [GREEN]]),
    ("Partial Album", [[RED], []]),
    ("Mixed Album", [[RED], [BLUE]]),
]


@pytest.fixture
def beets_env(tmp_path, monkeypatch):
    monkeypatch.setenv("BEETSDIR", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    config = beets.config
    config.sources = []
    config.read(user=False, defaults=True)
    media = tmp_path / "media"
    media.mkdir()
    config["directory"] = str(media)
    config["library"] = str(tmp_path / "library.db")
    lib = Library(config["library"].as_path(), config["directory"].as_path())
    yield lib, media
    lib._close()
    config.clear()


def _signature(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def _embedded_signatures(path: Path) -> tuple:
    mf = MediaFile(str(path))
    return tuple(
        _signature(image.data) for image in (mf.images or ())
    )


def _expected_signatures(images: list) -> tuple:
    return tuple(_signature(data) for data in images)


def _build_library(lib, media):
    records = {}
    for album, per_track in LIBRARY_SPEC:
        slug = album.lower().replace(" ", "_")
        seeded = []
        for index, images in enumerate(per_track, 1):
            path = media / f"{slug}_{index}.mp3"
            shutil.copy(FIXTURE, path)
            mf = MediaFile(str(path))
            mf.title = f"{album} track {index}"
            mf.album = album
            mf.albumartist = "Test Artist"
            mf.artist = "Test Artist"
            if images:
                mf.images = [
                    Image(data, type=ImageType.front) for data in images
                ]
            mf.save()
            seeded.append(Item.from_path(str(path)))
        lib.add_album(seeded)
        records[album] = [
            {"path": media / f"{slug}_{index}.mp3", "images": images}
            for index, images in enumerate(per_track, 1)
        ]
    return records


def _run_command(lib, dry_run, yes=True):
    plugin = PerTrackArtPlugin()
    plugin.pertrackart_command(
        lib, SimpleNamespace(dry_run=dry_run, yes=yes), []
    )


def test_shared_album_stripped_others_preserved(beets_env, capsys):
    lib, media = beets_env
    records = _build_library(lib, media)

    _run_command(lib, dry_run=False)

    out = capsys.readouterr().out
    assert "Shared Album (3 track(s))" in out
    assert "3 track(s) stripped, 0 failed" in out
    for record in records["Shared Album"]:
        assert _embedded_signatures(record["path"]) == ()
    for album in ("Unique Album", "Partial Album", "Mixed Album"):
        for record in records[album]:
            assert _embedded_signatures(record["path"]) == _expected_signatures(
                record["images"]
            )


def test_dry_run_writes_nothing(beets_env, capsys):
    lib, media = beets_env
    records = _build_library(lib, media)

    _run_command(lib, dry_run=True)

    out = capsys.readouterr().out
    assert "would strip: Shared Album track 1" in out
    assert "3 track(s) across 1 album(s) would be stripped" in out
    for record in records["Shared Album"]:
        assert _embedded_signatures(record["path"]) == (
            _signature(RED),
        )


def test_second_run_is_idempotent(beets_env, capsys):
    lib, media = beets_env
    _build_library(lib, media)

    _run_command(lib, dry_run=False)
    capsys.readouterr()
    _run_command(lib, dry_run=False)

    out = capsys.readouterr().out
    assert "No artwork shared by every track of an album." in out


def test_declined_confirmation_leaves_files(beets_env, monkeypatch, capsys):
    lib, media = beets_env
    records = _build_library(lib, media)
    monkeypatch.setattr(beets.ui, "input_yn", lambda *args, **kwargs: False)

    _run_command(lib, dry_run=False, yes=False)

    out = capsys.readouterr().out
    assert "track(s) stripped" not in out
    for record in records["Shared Album"]:
        assert _embedded_signatures(record["path"]) == (_signature(RED),)


def test_import_listener_strips_shared_albums(beets_env):
    lib, media = beets_env
    records = _build_library(lib, media)
    items = list(lib.items())
    task = SimpleNamespace(imported_items=lambda: items)

    PerTrackArtPlugin().strip_shared_artwork(None, task)

    for record in records["Shared Album"]:
        assert _embedded_signatures(record["path"]) == ()
    for album in ("Unique Album", "Partial Album", "Mixed Album"):
        for record in records[album]:
            assert _embedded_signatures(record["path"]) == _expected_signatures(
                record["images"]
            )


def test_strip_item_reports_write_result(beets_env):
    class StubItem:
        def __init__(self, result=None, error=None):
            self.result = result
            self.error = error

        def try_write(self, **kwargs):
            if self.error is not None:
                raise self.error
            return self.result

    plugin = PerTrackArtPlugin()
    assert plugin._strip_item(StubItem(result=True)) is True
    assert plugin._strip_item(StubItem(result=False)) is False
    assert plugin._strip_item(StubItem(error=RuntimeError("boom"))) is False