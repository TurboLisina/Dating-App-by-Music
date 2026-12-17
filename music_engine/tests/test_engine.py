"""Проверки музыкального движка на временных базах SQLite."""

import hashlib
import json
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, contextmanager, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path

from music_engine import MusicEngine
from music_engine.genre_distances import build
from music_engine.music_compatibility import normalize_counts

ARTISTS = [(1, "A", "a"), (2, "B", "b"), (3, "C", "c"), (4, "D", "d")]
EDGES = [(1, 2), (2, 1)]
EXPECTED_GENRE_SCORE = 100 * 2 ** (-1 / 1.5)
EXPECTED_COMPATIBILITY = (75 + EXPECTED_GENRE_SCORE) / 2


@contextmanager
def database(path):
    # Контекст самой sqlite3.Connection завершает транзакцию, но не закрывает файл.
    with closing(sqlite3.connect(path)) as conn, conn:
        yield conn


def graph_hash():
    digest = hashlib.sha256()
    for artist_id, _, name in ARTISTS:
        row = json.dumps([artist_id, name], ensure_ascii=False)
        digest.update((row + "\n").encode())
    for source, target in EDGES:
        digest.update(f"{source}:{target}\n".encode())
    return digest.hexdigest()


def create_graph(path):
    with database(path) as conn:
        conn.executescript("""
            CREATE TABLE artists(id, name, normalized_name);
            CREATE TABLE edges(src, dst);
        """)
        conn.executemany("INSERT INTO artists VALUES (?,?,?)", ARTISTS)
        conn.executemany("INSERT INTO edges VALUES (?,?)", EDGES)


def create_genres(path):
    with database(path) as conn:
        conn.executescript("""
            CREATE TABLE genres(key, name);
            CREATE TABLE genre_links(child, parent, confidence);
            CREATE TABLE artist_jobs(source, artist_id, artist_name);
            CREATE TABLE artist_genres(source, artist_id, genre_key, rank);
        """)
        conn.executemany(
            "INSERT INTO genres VALUES (?,?)", [("rock", "Rock"), ("metal", "Metal")]
        )
        conn.execute("INSERT INTO genre_links VALUES ('metal','rock','high')")
        conn.executemany(
            "INSERT INTO artist_jobs VALUES (?,?,?)", [("s", "1", "A"), ("s", "2", "B")]
        )
        conn.executemany(
            "INSERT INTO artist_genres VALUES (?,?,?,?)",
            [("s", "1", "rock", 1), ("s", "2", "metal", 1)],
        )


def create_index(path):
    with database(path) as conn:
        conn.executescript("""
            CREATE TABLE metadata(key, value);
            CREATE TABLE artist_map(source, source_artist_id, artist_id);
            CREATE TABLE artist_genres(artist_id, genre_key, rank);
            CREATE TABLE bfs_coverage(src, missing_expanded);
            CREATE TABLE distances(src, dst, distance);
        """)
        conn.executemany(
            "INSERT INTO metadata VALUES (?,?)",
            [("depth", "3"), ("graph_sha256", json.dumps(graph_hash()))],
        )
        conn.executemany(
            "INSERT INTO artist_map VALUES (?,?,?)", [("s", "1", 1), ("s", "2", 2)]
        )
        conn.executemany(
            "INSERT INTO artist_genres VALUES (?,?,?)",
            [(1, "rock", 1), (2, "metal", 1)],
        )
        conn.executemany("INSERT INTO bfs_coverage VALUES (?,?)", [(1, 0), (2, 0)])
        conn.executemany("INSERT INTO distances VALUES (?,?,?)", [(1, 2, 1), (2, 1, 1)])


def database_hashes(root):
    return {
        path.name: hashlib.sha256(path.read_bytes()).digest()
        for path in root.glob("*.sqlite")
    }


class EngineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.graph = self.root / "dam_music.sqlite"
        self.genres = self.root / "dam_genres.sqlite"
        self.index = self.root / "dam_artist_distances.sqlite"
        create_graph(self.graph)
        create_genres(self.genres)
        create_index(self.index)
        with redirect_stdout(StringIO()):
            build(self.genres, self.root / "dam_genre_distances.sqlite")

    def open_engine(self):
        engine = MusicEngine(self.root)
        self.addCleanup(engine.close)
        return engine

    def test_formula(self):
        engine = self.open_engine()
        result = engine.compare(
            engine.import_counts({"a": 3}), engine.import_counts({"b": 8})
        )
        self.assertAlmostEqual(result.artist_similarity, 75)
        self.assertAlmostEqual(result.genre_similarity, EXPECTED_GENRE_SCORE)
        self.assertAlmostEqual(result.compatibility, EXPECTED_COMPATIBILITY)
        self.assertEqual(result.compatibility, result.diagnostic_upper)

    def test_identical_scaled(self):
        engine = self.open_engine()
        self.assertAlmostEqual(
            engine.score(
                engine.import_counts({"a": 2, "b": 3}),
                engine.import_counts({"a": 20, "b": 30}),
            ),
            100,
        )

    def test_symmetry(self):
        engine = self.open_engine()
        rng = random.Random(12)
        for _ in range(20):
            a = engine.import_counts({artist: rng.randint(1, 8) for artist in "abcd"})
            b = engine.import_counts({artist: rng.randint(1, 8) for artist in "abcd"})
            self.assertAlmostEqual(engine.score(a, b), engine.score(b, a))

    def test_missing_genre(self):
        engine = self.open_engine()
        result = engine.compare(
            engine.import_counts({"a": 1}), engine.import_counts({"c": 1})
        )
        self.assertIsNone(result.genre_similarity)
        self.assertEqual(result.compatibility, 0)
        self.assertEqual(result.diagnostic_upper, 75)

    def test_coverage_denominator(self):
        engine = self.open_engine()
        profile = engine.import_counts({"a": 1, "c": 1, "missing": 2})
        result = engine.compare(profile, profile)
        self.assertEqual(result.known_coverage_a, 0.5)
        self.assertEqual(result.genre_coverage_a, 0.25)
        self.assertAlmostEqual(result.compatibility, 100)

    def test_txt(self):
        engine = self.open_engine()
        profile = engine.import_text(
            "\ufeff1. A - Track\nA — TRACK\nB – Other\nunknown - song\nwrong\nA - B - C"
        )
        self.assertEqual(profile.counts, {1: 2, 2: 1})
        self.assertEqual(profile.total_tracks, 4)
        self.assertEqual(profile.duplicate_tracks, 1)
        self.assertEqual(profile.invalid_lines, 1)
        self.assertEqual(profile.ambiguous_lines, 0)

    def test_ambiguous(self):
        engine = self.open_engine()
        profile = engine.import_text("A - x\nunknown - more - parts")
        self.assertEqual(profile.ambiguous_lines, 1)
        self.assertEqual(profile.total_tracks, 1)

    def test_no_known(self):
        engine = self.open_engine()
        with self.assertRaises(ValueError):
            engine.import_counts({"missing": 5})
        with self.assertRaises(ValueError):
            engine.import_text("missing - song")

    def test_invalid_input(self):
        engine = self.open_engine()
        for count in (-1, 1.5, True, "3"):
            with self.subTest(count=count), self.assertRaises(ValueError):
                engine.import_counts({"a": count})
        with self.assertRaises(ValueError):
            engine.import_counts({1: 2})
        with self.assertRaises(ValueError):
            normalize_counts({1: 0.5})

    def test_invalid_id(self):
        engine = self.open_engine()
        for counts in ({999: 1}, {True: 1}, {1: 0}, {1: 1.5}):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                engine.profile_from_ids(
                    counts, total_tracks=2, catalog_id=engine.catalog_id
                )
        with self.assertRaises(ValueError):
            engine._model.score({999: 1}, {999: 1})

    def test_restore(self):
        engine = self.open_engine()
        profile = engine.import_counts({"a": 2, "missing": 3})
        restored = engine.profile_from_ids(
            profile.counts,
            total_tracks=profile.total_tracks,
            catalog_id=profile.catalog_id,
        )
        self.assertEqual(profile, restored)
        with self.assertRaises(ValueError):
            engine.profile_from_ids(
                profile.counts, total_tracks=1, catalog_id=profile.catalog_id
            )
        with self.assertRaises(ValueError):
            engine.profile_from_ids(profile.counts, total_tracks=5, catalog_id="wrong")

    def test_forged_profile(self):
        engine = self.open_engine()
        profile = engine.import_counts({"a": 1})
        with self.assertRaises(ValueError):
            engine.score(replace(profile, artist_counts=((1, 1), (1, 1))), profile)

    def test_context_closed(self):
        with MusicEngine(self.root) as engine:
            profile = engine.import_counts({"a": 1})
        with self.assertRaises(RuntimeError):
            engine.score(profile, profile)
        engine.close()

    def test_readonly_and_version(self):
        before = database_hashes(self.root)
        with MusicEngine(self.root) as engine:
            version = engine.catalog_version
            engine.score(engine.import_counts({"a": 1}), engine.import_counts({"b": 1}))
        with MusicEngine(self.root) as engine:
            self.assertEqual(version, engine.catalog_version)
        self.assertEqual(before, database_hashes(self.root))

    def test_stale_graph(self):
        with database(self.graph) as conn:
            conn.execute("INSERT INTO edges VALUES (1,3)")
        with self.assertRaisesRegex(ValueError, "stale"):
            MusicEngine(self.root)

    def test_stale_matrix(self):
        with database(self.genres) as conn:
            conn.execute("UPDATE genre_links SET confidence='low'")
        with self.assertRaisesRegex(ValueError, "stale"):
            MusicEngine(self.root)

    def test_stale_assignments(self):
        with database(self.genres) as conn:
            conn.execute(
                "UPDATE artist_genres SET genre_key='metal' WHERE artist_id='1'"
            )
        with self.assertRaisesRegex(ValueError, "assignments changed"):
            MusicEngine(self.root)

    def test_genre_update_keeps_identity(self):
        with MusicEngine(self.root) as engine:
            profile = engine.import_counts({"a": 1})
            version = engine.catalog_version
        with database(self.genres) as conn:
            conn.execute(
                "UPDATE artist_genres SET genre_key='metal' WHERE artist_id='1'"
            )
        with database(self.index) as conn:
            conn.execute("UPDATE artist_genres SET genre_key='metal' WHERE artist_id=1")
        with MusicEngine(self.root) as engine:
            self.assertEqual(profile.catalog_id, engine.catalog_id)
            self.assertNotEqual(version, engine.catalog_version)
            self.assertAlmostEqual(
                engine.score(profile, engine.import_counts({"b": 1})), 87.5
            )

    def test_missing_db(self):
        self.graph.unlink()
        with self.assertRaises(FileNotFoundError):
            MusicEngine(self.root)
        self.assertFalse(self.graph.exists())

    def test_cli(self):
        left = self.root / "a.txt"
        right = self.root / "b.txt"
        left.write_text("A - track", encoding="utf-8")
        right.write_text("B - track", encoding="utf-8")
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "music_engine",
                str(left),
                str(right),
                "--data-dir",
                str(self.root),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertAlmostEqual(
            json.loads(proc.stdout)["compatibility"], EXPECTED_COMPATIBILITY
        )

    def test_manual_profile(self):
        engine = self.open_engine()
        profile = engine.profile_from_artists([1, 2])

        self.assertEqual(profile.counts, {1: 1, 2: 1})
        self.assertIsNone(profile.total_tracks)
        self.assertIsNone(profile.known_tracks)
        self.assertIsNone(profile.known_coverage)

    def test_manual_compatibility(self):
        engine = self.open_engine()

        manual = engine.profile_from_artists([1, 2])
        imported = engine.import_counts({"a": 5, "b": 5})

        result = engine.compare(manual, imported)

        self.assertAlmostEqual(result.compatibility, 100)
        self.assertIsNone(result.known_coverage_a)
        self.assertIsNone(result.genre_coverage_a)
        self.assertEqual(result.known_coverage_b, 1.0)

    def test_invalid_manual_profile(self):
        engine = self.open_engine()

        for ids in ([], [1, 1], [999], [True]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                engine.profile_from_artists(ids)


if __name__ == "__main__":
    unittest.main()
