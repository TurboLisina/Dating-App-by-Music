"""Прототип расчёта совместимости DAM по артистам и жанрам, работающий только на чтение."""
import hashlib
import json
from collections import defaultdict, OrderedDict
from .genre_compatibility import build_profile, compare_genres, optimal_transport



def artist_bounds(a, b, directed, coverage):
    """Фиксированная известная оценка или консервативные границы для пары с недостающими данными."""
    if a == b:
        return 1.0, 1.0
    paths = [directed[k] for k in ((a, b), (b, a)) if k in directed]
    if paths:
        s = 1 - min(paths) / 4
        return s, s
    if coverage.get(a) == 0 and coverage.get(b) == 0:
        return 0.0, 0.0
    return 0.0, 0.75


def graph_transport(a, b, directed, coverage):
    if not a or not b:
        return None
    pairs = {(i, j): artist_bounds(i, j, directed, coverage) for i in a for j in b}
    lo = optimal_transport(a, b, lambda i, j: pairs[i, j][0])
    unknown = sum(x != y for x, y in pairs.values())
    hi = optimal_transport(a, b, lambda i, j: pairs[i, j][1]) if unknown else lo
    return lo, max(lo, hi), unknown, len(pairs)


def _blend(artist_score, genre):
    return artist_score if genre is None else (artist_score + genre) / 2


def combine(graph, genre):
    if graph is None:
        return None
    lo, hi = graph[:2]
    return _blend(lo, genre), _blend(hi, genre)


def ranking_score(graph, genre):
    """Утверждённая оценка совместимости для MVP, не являющаяся вероятностью; None, если данные графа недоступны.

    Сохраняет полную точность для сортировки. Вес пар с неизвестными связями
    не вносит вклад в подтверждённое сходство; диагностические границы доступны отдельно.
    """
    bounds = combine(graph, genre)
    return None if bounds is None else bounds[0]


def normalize_counts(counts):
    if any(type(v) is not int or v < 0 for v in counts.values()):
        raise ValueError("Track counts must be nonnegative integers")
    total = sum(counts.values())
    return {k: v / total for k, v in counts.items() if v > 0} if total else {}


class MusicModel:
    def __init__(self, graph, index, genres, matrix, *, verified_graph=False):
        self.matrix = matrix
        self.names = {}
        self.ids = {}
        self.tags = defaultdict(list)
        self.index = index
        self._distance_cache = OrderedDict()

        digest = None if verified_graph else hashlib.sha256()

        for aid, name, norm in graph.execute(
            'SELECT id,name,normalized_name FROM artists ORDER BY id'
        ):
            if norm in self.ids:
                raise ValueError('Duplicate graph name')

            self.ids[norm] = aid
            self.names[aid] = name

            if digest is not None:
                digest.update(
                    (json.dumps([aid, norm], ensure_ascii=False) + '\n').encode()
                )

        if digest is not None:
            for a, b in graph.execute(
                'SELECT src,dst FROM edges ORDER BY src,dst'
            ):
                digest.update(f'{a}:{b}\n'.encode())

        meta = {
            k: json.loads(v)
            for k, v in index.execute('SELECT key,value FROM metadata')
        }

        if (
            meta.get('depth') != 3
            or (
                digest is not None
                and meta.get('graph_sha256') != digest.hexdigest()
            )
        ):
            raise ValueError('Artist index is stale or incompatible')

        expected_map = set()
        expected_tags = set()

        for src, sid, name in genres.execute(
            'SELECT source,artist_id,artist_name FROM artist_jobs'
        ):
            aid = self.ids.get(name.strip().lower())

            if aid is None:
                raise ValueError('Unmapped artist in genre database')

            expected_map.add((src, sid, aid))

        actual_map = set(index.execute(
            'SELECT source,source_artist_id,artist_id FROM artist_map'
        ))

        if len({a for _, _, a in expected_map}) != len(expected_map):
            raise ValueError('Duplicate mapped artist')

        if expected_map != actual_map:
            raise ValueError('Artist mapping changed: rebuild index')

        source_to_id = {
            (s, i): a for s, i, a in expected_map
        }

        for s, i, g, rank in genres.execute(
            'SELECT source,artist_id,genre_key,rank FROM artist_genres'
        ):
            expected_tags.add((source_to_id[s, i], g, rank))

        actual_tags = set(index.execute(
            'SELECT artist_id,genre_key,rank FROM artist_genres'
        ))

        if expected_tags != actual_tags:
            raise ValueError('Genre assignments changed: rebuild index')

        for aid, g, rank in sorted(
            actual_tags, key=lambda x: (x[0], x[2])
        ):
            self.tags[aid].append(g)

        self.graph_digest = meta['graph_sha256']
        self.assignment_rows = tuple(sorted(actual_tags))
        self.coverage = dict(index.execute(
            'SELECT src,missing_expanded FROM bfs_coverage'
        ))

    def import_counts(self, counts):
        known = defaultdict(int)
        total = 0
        for name, count in counts.items():
            if type(count) is not int or count < 0:
                raise ValueError('Track counts must be nonnegative integers')
            total += count
            aid = self.ids.get(name.strip().lower())
            if aid is not None and count:
                known[aid] += count
        if not known:
            raise ValueError('Import unavailable: no known artists with positive track counts')
        return dict(known), sum(known.values()) / total
    def get_artist_distances(self, artist_id):
        if artist_id in self._distance_cache:
            self._distance_cache.move_to_end(artist_id)
            return self._distance_cache[artist_id]

        distances = dict(self.index.execute(
            "SELECT dst, distance FROM distances WHERE src=?",
            (artist_id,)
        ))

        self._distance_cache[artist_id] = distances

        if len(self._distance_cache) > 256:
            self._distance_cache.popitem(last=False)

        return distances

    def _comparison_inputs(self, a, b):
        for profile in (a, b):
            if any(type(i) is not int or i not in self.names for i in profile):
                raise ValueError("Unknown or invalid artist ID")
        pa, pb = normalize_counts(a), normalize_counts(b)
        if not pa or not pb:
            raise ValueError('No known artists')
        # Получаем только исходящие пути положительной длины для артистов из обоих профилей.
        # Эталонная задача линейного программирования по-прежнему перебирает все пары для расчёта границ с учётом покрытия.
        directed = {}
        artists = pa.keys() | pb.keys()

        for src in artists:
            distances = self.get_artist_distances(src)

            for dst in distances.keys() & artists:
                directed[src, dst] = distances[dst]

        ga, ca = build_profile(a, self.tags)
        gb, cb = build_profile(b, self.tags)
        genre = compare_genres(self.matrix, ga, gb)
        return pa, pb, directed, genre, ca, cb

    def compare(self, a, b):
        pa, pb, directed, genre, ca, cb = self._comparison_inputs(a, b)
        graph = graph_transport(pa, pb, directed, self.coverage)
        return graph, genre, combine(graph, genre), ca, cb

    def score(self, a, b):
        """Возвращает единую утверждённую процентную оценку для профилей с известными артистами и количеством их треков."""
        pa, pb, directed, genre, _, _ = self._comparison_inputs(a, b)
        # Для ранжирования нужна только нижняя граница сходства артистов.
        lo = optimal_transport(
            pa, pb,
            lambda i, j: artist_bounds(i, j, directed, self.coverage)[0]
        )
        return _blend(lo, genre)
