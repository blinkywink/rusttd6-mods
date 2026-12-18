"""tools/check_catalogue.py on made-up catalogues (no network): what the game would refuse is an error."""
import copy
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_catalogue as cc  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 24


def sha(data):
    return hashlib.sha256(data).hexdigest()


def make_zip(folder="demo", manifest=None, extra=()):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(f"{folder}/mod.json", json.dumps(manifest or {"api_version": 1, "id": "demo", "name": "Demo", "version": "1.0.0"}))
        for name, data in extra:
            z.writestr(name, data)
    return out.getvalue()


class Catalogue(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "mods" / "demo").mkdir(parents=True)
        (self.root / "mods" / "demo" / "mod.json").write_text(json.dumps({"api_version": 1, "id": "demo", "name": "Demo", "version": "1.0.0"}))
        (self.root / "mods" / "demo" / "icon.png").write_bytes(PNG)
        self.zip = make_zip()
        self.entry = {
            "id": "demo", "name": "Demo", "version": "1.0.0", "api_version": 1, "description": "Two\nlines",
            "author": "Me", "folder": "demo",
            "download": "https://github.com/blinkywink/rusttd6-mods/releases/download/demo-v1.0.0/demo-1.0.0.zip",
            "size": len(self.zip), "sha256": sha(self.zip), "tags": ["utility"],
            "icon": {"url": cc.RAW_PREFIX + "mods/demo/icon.png", "size": len(PNG), "sha256": sha(PNG)},
        }

    def index(self, *entries, **top):
        doc = {"index_version": 1, "mods": list(entries)}
        doc.update(top)
        (self.root / "index.json").write_text(json.dumps(doc))
        return cc.check_index(self.root)

    def broken(self, **changes):
        entry = copy.deepcopy(self.entry)
        for key, value in changes.items():
            if value is None:
                del entry[key]
            else:
                entry[key] = value
        errors, _ = self.index(entry)
        self.assertTrue(errors, f"no error for {changes}")
        return errors

    def test_a_good_entry_passes(self):
        self.assertEqual(self.index(self.entry), ([], [self.entry]))

    def test_entries_the_game_would_leave_out_are_errors(self):
        self.broken(id="Demo")
        self.broken(folder="../x")
        self.broken(api_version=cc.API_VERSION + 1)
        self.broken(api_version=True)
        self.broken(name=" ")
        self.broken(name="x" * 81)
        self.broken(version="")
        self.broken(author="a\nb")
        self.broken(download="http://github.com/x.zip")
        self.broken(download="https://example.com/x.zip")
        self.broken(sha256="A" * 64)
        self.broken(size=0)
        self.broken(size=cc.MAX_ZIP + 1)
        self.broken(tags=["t"] * 17)
        self.broken(gallery=[self.entry["icon"]] * (cc.MAX_GALLERY + 1))
        self.broken(sha256=None)
        self.assertIn("unknown field 'account'", self.broken(account="x")[0])

    def test_images_must_match_the_files_here(self):
        self.assertIn("doesn't match", self.broken(icon=dict(self.entry["icon"], size=1))[0])
        self.assertIn("isn't in this repository", self.broken(icon=dict(self.entry["icon"], url=cc.RAW_PREFIX + "mods/demo/no.png"))[0])
        (self.root / "mods" / "demo" / "icon.png").write_bytes(b"GIF89a")
        errors = self.broken(icon=dict(self.entry["icon"], size=6, sha256=sha(b"GIF89a")))
        self.assertIn("isn't a PNG", errors[0])

    def test_the_index_matches_the_mod_folder_and_lists_each_mod_once(self):
        self.assertIn("in mods/demo/mod.json", self.broken(version="1.0.1")[0])
        errors, _ = self.index(self.entry, self.entry)
        self.assertIn("listed twice", errors[-1])

    def test_a_bad_file_is_one_error_not_a_traceback(self):
        (self.root / "index.json").write_text("{nope")
        self.assertIn("isn't valid JSON", cc.check_index(self.root)[0][0])
        self.assertIn("index_version", self.index(index_version=2)[0][0])
        self.assertIn("unknown top-level", self.index(self.entry, extra=1)[0][0])


