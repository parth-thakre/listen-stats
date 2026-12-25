import contextlib
import io
from pathlib import Path
import re
import subprocess
import tempfile
from unittest.mock import MagicMock
import unittest

import cache_gallery_art as cga
import demo_data
import gen_library as gl
import lastfm_listens as lf
from prepare_listens import prepare
from state_cache import load_state, save_state

REPO_ROOT = Path(__file__).resolve().parent.parent


def lb_listen(ts, track, artist, album=None, *, map_rel=None, ai_rel=None):
    return {"listened_at": ts, "track_metadata": {
        "track_name": track, "artist_name": artist, "release_name": album,
        "additional_info": {"release_mbid": ai_rel}, "mbid_mapping": {"release_mbid": map_rel},
    }}


class CoreLogicTests(unittest.TestCase):
    def test_different_song_after_lb_end_is_not_dropped(self):
        lb = [lb_listen(1189, "Debora", "T. Rex"), lb_listen(1500, "No Ordinary Love", "Sade")]
        sc = [[1000, "Debora", "T. Rex", None, None, None], [1198, "Smooth Operator", "Sade", None, None, None]]
        extra, counts = lf.missing(lb, sc)
        self.assertEqual(counts["matched"], 1)
        self.assertEqual([e["track_metadata"]["track_name"] for e in extra], ["Smooth Operator"])

    def test_lastfm_error_never_leaks_api_key(self):
        secret = "SUPER_SECRET_KEY_999"
        resp = MagicMock(status_code=503)
        err = Exception(f"503 for https://ws.audioscrobbler.com/2.0/?api_key={secret}")
        err.response = resp
        resp.raise_for_status.side_effect = err
        sess = MagicMock()
        sess.get.return_value = resp
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError) as ctx:
                lf.fetch_scrobbles(sess, Path(td) / "cache.json", user="demo", key=secret)
        self.assertNotIn(secret, str(ctx.exception))

    def test_compilation_mapping_does_not_merge_distinct_albums(self):
        comp = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        rows = [
            lb_listen(1700000000, "Song A", "Artist 1", "Album One", map_rel=comp),
            lb_listen(1700000300, "Song B", "Artist 2", "Album Two", map_rel=comp, ai_rel="22222222-2222-2222-2222-222222222222"),
            lb_listen(1700000600, "Song B", "Artist 2", "Hits Compilation", map_rel=comp),
        ]
        lib = gl.build_library(prepare(rows, {}), "2026-01-01T00:00:00Z")
        self.assertEqual(sorted(a[0] for a in lib["albums"]), ["Album One", "Album Two", "Hits Compilation"])

    def test_trusted_cover_hosts(self):
        self.assertTrue(cga.is_trusted_cover_url("https://archive.org/download/mbid-1/a.jpg"))
        self.assertFalse(cga.is_trusted_cover_url("https://untrusted.example/x.jpg"))
        self.assertFalse(cga.is_trusted_cover_url("http://archive.org/download/mbid-1/a.jpg"))

    def test_demo_is_initials_only_and_has_every_field_the_page_reads(self):
        lib = demo_data.build_demo_library()
        self.assertTrue(lib["listens"])
        self.assertEqual({a[2] for a in lib["albums"]} | {t[3] for t in lib["tracks"]}, {None})
        self.assertEqual(lib["similar_users"], [])
        used = set(re.findall(r"\bL\.(\w+)", (REPO_ROOT / "site/app.js").read_text(encoding="utf-8")))
        self.assertIn("listens", used)
        self.assertEqual(used - lib.keys(), set())

    def test_state_cache_round_trips_privately(self):
        data = {"files": {"/music/\udce9t\udce9.mp3": {"artist": "किशोर"}}}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "new" / "state.json"
            save_state(path, data)
            self.assertEqual(load_state(path), data)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_state_cache_survives_bad_files_and_failed_writes(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            for bad in ('{"version": 1, "fi', "[1, 2]"):
                path.write_text(bad, encoding="utf-8")
                self.assertEqual(load_state(path), {}, bad)
            # A directory in the way fails the final rename, after the temp file exists.
            blocked = Path(td) / "blocked.json"
            blocked.mkdir()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                save_state(blocked, {"a": 1})
            self.assertIn("Could not save blocked.json", out.getvalue())
            self.assertEqual({p.name for p in Path(td).iterdir()}, {"state.json", "blocked.json"})

    def test_repo_contains_no_binary_artwork_or_private_host_paths(self):
        private = re.compile(r"\.ts\.net\b|/(?:mnt|home)/[A-Za-z0-9._-]+", re.I)
        # Tracked files only: self-hosted builds keep ignored artwork under site/assets/.
        tracked = subprocess.run(["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
        paths = [REPO_ROOT / name for name in tracked.stdout.split("\0") if name]
        self.assertIn(Path(__file__).resolve(), paths)
        for p in paths:
            if p == Path(__file__).resolve() or not p.is_file():
                continue
            self.assertNotIn(p.suffix.lower(), {".jpg", ".jpeg", ".png", ".webp"}, f"Binary artwork in repo: {p}")
            self.assertIsNone(private.search(p.read_text(encoding="utf-8", errors="ignore")), f"Private path/host in {p}")


if __name__ == "__main__":
    unittest.main()
