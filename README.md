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

## Adding or updating a mod

1. Put its files in `mods/<id>/` (at least `mod.json`).
2. Zip the folder (`<id>/mod.json` ... inside), make a Release tagged `<id>-v<version>` with the zip.
3. Add or update its `index.json` entry: `version`, `download`, `size`, `sha256`.

Mods are data and sandboxed scripts only (see the main repository's mods/README.md); the game
never runs native code from a mod.
