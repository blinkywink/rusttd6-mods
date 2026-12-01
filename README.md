# RustTD6 mods

The catalogue the game's mod browser reads: `index.json` lists every mod; each one's files are
here under `mods/<id>/`, and its download is a zip on this repository's Releases.

## index.json

`index_version` 1, then `mods`, one entry per mod:

| field | meaning |
|---|---|
| `id` | the mod's id (its `mod.json` `id`, and its folder name) |
| `name`, `version`, `description`, `author` | shown in the browser; `version` decides "update available" |
| `api_version` | the mod API it needs (`mod.json` `api_version`) |
| `folder` | the folder the zip holds (`<folder>/mod.json` ...) |
| `download` | the zip's URL (a Release asset) |
| `size`, `sha256` | the zip's byte size and SHA-256; the game refuses a download that differs |
| `tags` | optional labels |
| `icon` | optional: the mod's icon, `{url, size, sha256}` (a PNG in this repo, at most 512 x 512 and 4 MiB) |
| `gallery` | optional: up to 8 screenshots, each `{url, size, sha256}` (PNGs in this repo, at most 2048 x 2048 and 4 MiB); the game fetches them when a mod's page is opened |

Every URL is https on github.com, raw.githubusercontent.com or objects.githubusercontent.com.
The game checks every download's size and SHA-256 against the index and caches images it
verified; an entry with anything out of bounds, or for another mod API, isn't listed.

## Adding or updating a mod

1. Put its files in `mods/<id>/` (at least `mod.json`; optional `icon.png` and gallery PNGs,
   named in its `mod.json` `icon` / `gallery`, as the main repository's mods/README.md says).
2. Zip the folder (`<id>/mod.json` ... inside: every file under `<id>/`), make a Release
   tagged `<id>-v<version>` with the zip.
3. Add or update its `index.json` entry: `version`, `download`, `size`, `sha256`, and `icon` /
   `gallery` with each image's raw URL, size and SHA-256 (e.g. `sha256sum`, `stat -c %s`).

The game installs a mod only if the zip's `mod.json` has the listed `id` and `version` and
passes the same checks as a local mod.

Mods are data and sandboxed scripts only (see the main repository's mods/README.md); the game
never runs native code from a mod.
