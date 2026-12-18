"""Жанровая совместимость для MVP; нормализованные профили и разреженный оптимальный транспорт."""
import math
from collections import defaultdict
from contextlib import closing

from .genre_distances import lookup, metadata, readonly

K = 1.5


def similarity(distance):
    """Возвращает сходство в диапазоне [0, 1]; None обозначает установленное отсутствие пути."""
    if distance is None:
        return 0.0
    if not math.isfinite(distance) or distance < 0:
        raise ValueError('Invalid genre distance')
    return 2 ** (-distance / K)


def build_profile(track_counts, artist_genres):
    """Возвращает распределение жанров и долю треков, для которых известны жанры.

    Ключи в обоих словарях должны соответствовать одним и тем же артистам.
    Артисты без данных о жанрах исключаются из распределения.
    """
    mass = defaultdict(float)
    total = covered = 0
    for artist, count in track_counts.items():
        if type(count) is not int or count < 0:
            raise ValueError('Track counts must be nonnegative integers')
        total += count
        genres = set(artist_genres.get(artist, ()))
        if len(genres) > 5:
            raise ValueError('An artist cannot have more than five genres')
        if not genres or not count:
            continue
        covered += count
        for genre in sorted(genres):
            mass[genre] += count / len(genres)
    return ({g: v / covered for g, v in mass.items()} if covered else {},
            covered / total if total else 0.0)


def _validate(profile):
    if any(not math.isfinite(v) or v < 0 for v in profile.values()):
        raise ValueError('Invalid profile weight')
    if profile and not math.isclose(math.fsum(profile.values()), 1.0, abs_tol=1e-9):
        raise ValueError('Profile weights must sum to one')


def optimal_transport(a, b, pair_similarity):
    """Возвращает процент сходства или None, если один из профилей недоступен."""
    _validate(a)
    _validate(b)
    if not a or not b:
        return None
    a = [(key, v) for key, v in a.items() if v > 0]
    b = [(key, v) for key, v in b.items() if v > 0]
    edges, weights = [], []
    for i, (ga, _) in enumerate(a):
        for j, (gb, _) in enumerate(b):
            s = pair_similarity(ga, gb)
            if not math.isfinite(s) or not 0 <= s <= 1:
                raise ValueError('Pair similarity must be in [0, 1]')
            if s > 0:
                edges.append((i, j))
                weights.append(s)
    if not edges:
        return 0.0
    # При равных весах транспорт сводится к оптимальному назначению.
    # Ограничиваем размер плотной матрицы для больших TXT-профилей.
    n = len(a)
    if (
        n == len(b) and n <= 50
        and all(v == 1 / n for _, v in a)
        and all(v == 1 / n for _, v in b)
    ):
        from scipy.optimize import linear_sum_assignment

        matrix = [[0.0] * n for _ in range(n)]
        for (i, j), weight in zip(edges, weights):
            matrix[i][j] = weight
        rows, cols = linear_sum_assignment(matrix, maximize=True)
        return 100 * (math.fsum(matrix[i][j] for i, j in zip(rows, cols)) / n)

    from scipy.optimize import linprog
    from scipy.sparse import coo_matrix

    row, col = [], []
    for e, (i, j) in enumerate(edges):
        row.extend((i, len(a) + j))
        col.extend((e, e))
    constraints = coo_matrix(([1.0] * len(row), (row, col)),
                             shape=(len(a) + len(b), len(edges))).tocsr()
    result = linprog([-s for s in weights], A_ub=constraints,
                     b_ub=[v for _, v in a + b], bounds=(0, None), method='highs')
    if not result.success:
        raise RuntimeError(f'Transport solver failed: {result.message}')
    return 100 * min(1.0, max(0.0, -float(result.fun)))


def compare_genres(matrix_path, a, b):
    """Сравнивает жанры с помощью утверждённой матрицы."""

    index_cache = {}
    row_cache = {}

    with closing(readonly(matrix_path)) as db:
        metadata(db)

        return optimal_transport(
            a,
            b,
            lambda g, h: similarity(
                lookup(
                    db, g, h,
                    index_cache=index_cache,
                    row_cache=row_cache
                )
            )
        )