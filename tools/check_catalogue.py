"""Checks the catalogue the game reads from this repository, as the game itself would.

    python3 tools/check_catalogue.py index                  index.json and the files it names here
    python3 tools/check_catalogue.py zips --unpack DIR      also download every release zip, check
                                                            it and unpack each mod to DIR/<id>
    python3 tools/check_catalogue.py community DIR          a checkout of the `community` branch
    python3 tools/check_catalogue.py listing FILE           one single-file list (community.json)

index.json: the rules of the game's renderer/src/mod_catalog.rs (parse_index, verify,
zip_path_ok, install_bytes) in the main repository. A rule the game applies silently (it leaves a
bad entry out) is an error here, so a broken entry is seen before players miss it.

community branch: the chunked lists the Community tab pages through hold public listing fields
only. Each chunk entry may have just id (the content code), name, map (challenges), created,
plays and upvotes; anything else, such as an account id, fails. The older single-file lists
(community.json) may also carry the listing's public counts the game knows (Listed in
renderer/src/community_mods.rs) and nothing more.

Prints one line per problem and exits 1 if there are any. Python's standard library only.
"""
import hashlib
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_PREFIX = "https://raw.githubusercontent.com/blinkywink/rusttd6-mods/main/"

# mod_catalog.rs / modding.rs / coop mods.rs
API_VERSION = 2
MAX_INDEX = 1024 * 1024
MAX_MOD_BYTES = 10 * 1024 * 1024
MAX_ZIP = MAX_MOD_BYTES + 128 * 1024
MAX_ART = 4 * 1024 * 1024
MAX_FILES = 512
MAX_GALLERY = 8
HOSTS = ("https://github.com/", "https://raw.githubusercontent.com/", "https://objects.githubusercontent.com/")
INDEX_FIELDS = {"id", "name", "version", "api_version", "description", "author", "folder", "download",
                "size", "sha256", "tags", "icon", "gallery"}

# community_mods.rs (valid_id, Listed)
CHUNK_FIELDS = {"id", "name", "map", "created", "plays", "upvotes"}
LISTING_FIELDS = CHUNK_FIELDS | {"author", "game_version", "mod_type", "players", "wins", "winners",
                                 "losses", "losers", "restarts", "awesome", "fun", "updated",
                                 "version_index", "open_use"}
CODE = re.compile(r"[A-Za-z]{7}")
DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def hex64(s):
    return isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s) is not None


def url_ok(u):
    return (isinstance(u, str) and u.startswith(HOSTS) and len(u) <= 512 and ".." not in u
            and all(" " < ch < "\x7f" for ch in u))


def id_ok(s):
    return (isinstance(s, str) and 0 < len(s) <= 64 and re.fullmatch(r"[a-z0-9._-]+", s) is not None
            and s[0].isalnum())


def text_ok(s, limit, newlines=False):
    if not isinstance(s, str) or len(s.encode()) > limit:
        return False
    return not any(ord(c) < 32 or 0x7f <= ord(c) < 0xa0 for c in s if not (newlines and c in "\n\r\t"))


def count_ok(n):
    return isinstance(n, int) and not isinstance(n, bool) and n >= 0


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def check_art(where, art, root):
    """An icon or gallery image: bounds, and a file in this repository that matches it."""
    if not isinstance(art, dict) or set(art) != {"url", "size", "sha256"}:
        return [f"{where}: must be {{url, size, sha256}}"]
    errors = []
    if not url_ok(art["url"]):
        errors.append(f"{where}: url must be https on github.com, raw.githubusercontent.com or objects.githubusercontent.com")
    if not hex64(art["sha256"]):
        errors.append(f"{where}: sha256 must be 64 lowercase hex digits")
    if not count_ok(art["size"]) or not 0 < art["size"] <= MAX_ART:
        errors.append(f"{where}: size must be 1 to {MAX_ART} bytes")
    if isinstance(art["url"], str) and art["url"].startswith(RAW_PREFIX):
        path = root / art["url"][len(RAW_PREFIX):]
        if not path.is_file():
            errors.append(f"{where}: {art['url'][len(RAW_PREFIX):]} isn't in this repository")
        else:
            data = path.read_bytes()
            if len(data) != art["size"] or sha256(data) != art["sha256"]:
                errors.append(f"{where}: size or sha256 doesn't match {path.relative_to(root)}")
            elif not data.startswith(b"\x89PNG\r\n\x1a\n"):
                errors.append(f"{where}: isn't a PNG")
    return errors


