"""Проверки музыкальных алгоритмов без базы данных."""

import unittest

from music_engine.genre_compatibility import (
    build_profile,
    optimal_transport,
    similarity,
)
from music_engine.importers import parse_text
from music_engine.music_compatibility import (
    artist_bounds,
    graph_transport,
    normalize_counts,
    ranking_score,
)


class AlgorithmTests(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(normalize_counts({1: 3, 2: 1, 3: 0}), {1: 0.75, 2: 0.25})

    def test_artist_distance(self):
        for distance in (1, 2, 3):
            with self.subTest(distance=distance):
                expected = 1 - distance / 4
                bounds = artist_bounds(1, 2, {(2, 1): distance}, {})
                self.assertEqual(bounds, (expected, expected))
        self.assertEqual(artist_bounds(1, 1, {}, {}), (1, 1))

    def test_min_direction(self):
        self.assertEqual(artist_bounds(1, 2, {(1, 2): 3, (2, 1): 1}, {}), (0.75, 0.75))

    def test_unknown_path(self):
        self.assertEqual(artist_bounds(1, 2, {}, {}), (0, 0.75))
        self.assertEqual(artist_bounds(1, 2, {}, {1: 0, 2: 0}), (0, 0))

    def test_genre_weights(self):
        # У третьего артиста жанры неизвестны, но его треки входят в общее число.
        weights, coverage = build_profile(
            {1: 6, 2: 2, 3: 8}, {1: ["rock", "metal"], 2: ["rock"]}
        )
        self.assertEqual(weights, {"rock": 0.625, "metal": 0.375})
        self.assertEqual(coverage, 0.5)

    def test_genre_distance(self):
        for distance, expected in ((0, 1), (1.5, 0.5), (3, 0.25), (None, 0)):
            self.assertEqual(similarity(distance), expected, distance)

    def test_transport_no_double_count(self):
        score = optimal_transport(
            {1: 1}, {2: 0.25, 3: 0.75}, lambda source, target: float(target == 2)
        )
        self.assertAlmostEqual(score, 25)

    def test_artist_transport(self):
        bounds = graph_transport(
            {1: 0.6, 2: 0.4}, {1: 0.4, 2: 0.6}, {(1, 2): 1}, {1: 0, 2: 0}
        )
        self.assertAlmostEqual(bounds[0], 95)
        self.assertAlmostEqual(bounds[1], 95)

    def test_final_score(self):
        self.assertEqual(ranking_score((60, 90, 1, 4), 80), 70)
        self.assertEqual(ranking_score((60, 90, 1, 4), None), 60)

    def test_import_deduplicates(self):
        counts, stats = parse_text("A - X\na — x\nB - Y\nUnknown - Z", {"a": 1, "b": 2})
        self.assertEqual(counts, {1: 1, 2: 1})
        self.assertEqual(stats["duplicate"], 1)
        self.assertEqual(stats["unknown_tracks"], 1)


if __name__ == "__main__":
    unittest.main()
