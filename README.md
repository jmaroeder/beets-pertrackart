# beets-pertrackart

A [beets](https://beets.io) plugin (2.x) that strips embedded artwork from an album's files when every track carries the same image, and leaves it alone when the tracks carry distinct artwork.

Downloaded and ripped music often stamps the same album cover into every file of an album. That cover usually already exists once beside the tracks (as a folder image) or in the music server's album view, so the embedded copies are redundant weight. But some releases genuinely carry per-track artwork — soundtracks and level-based game music, for instance — and there the embedded image is the only place the art exists. `pertrackart` removes the first case and preserves the second.

## Usage

The plugin acts automatically during `beet import`: after an album's files are imported, artwork shared by every track is stripped from those files.

It also provides a command for the existing library:

```sh
# Preview what would change (nothing is written)
beet pertrackart --dry-run

# Strip shared artwork (asks for confirmation)
beet pertrackart

# Restrict to a subset of the library with beets queries
beet pertrackart --dry-run album:abbey*
beet pertrackart -y artist:"The Beatles"
```

Install the package (`pip install beets-pertrackart`) or point `pluginpath` at a checkout, then enable it in your beets config:

```yaml
plugins: pertrackart
```

## The rule

For each album in the library:

1. Every track's embedded images are hashed into a signature (all images of a file, in order). Tracks without artwork contribute nothing.
2. If the album has exactly one distinct non-empty signature and at least two tracks carry it, those tracks are stripped.
3. Otherwise nothing is touched: albums with mixed artwork, artwork carried by a single track only, and albums without artwork are all left alone.

Notes:

- Stripping uses beets' native writer (`item.try_write(tags={"images": None})`), which rewrites the tags beets manages from the database and leaves tags outside beets' management (ReplayGain, fingerprints, custom fields) in place. As with any beets write, pilot on one album and compare tag dumps if your files carry tags you care about.
- Only embedded file metadata changes. Folder cover images and beets' album-level art association are untouched.
- Files carrying several images count as a unit: a track with `[cover, back]` matches only another track with the same `[cover, back]`.
- The operation is idempotent: a second run changes nothing.

## Safety workflow

1. Run `beet pertrackart --dry-run` and review the full list of affected albums and tracks.
2. Pilot on one album and verify the artwork is gone and no other tag changed (e.g. with `ffprobe` or mutagen).
3. Only then run the full command.
4. Re-run `beet pertrackart --dry-run` to confirm zero changes (idempotency proof).