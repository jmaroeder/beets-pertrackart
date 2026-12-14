"""Beets plugin that strips embedded artwork shared by every track of an album."""

from __future__ import annotations

import hashlib

import mediafile

from beets import ui
from beets.library import Item
from beets.plugins import BeetsPlugin
from beets.util import syspath


def embedded_art_signature(item: Item) -> bytes | None:
    try:
        mf = mediafile.MediaFile(syspath(item.path))
    except (mediafile.UnreadableFileError, OSError):
        return None
    images = mf.images
    if not images:
        return None
    digest = hashlib.sha256()
    for image in images:
        digest.update(image.data)
    return digest.digest()


def group_items_by_album(items: list[Item]) -> dict[int, list[Item]]:
    groups: dict[int, list[Item]] = {}
    for item in items:
        groups.setdefault(item.album_id, []).append(item)
    return groups


def items_sharing_all_artwork(items: list[Item]) -> list[Item]:
    groups: dict[bytes, list[Item]] = {}
    for item in items:
        signature = embedded_art_signature(item)
        if signature is not None:
            groups.setdefault(signature, []).append(item)
    if len(groups) != 1:
        return []
    shared = next(iter(groups.values()))
    return shared if len(shared) > 1 else []


class PerTrackArtPlugin(BeetsPlugin):
    def __init__(self) -> None:
        super().__init__()
        self.register_listener("import_task_files", self.strip_shared_artwork)

    def strip_shared_artwork(self, session, task) -> None:
        for items in group_items_by_album(task.imported_items()).values():
            for item in items_sharing_all_artwork(items):
                self._log.info(
                    "stripping artwork shared by all tracks: {}", item
                )
                self._strip_item(item)

    def _strip_item(self, item: Item) -> bool:
        try:
            return item.try_write(tags={"images": None})
        except Exception as exc:
            self._log.warning("failed to strip artwork from {}: {}", item, exc)
            return False

    def commands(self):
        cmd = ui.Subcommand(
            "pertrackart",
            help=(
                "strip embedded artwork when it is identical on every "
                "track of an album"
            ),
        )
        cmd.parser.add_option(
            "-n",
            "--dry-run",
            action="store_true",
            default=False,
            help="show planned changes without writing them",
        )
        cmd.parser.add_option(
            "-y",
            "--yes",
            action="store_true",
            default=False,
            help="skip confirmation",
        )
        cmd.func = self.pertrackart_command
        return [cmd]

    def pertrackart_command(self, lib, opts, args):
        affected: list[tuple[str, list[Item]]] = []
        for items in group_items_by_album(lib.items(args)).values():
            shared = items_sharing_all_artwork(items)
            if shared:
                affected.append((shared[0].album, shared))
        if not affected:
            ui.print_("No artwork shared by every track of an album.")
            return
        affected_tracks = sum(len(shared) for _, shared in affected)
        for album_title, shared in affected:
            ui.print_(
                "\n{} ({} track(s))".format(album_title, len(shared))
            )
            if opts.dry_run:
                for item in shared:
                    ui.print_("  would strip: {}".format(item.title))
        if opts.dry_run:
            ui.print_(
                "\n{} track(s) across {} album(s) would be stripped "
                "(dry run, nothing written)".format(
                    affected_tracks, len(affected)
                )
            )
            return
        if not opts.yes and not ui.input_yn(
            "Strip embedded artwork from {} track(s) across {} album(s)?"
            " (Y/n)".format(affected_tracks, len(affected))
        ):
            return
        stripped = 0
        failed = 0
        for _, shared in affected:
            for item in shared:
                if self._strip_item(item):
                    stripped += 1
                else:
                    failed += 1
        ui.print_(
            "\n{} track(s) stripped, {} failed".format(stripped, failed)
        )