class Zips(unittest.TestCase):
    entry = {"id": "demo", "version": "1.0.0", "folder": "demo",
             "download": "https://github.com/o/r/releases/download/t/demo.zip"}

    def check(self, data, unpack=None):
        entry = dict(self.entry, size=len(data), sha256=sha(data))
        return cc.check_zip(entry, data, unpack)

    def test_a_good_zip_loads_and_unpacks(self):
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, out)
        self.assertEqual(self.check(make_zip(extra=[("demo/scripts/a.lua", "x")]), out), [])
        self.assertTrue((out / "demo" / "mod.json").is_file())
        self.assertEqual((out / "demo" / "scripts" / "a.lua").read_text(), "x")

    def test_a_download_that_differs_from_the_index_is_refused(self):
        data = make_zip()
        self.assertIn("bytes, index.json says", cc.check_zip(dict(self.entry, size=1, sha256=sha(data)), data)[0])
        self.assertIn("sha256", cc.check_zip(dict(self.entry, size=len(data), sha256="0" * 64), data)[0])

    def test_zips_the_game_wouldnt_install_are_errors(self):
        self.assertIn("can't be read as a zip", self.check(b"not a zip")[0])
        self.assertIn("outside demo/", self.check(make_zip(extra=[("other/x", "x")]))[0])
        self.assertIn("outside demo/", self.check(make_zip(extra=[("demo/../x", "x")]))[0])
        no_manifest = io.BytesIO()
        with zipfile.ZipFile(no_manifest, "w") as z:
            z.writestr("demo/readme.txt", "x")
        self.assertIn("has no demo/mod.json", self.check(no_manifest.getvalue())[0])
        wrong = make_zip(manifest={"id": "demo", "version": "2.0.0"})
        self.assertIn("mod.json version is '2.0.0'", self.check(wrong)[0])
        link = io.BytesIO()
        with zipfile.ZipFile(link, "w") as z:
            z.writestr("demo/mod.json", json.dumps({"id": "demo", "version": "1.0.0"}))
            info = zipfile.ZipInfo("demo/link")
            info.external_attr = (0o120777 << 16)
            z.writestr(info, "/etc/passwd")
        self.assertIn("symbolic link", self.check(link.getvalue())[0])

    def test_a_missing_release_is_reported(self):
        def fetch(url, limit):
            raise OSError("HTTP Error 404: Not Found")
        errors = cc.check_zips([dict(self.entry, size=1, sha256="0" * 64)], fetch=fetch)
        self.assertIn("can't be downloaded (HTTP Error 404", errors[0])


class Community(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, index, items, sort="newest"):
        (self.dir / index / sort).mkdir(parents=True, exist_ok=True)
        (self.dir / index / "meta.json").write_text(json.dumps({"sorts": {sort: {"chunks": 1, "count": len(items)}}}))
        (self.dir / index / sort / "0.json").write_text(json.dumps({"index": index, "sort": sort, "n": 0, "items": items}))
        return cc.check_community(self.dir)

    def test_public_listing_fields_pass(self):
        self.assertEqual(self.write("challenges", [{"id": "ZFWFODT", "name": "A challenge", "map": "Tutorial",
                                                    "created": "2026-12-18T03:57:17Z", "plays": 0, "upvotes": 1}]), [])

    def test_any_other_field_fails(self):
        errors = self.write("mods", [{"id": "ZFVDGSP", "name": "M", "plays": 0, "upvotes": 1, "owner": "abc"}])
        self.assertIn("fields other than public listing ones: owner", errors[0])
        self.assertIn("map belongs to challenges", self.write("maps", [{"id": "ZFVDGSP", "name": "M", "map": "x"}])[0])

    def test_bad_values_fail(self):
        errors = self.write("mods", [{"id": "123", "name": "", "plays": -1, "created": "yesterday"}])
        self.assertEqual(len(errors), 4)

    def test_a_missing_chunk_and_an_empty_branch_fail(self):
        self.write("mods", [])
        (self.dir / "mods" / "meta.json").write_text(json.dumps({"sorts": {"newest": {"chunks": 2}}}))
        self.assertIn("1.json: can't be read", cc.check_community(self.dir)[0])
        self.assertIn("no chunked lists", cc.check_community(self.dir / "nothing")[0])

    def test_single_file_lists_allow_the_counts_the_game_reads_only(self):
        self.write("mods", [])
        listing = {"community_version": 1, "mods": [{"id": "ZFVDGSP", "name": "M", "wins": 3, "game_version": "58.0"}]}
        (self.dir / "community.json").write_text(json.dumps(listing))
        self.assertEqual(cc.check_community(self.dir), [])
        listing["mods"][0]["account_id"] = "x"
        (self.dir / "community.json").write_text(json.dumps(listing))
        self.assertIn("community.json[0] (ZFVDGSP): fields other than public listing ones: account_id",
                      cc.check_community(self.dir)[0])
        (self.dir / "community.json").write_text(json.dumps({"community_version": 2, "mods": []}))
        self.assertIn("community_version", cc.check_listing(self.dir / "community.json")[0])


if __name__ == "__main__":
    unittest.main()