def check_entry(i, m, root):
    if not isinstance(m, dict):
        return [f"mods[{i}]: must be an object"]
    where = f"mods[{i}] ({m.get('id', '?')})"
    errors = [f"{where}: unknown field {k!r}" for k in sorted(set(m) - INDEX_FIELDS)]
    missing = {"id", "name", "version", "api_version", "folder", "download", "size", "sha256"} - set(m)
    if missing:
        return errors + [f"{where}: missing {', '.join(sorted(missing))}"]
    if not id_ok(m["id"]):
        errors.append(f"{where}: id must be lowercase letters, digits, '.', '_' or '-'")
    if not id_ok(m["folder"]):
        errors.append(f"{where}: folder must be lowercase letters, digits, '.', '_' or '-'")
    api = m["api_version"]
    if not count_ok(api) or not 1 <= api <= API_VERSION:
        errors.append(f"{where}: api_version must be 1 to {API_VERSION}")
    if not text_ok(m["name"], 80) or not m["name"].strip():
        errors.append(f"{where}: name must be 1 to 80 bytes, one line")
    if not text_ok(m["version"], 32) or not m["version"]:
        errors.append(f"{where}: version must be 1 to 32 bytes, one line")
    if not text_ok(m.get("description", ""), 1024, newlines=True):
        errors.append(f"{where}: description must be at most 1024 bytes")
    if not text_ok(m.get("author", ""), 64):
        errors.append(f"{where}: author must be at most 64 bytes, one line")
    tags = m.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 16 or not all(text_ok(t, 32) for t in tags):
        errors.append(f"{where}: tags must be at most 16 strings of at most 32 bytes")
    if not url_ok(m["download"]):
        errors.append(f"{where}: download must be https on github.com, raw.githubusercontent.com or objects.githubusercontent.com")
    if not hex64(m["sha256"]):
        errors.append(f"{where}: sha256 must be 64 lowercase hex digits")
    if not count_ok(m["size"]) or not 0 < m["size"] <= MAX_ZIP:
        errors.append(f"{where}: size must be 1 to {MAX_ZIP} bytes")
    if m.get("icon") is not None:
        errors += check_art(f"{where} icon", m["icon"], root)
    gallery = m.get("gallery", [])
    if not isinstance(gallery, list) or len(gallery) > MAX_GALLERY:
        errors.append(f"{where}: gallery must be a list of at most {MAX_GALLERY} images")
    else:
        for n, art in enumerate(gallery):
            errors += check_art(f"{where} gallery[{n}]", art, root)
    # This repository's copy of the mod (README: "Put its files in mods/<id>/").
    manifest = root / "mods" / str(m["id"]) / "mod.json"
    if id_ok(m["id"]):
        try:
            local = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            errors.append(f"{where}: mods/{m['id']}/mod.json is missing or isn't valid JSON")
        else:
            for key in ("id", "version", "api_version"):
                if local.get(key) != m[key]:
                    errors.append(f"{where}: {key} is {m[key]!r} here but {local.get(key)!r} in mods/{m['id']}/mod.json")
    return errors


def check_index(root=ROOT):
    """index.json: (errors, entries)."""
    path = root / "index.json"
    try:
        data = path.read_bytes()
    except OSError as e:
        return [f"index.json: {e.strerror}"], []
    if len(data) > MAX_INDEX:
        return [f"index.json: bigger than {MAX_INDEX} bytes"], []
    try:
        index = json.loads(data)
    except ValueError as e:
        return [f"index.json isn't valid JSON: {e}"], []
    if not isinstance(index, dict) or index.get("index_version") != 1 or not isinstance(index.get("mods"), list):
        return ["index.json: must be {\"index_version\": 1, \"mods\": [...]}"], []
    errors = [f"index.json: unknown top-level field {k!r}" for k in sorted(set(index) - {"index_version", "mods"})]
    seen = set()
    for i, m in enumerate(index["mods"]):
        errors += check_entry(i, m, root)
        if isinstance(m, dict):
            if m.get("id") in seen:
                errors.append(f"mods[{i}]: id {m.get('id')!r} is listed twice")
            seen.add(m.get("id"))
    return errors, index["mods"]


def zip_path_ok(name, folder):
    if not name.startswith(folder + "/") or "\\" in name or ":" in name or name.startswith("/"):
        return False
    return all(seg not in ("..", ".") and re.fullmatch(r"[A-Za-z0-9._ -]*", seg) for seg in name[len(folder) + 1:].split("/"))


def check_zip(m, data, unpack=None):
    """A release zip, as install_bytes reads it; unpacked to unpack/<id> when given."""
    where = f"{m['id']} {m['download'].rsplit('/', 1)[-1]}"
    if len(data) != m["size"]:
        return [f"{where}: {len(data)} bytes, index.json says {m['size']}"]
    if sha256(data) != m["sha256"]:
        return [f"{where}: sha256 doesn't match index.json"]
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = archive.infolist()
    except (zipfile.BadZipFile, OSError) as e:
        return [f"{where}: can't be read as a zip ({e})"]
    if len(infos) > MAX_FILES:
        return [f"{where}: more than {MAX_FILES} files"]
    errors, total = [], 0
    for info in infos:
        if not zip_path_ok(info.filename, m["folder"]):
            errors.append(f"{where}: {info.filename} is outside {m['folder']}/")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            errors.append(f"{where}: {info.filename} is a symbolic link")
        total += info.file_size
    if total >= MAX_MOD_BYTES:
        errors.append(f"{where}: unpacks to {total} bytes, the limit is {MAX_MOD_BYTES}")
    if errors:
        return errors
    try:
        manifest = json.loads(archive.read(m["folder"] + "/mod.json"))
    except KeyError:
        return [f"{where}: has no {m['folder']}/mod.json"]
    except (ValueError, zipfile.BadZipFile) as e:
        return [f"{where}: mod.json can't be read ({e})"]
    for key in ("id", "version"):
        if manifest.get(key) != m[key]:
            errors.append(f"{where}: mod.json {key} is {manifest.get(key)!r}, index.json says {m[key]!r}")
    if unpack is not None and not errors:
        target = Path(unpack) / m["id"]
        for info in infos:
            if info.is_dir():
                continue
            out = target / info.filename[len(m["folder"]) + 1:]
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(archive.read(info))
    return errors


