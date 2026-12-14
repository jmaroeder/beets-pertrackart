"""Unit tests for the pertrackart helper functions."""

from __future__ import annotations

import shutil
import struct
import zlib
from pathlib import Path
from types import SimpleNamespace

from mediafile import MediaFile, Image, ImageType

from beetsplug.pertrackart import (
    embedded_art_signature,
    group_items_by_album,
    items_sharing_all_artwork,
)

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


def track(tmp_path: Path, name: str, images: list, album_id: int = 1):
    path = tmp_path / f"{name}.mp3"
    shutil.copy(FIXTURE, path)
    mf = MediaFile(str(path))
    if images:
        mf.images = [Image(data, type=ImageType.front) for data in images]
    mf.save()
    return SimpleNamespace(path=str(path), album_id=album_id)


def test_signature_is_none_without_artwork(tmp_path):
    assert embedded_art_signature(track(tmp_path, "plain", [])) is None


def test_identical_artwork_shares_signature(tmp_path):
    first = track(tmp_path, "first", [RED])
    second = track(tmp_path, "second", [RED])
    signature = embedded_art_signature(first)
    assert signature is not None
    assert embedded_art_signature(second) == signature


def test_distinct_artwork_has_distinct_signatures(tmp_path):
    first = track(tmp_path, "first", [RED])
    second = track(tmp_path, "second", [BLUE])
    assert embedded_art_signature(first) != embedded_art_signature(second)


def test_signature_covers_every_image_of_a_file(tmp_path):
    single = track(tmp_path, "single", [RED])
    pair = track(tmp_path, "pair", [RED, BLUE])
    assert embedded_art_signature(single) != embedded_art_signature(pair)


def test_group_items_by_album(tmp_path):
    first = track(tmp_path, "a1", [], album_id=1)
    second = track(tmp_path, "a2", [], album_id=1)
    third = track(tmp_path, "b1", [], album_id=2)
    groups = group_items_by_album([first, second, third])
    assert groups == {1: [first, second], 2: [third]}


def test_single_track_with_artwork_is_not_shared(tmp_path):
    alone = track(tmp_path, "alone", [RED])
    assert items_sharing_all_artwork([alone]) == []


def test_shared_artwork_is_selected(tmp_path):
    tracks = [
        track(tmp_path, "shared1", [RED]),
        track(tmp_path, "shared2", [RED]),
        track(tmp_path, "shared3", [RED]),
    ]
    assert items_sharing_all_artwork(tracks) == tracks


def test_mixed_artwork_is_left_alone(tmp_path):
    first = track(tmp_path, "first", [RED])
    second = track(tmp_path, "second", [BLUE])
    assert items_sharing_all_artwork([first, second]) == []


def test_partial_artwork_is_left_alone(tmp_path):
    with_art = track(tmp_path, "with_art", [RED])
    without_art = track(tmp_path, "without_art", [])
    assert items_sharing_all_artwork([with_art, without_art]) == []