"""Юнит тесты математических алгоритмов без базы данных"""
import unittest

from music_engine.music_compatibility import (
    artist_bounds, graph_transport, normalize_counts, ranking_score,
)
from music_engine.genre_compatibility import build_profile, similarity, optimal_transport
from music_engine.importers import parse_textf


class AlgorithmTests(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(normalize_counts({1: 3, 2: 1, 3: 0}), {1: .75, 2: .25})

    def test_artist_distance(self):
        for d in (1, 2, 3):
            with self.subTest(distance=d):
                self.assertEqual(artist_bounds(1, 2, {(2, 1): d}, {}), (1-d/4,)*2)
        self.assertEqual(artist_bounds(1, 1, {}, {}), (1, 1))

    def test_min_direction(self):
        self.assertEqual(artist_bounds(1, 2, {(1, 2): 3, (2, 1): 1}, {}), (.75, .75))

    def test_unknown_path(self):
        self.assertEqual(artist_bounds(1, 2, {}, {}), (0, .75))
        self.assertEqual(artist_bounds(1, 2, {}, {1: 0, 2: 0}), (0, 0))

    def test_genre_weights(self):
        p, coverage = build_profile({1: 6, 2: 2, 3: 8}, {1: ['rock', 'metal'], 2: ['rock']})
        self.assertEqual(p, {'rock': .625, 'metal': .375})
        self.assertEqual(coverage, .5)

    def test_genre_distance(self):
        self.assertEqual(similarity(0), 1)
        self.assertEqual(similarity(1.5), .5)
        self.assertEqual(similarity(3), .25)
        self.assertEqual(similarity(None), 0)

    def test_transport_no_double_count(self):
        score = optimal_transport({1: 1}, {2: .25, 3: .75}, lambda a,b: float(b == 2))
        self.assertAlmostEqual(score, 25)

    def test_artist_transport(self):
        r = graph_transport({1: .6, 2: .4}, {1: .4, 2: .6}, {(1, 2): 1}, {1: 0, 2: 0})
        self.assertAlmostEqual(r[0], 95)
        self.assertAlmostEqual(r[1], 95)

    def test_final_score(self):
        self.assertEqual(ranking_score((60, 90, 1, 4), 80), 70)
        self.assertEqual(ranking_score((60, 90, 1, 4), None), 60)

    def test_import_deduplicates(self):
        counts, stats = parse_text('A - X\na — x\nB - Y\nUnknown - Z', {'a': 1, 'b': 2})
        self.assertEqual(counts, {1: 1, 2: 1})
        self.assertEqual(stats['duplicate'], 1)
        self.assertEqual(stats['unknown_tracks'], 1)


if __name__ == '__main__':
    unittest.main()