def download(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "rusttd6-mods-check"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read(limit + 1)


def check_zips(entries, unpack=None, fetch=download):
    errors = []
    for m in entries:
        try:
            data = fetch(m["download"], MAX_ZIP)
        except OSError as e:
            errors.append(f"{m['id']}: {m['download']} can't be downloaded ({e})")
            continue
        errors += check_zip(m, data, unpack)
    return errors


def check_items(where, items, fields, index_name):
    errors = []
    if not isinstance(items, list):
        return [f"{where}: the list must be an array"]
    for n, item in enumerate(items):
        at = f"{where}[{n}]"
        if not isinstance(item, dict):
            errors.append(f"{at}: must be an object")
            continue
        extra = sorted(set(item) - fields)
        if extra:
            errors.append(f"{at} ({item.get('id', '?')}): fields other than public listing ones: {', '.join(extra)}")
        if not isinstance(item.get("id"), str) or not CODE.fullmatch(item["id"]):
            errors.append(f"{at}: id must be a 7-letter content code")
        if not isinstance(item.get("name"), str) or not item["name"].strip() or not text_ok(item["name"], 320):
            errors.append(f"{at}: name must be a non-empty line of text")
        for key in ("plays", "upvotes"):
            if key in item and not count_ok(item[key]):
                errors.append(f"{at}: {key} must be a whole number >= 0")
        if "created" in item and not (isinstance(item["created"], str) and DATE.fullmatch(item["created"])):
            errors.append(f"{at}: created must be a UTC date like 2026-12-01T15:05:04Z")
        if "map" in item and (index_name != "challenges" or not text_ok(item["map"], 64)):
            errors.append(f"{at}: map belongs to challenges only, as one line")
    return errors


def check_community(folder):
    folder = Path(folder)
    errors, chunks = [], 0
    for meta_path in sorted(folder.glob("*/meta.json")):
        name = meta_path.parent.name
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            errors.append(f"{name}/meta.json: can't be read ({e})")
            continue
        for sort, info in (meta.get("sorts") or {}).items():
            count = info.get("chunks") if isinstance(info, dict) else None
            if not count_ok(count):
                errors.append(f"{name}/meta.json: sorts.{sort}.chunks must be a whole number")
                continue
            for n in range(count):
                path = folder / name / sort / f"{n}.json"
                rel = path.relative_to(folder)
                try:
                    chunk = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as e:
                    errors.append(f"{rel}: can't be read ({e})")
                    continue
                chunks += 1
                if set(chunk) - {"index", "sort", "n", "items"}:
                    errors.append(f"{rel}: unknown fields {sorted(set(chunk) - {'index', 'sort', 'n', 'items'})}")
                errors += check_items(str(rel), chunk.get("items"), CHUNK_FIELDS, name)
    if not chunks:
        errors.append(f"{folder}: no chunked lists found (*/meta.json)")
    for listing in sorted(folder.glob("**/community.json")):
        errors += [e.replace(listing.name, str(listing.relative_to(folder)), 1) for e in check_listing(listing)]
    return errors


def check_listing(path):
    """A single-file list (community.json on main or the community branch)."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"{path.name}: can't be read ({e})"]
    if not isinstance(data, dict) or data.get("community_version") != 1:
        return [f"{path.name}: must be {{\"community_version\": 1, ...}}"]
    return check_items(path.name, data.get("mods"), LISTING_FIELDS, "mods")


def main(argv):
    if len(argv) >= 2 and argv[1] == "community" and len(argv) == 3:
        errors = check_community(argv[2])
    elif len(argv) >= 2 and argv[1] == "listing" and len(argv) == 3:
        errors = check_listing(argv[2])
    elif len(argv) >= 2 and argv[1] in ("index", "zips"):
        errors, entries = check_index()
        if argv[1] == "zips" and not errors:
            unpack = argv[argv.index("--unpack") + 1] if "--unpack" in argv[:-1] else None
            errors = check_zips(entries, unpack)
    else:
        print(__doc__.strip().split("\n\n")[1], file=sys.stderr)
        return 2
    for line in errors:
        print(line)
    print(f"{len(errors)} problem(s)" if errors else "ok")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
