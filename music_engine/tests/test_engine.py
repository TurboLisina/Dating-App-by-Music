"""Юнит тесты для проверки баз данных и работы с ними"""
import hashlib
import json
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path

from music_engine import MusicEngine
from music_engine.genre_distances import build
from music_engine.music_compatibility import normalize_counts


def fixture(root):
    rows = [(1,'A','a'),(2,'B','b'),(3,'C','c'),(4,'D','d')]
    edges = [(1,2),(2,1)]
    graph = root/'dam_music.sqlite'
    index = root/'dam_artist_distances.sqlite'
    genres = root/'dam_genres.sqlite'
    matrix = root/'dam_genre_distances.sqlite'
    with closing(sqlite3.connect(graph)) as c,c:
        c.executescript('CREATE TABLE artists(id,name,normalized_name); CREATE TABLE edges(src,dst);')
        c.executemany('INSERT INTO artists VALUES (?,?,?)',rows)
        c.executemany('INSERT INTO edges VALUES (?,?)',edges)
    digest = hashlib.sha256()
    for i,_,n in rows:
        digest.update((json.dumps([i,n],ensure_ascii=False)+'\n').encode())
    for a,b in edges:
        digest.update(f'{a}:{b}\n'.encode())
    with closing(sqlite3.connect(genres)) as c,c:
        c.executescript('CREATE TABLE genres(key,name); CREATE TABLE genre_links(child,parent,confidence); CREATE TABLE artist_jobs(source,artist_id,artist_name); CREATE TABLE artist_genres(source,artist_id,genre_key,rank);')
        c.executemany('INSERT INTO genres VALUES (?,?)',[('rock','Rock'),('metal','Metal')])
        c.execute("INSERT INTO genre_links VALUES ('metal','rock','high')")
        c.executemany('INSERT INTO artist_jobs VALUES (?,?,?)',[('s','1','A'),('s','2','B')])
        c.executemany('INSERT INTO artist_genres VALUES (?,?,?,?)',[('s','1','rock',1),('s','2','metal',1)])
    with closing(sqlite3.connect(index)) as c,c:
        c.executescript('CREATE TABLE metadata(key,value); CREATE TABLE artist_map(source,source_artist_id,artist_id); CREATE TABLE artist_genres(artist_id,genre_key,rank); CREATE TABLE bfs_coverage(src,missing_expanded); CREATE TABLE distances(src,dst,distance);')
        c.executemany('INSERT INTO metadata VALUES (?,?)',[('depth','3'),('graph_sha256',json.dumps(digest.hexdigest()))])
        c.executemany('INSERT INTO artist_map VALUES (?,?,?)',[('s','1',1),('s','2',2)])
        c.executemany('INSERT INTO artist_genres VALUES (?,?,?)',[(1,'rock',1),(2,'metal',1)])
        c.executemany('INSERT INTO bfs_coverage VALUES (?,?)',[(1,0),(2,0)])
        c.executemany('INSERT INTO distances VALUES (?,?,?)',[(1,2,1),(2,1,1)])
    with redirect_stdout(StringIO()):
        build(genres,matrix)


class EngineTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        fixture(self.root)

    def engine(self):
        e=MusicEngine(self.root)
        self.addCleanup(e.close)
        return e

    def test_formula(self):
        e=self.engine()
        r=e.compare(e.import_counts({'a':3}),e.import_counts({'b':8}))
        self.assertAlmostEqual(r.artist_similarity,75)
        self.assertAlmostEqual(r.genre_similarity,100*2**(-1/1.5))
        self.assertAlmostEqual(r.compatibility,(75+100*2**(-1/1.5))/2)
        self.assertEqual(r.compatibility,r.diagnostic_upper)

    def test_identical_scaled(self):
        e=self.engine()
        self.assertAlmostEqual(e.score(e.import_counts({'a':2,'b':3}),e.import_counts({'a':20,'b':30})),100)

    def test_symmetry(self):
        e=self.engine()
        rng=random.Random(12)
        for _ in range(20):
            a,b=[e.import_counts(dict(zip('abcd',[rng.randint(1,8) for _ in range(4)]))) for _ in range(2)]
            self.assertAlmostEqual(e.score(a,b),e.score(b,a))

    def test_missing_genre(self):
        e=self.engine()
        r=e.compare(e.import_counts({'a':1}),e.import_counts({'c':1}))
        self.assertIsNone(r.genre_similarity)
        self.assertEqual(r.compatibility,0)
        self.assertEqual(r.diagnostic_upper,75)

    def test_coverage_denominator(self):
        e=self.engine()
        p=e.import_counts({'a':1,'c':1,'missing':2})
        r=e.compare(p,p)
        self.assertEqual(r.known_coverage_a,.5)
        self.assertEqual(r.genre_coverage_a,.25)
        self.assertAlmostEqual(r.compatibility,100)

    def test_txt(self):
        e=self.engine()
        p=e.import_text('\ufeff1. A - Track\nA — TRACK\nB – Other\nunknown - song\nwrong\nA - B - C')
        self.assertEqual(p.counts,{1:2,2:1})
        self.assertEqual(p.total_tracks,4)
        self.assertEqual(p.duplicate_tracks,1)
        self.assertEqual(p.invalid_lines,1)
        self.assertEqual(p.ambiguous_lines,0)

    def test_ambiguous(self):
        e=self.engine()
        p=e.import_text('A - x\nunknown - more - parts')
        self.assertEqual(p.ambiguous_lines,1)
        self.assertEqual(p.total_tracks,1)

    def test_no_known(self):
        e=self.engine()
        with self.assertRaises(ValueError): e.import_counts({'missing':5})
        with self.assertRaises(ValueError): e.import_text('missing - song')

    def test_invalid_input(self):
        e=self.engine()
        for count in (-1,1.5,True,'3'):
            with self.subTest(count=count),self.assertRaises(ValueError): e.import_counts({'a':count})
        with self.assertRaises(ValueError): e.import_counts({1:2})
        with self.assertRaises(ValueError): normalize_counts({1:.5})

    def test_invalid_id(self):
        e=self.engine()
        for counts in ({999:1},{True:1},{1:0},{1:1.5}):
            with self.subTest(counts=counts),self.assertRaises(ValueError):
                e.profile_from_ids(counts,total_tracks=2,catalog_id=e.catalog_id)
        with self.assertRaises(ValueError): e._model.score({999:1},{999:1})

    def test_restore(self):
        e=self.engine()
        p=e.import_counts({'a':2,'missing':3})
        q=e.profile_from_ids(p.counts,total_tracks=p.total_tracks,catalog_id=p.catalog_id)
        self.assertEqual(p,q)
        with self.assertRaises(ValueError): e.profile_from_ids(p.counts,total_tracks=1,catalog_id=p.catalog_id)
        with self.assertRaises(ValueError): e.profile_from_ids(p.counts,total_tracks=5,catalog_id='wrong')

    def test_forged_profile(self):
        e=self.engine()
        p=e.import_counts({'a':1})
        with self.assertRaises(ValueError): e.score(replace(p,artist_counts=((1,1),(1,1))),p)

    def test_context_closed(self):
        with MusicEngine(self.root) as e: p=e.import_counts({'a':1})
        with self.assertRaises(RuntimeError): e.score(p,p)
        e.close()

    def test_readonly_and_version(self):
        before={p.name:hashlib.sha256(p.read_bytes()).digest() for p in self.root.glob('*.sqlite')}
        with MusicEngine(self.root) as e: version=e.catalog_version; e.score(e.import_counts({'a':1}),e.import_counts({'b':1}))
        with MusicEngine(self.root) as e: self.assertEqual(version,e.catalog_version)
        self.assertEqual(before,{p.name:hashlib.sha256(p.read_bytes()).digest() for p in self.root.glob('*.sqlite')})

    def test_stale_graph(self):
        with closing(sqlite3.connect(self.root/'dam_music.sqlite')) as c,c: c.execute('INSERT INTO edges VALUES (1,3)')
        with self.assertRaisesRegex(ValueError,'stale'): MusicEngine(self.root)

    def test_stale_matrix(self):
        with closing(sqlite3.connect(self.root/'dam_genres.sqlite')) as c,c: c.execute("UPDATE genre_links SET confidence='low'")
        with self.assertRaisesRegex(ValueError,'stale'): MusicEngine(self.root)

    def test_stale_assignments(self):
        with closing(sqlite3.connect(self.root/'dam_genres.sqlite')) as c,c: c.execute("UPDATE artist_genres SET genre_key='metal' WHERE artist_id='1'")
        with self.assertRaisesRegex(ValueError,'assignments changed'): MusicEngine(self.root)

    def test_genre_update_keeps_identity(self):
        with MusicEngine(self.root) as e: p=e.import_counts({'a':1}); version=e.catalog_version
        with closing(sqlite3.connect(self.root/'dam_genres.sqlite')) as c,c: c.execute("UPDATE artist_genres SET genre_key='metal' WHERE artist_id='1'")
        with closing(sqlite3.connect(self.root/'dam_artist_distances.sqlite')) as c,c: c.execute("UPDATE artist_genres SET genre_key='metal' WHERE artist_id=1")
        with MusicEngine(self.root) as e:
            self.assertEqual(p.catalog_id,e.catalog_id)
            self.assertNotEqual(version,e.catalog_version)
            self.assertAlmostEqual(e.score(p,e.import_counts({'b':1})),87.5)

    def test_missing_db(self):
        (self.root/'dam_music.sqlite').unlink()
        with self.assertRaises(FileNotFoundError): MusicEngine(self.root)
        self.assertFalse((self.root/'dam_music.sqlite').exists())

    def test_cli(self):
        a=self.root/'a.txt'; b=self.root/'b.txt'
        a.write_text('A - track',encoding='utf-8'); b.write_text('B - track',encoding='utf-8')
        proc=subprocess.run([sys.executable,'-m','music_engine',str(a),str(b),'--data-dir',str(self.root)],capture_output=True,text=True,timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertAlmostEqual(json.loads(proc.stdout)['compatibility'],(75+100*2**(-1/1.5))/2)
    def test_manual_profile(self):
        e = self.engine()
        profile = e.profile_from_artists([1, 2])

        self.assertEqual(profile.counts, {1: 1, 2: 1})
        self.assertIsNone(profile.total_tracks)
        self.assertIsNone(profile.known_tracks)
        self.assertIsNone(profile.known_coverage)

    def test_manual_compatibility(self):
        e = self.engine()

        manual = e.profile_from_artists([1, 2])
        imported = e.import_counts({"a": 5, "b": 5})

        result = e.compare(manual, imported)

        self.assertAlmostEqual(result.compatibility, 100)
        self.assertIsNone(result.known_coverage_a)
        self.assertIsNone(result.genre_coverage_a)
        self.assertEqual(result.known_coverage_b, 1.0)

    def test_invalid_manual_profile(self):
        e = self.engine()

        for ids in ([], [1, 1], [999], [True]):
            with self.subTest(ids=ids):
                with self.assertRaises(ValueError):
                    e.profile_from_artists(ids)

if __name__=='__main__': unittest.main()
