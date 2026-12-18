"""Публичный локальный API интеграции только для чтения. Один экземпляр на поток/воркер."""
from collections.abc import Mapping
from contextlib import ExitStack, closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from .genre_distances import load_graph, metadata, readonly
from .importers import parse_library, parse_text
from .music_compatibility import MusicModel, ranking_score

ALGORITHM_VERSION = 'dam-1.0'


@dataclass(frozen=True)
class MusicProfile:
    # Неизменяемые пары (ID артиста, положительное количество треков)
    artist_counts: tuple[tuple[int, int], ...]
    total_tracks: int | None
    catalog_id: str
    duplicate_tracks: int = 0
    invalid_lines: int = 0
    ambiguous_lines: int = 0

    @property
    def counts(self) -> dict[int, int]:
        return dict(self.artist_counts)

    @property
    def known_tracks(self) -> int | None:
        if self.total_tracks is None:
            return None

        return sum(n for _, n in self.artist_counts)


    @property
    def known_coverage(self) -> float | None:
        if self.total_tracks is None:
            return None

        return self.known_tracks / self.total_tracks


@dataclass(frozen=True)
class CompatibilityResult:
    compatibility: float
    artist_similarity: float
    genre_similarity: float | None
    diagnostic_upper: float
    artist_diagnostic_upper: float
    unknown_artist_pairs: int
    total_artist_pairs: int
    known_coverage_a: float | None
    known_coverage_b: float | None
    genre_coverage_a: float | None
    genre_coverage_b: float | None
    catalog_version: str
    algorithm_version: str = ALGORITHM_VERSION


def read_catalog_manifest(manifest_path, paths):
    manifest = json.loads(
        Path(manifest_path).read_text(encoding="utf-8")
    )

    if (
        not isinstance(manifest, dict)
        or manifest.get("format_version") != 1
        or manifest.get("algorithm_version") != ALGORITHM_VERSION
    ):
        raise ValueError("Invalid catalog manifest")

    hashes = manifest.get("files")

    if (
        not isinstance(hashes, dict)
        or set(hashes) != {p.name for p in paths}
    ):
        raise ValueError("Catalog manifest file list mismatch")

    for key in ("catalog_id", "catalog_version"):
        value = manifest.get(key)

        if (
            not isinstance(value, str)
            or len(value) != 64
            or any(c not in "0123456789abcdef" for c in value)
        ):
            raise ValueError("Invalid catalog identifier")

    for path in paths:
        for suffix in ("-wal", "-journal"):
            if Path(str(path) + suffix).exists():
                raise ValueError(f"Active SQLite journal: {path.name}")

        with path.open("rb") as file:
            actual = hashlib.file_digest(file, "sha256").hexdigest()

        if actual != hashes[path.name]:
            raise ValueError(f"Catalog file changed: {path.name}")

    return manifest


class MusicEngine:
    def __init__(
        self, data_dir=".", *,
        graph=None, index=None, genres=None, matrix=None,
        check_same_thread=True,
        manifest_path=None
    ):
        root = Path(data_dir)
        paths = tuple(Path(p) if p is not None else root / n for p, n in zip(
            (graph, index, genres, matrix), ('dam_music.sqlite', 'dam_artist_distances.sqlite',
                                           'dam_genres.sqlite', 'dam_genre_distances.sqlite')))
        if len({p.resolve() for p in paths}) != 4:
            raise ValueError('Four distinct database paths required')
        for p in paths:
            if not p.is_file():
                raise FileNotFoundError(p)
        manifest = (
            read_catalog_manifest(manifest_path, paths)
            if manifest_path is not None else None
        )
        self._stack = ExitStack()
        self._closed = False
        try:
            graph_db, index_db, genre_db, matrix_db = [
                self._stack.enter_context(
                    closing(readonly(p, check_same_thread=check_same_thread))
                )
                for p in paths
            ]
            nodes, _, _, _, digest = load_graph(paths[2])
            info = metadata(matrix_db)
            if info.get('graph_sha256') != digest:
                raise ValueError('Genre matrix is stale')
            n = len(nodes)
            if info.get('nodes') != n or matrix_db.execute('SELECT idx,genre_key,name FROM genre_index ORDER BY idx').fetchall() != [(i,k,name) for i,(k,name) in enumerate(nodes)]:
                raise ValueError('Genre matrix index mismatch')
            if matrix_db.execute('SELECT count(*),min(length(distances)),max(length(distances)) FROM distance_rows').fetchone() != (n,2*n,2*n):
                raise ValueError('Incomplete genre matrix')
            if matrix_db.execute('SELECT idx FROM distance_rows ORDER BY idx').fetchall() != [(i,) for i in range(n)]:
                raise ValueError('Genre matrix rows mismatch')
            self._model = MusicModel(
                graph_db,
                index_db,
                genre_db,
                paths[3],
                verified_graph=manifest is not None
            )
            keys = {k for k,_ in nodes}
            if any(g not in keys for _,g,_ in self._model.assignment_rows):
                raise ValueError('Unknown genre in artist assignments')
            if manifest is not None:
                self.catalog_id = manifest["catalog_id"]
                self.catalog_version = manifest["catalog_version"]
                return
            # Версия идентификатора каталога не зависит от рёбер графа и жанров: сохранённые профили
            # остаются действительными после обновления тегов, но не после изменения ID или имён.
            identity = hashlib.sha256()
            for name, aid in sorted(self._model.ids.items()):
                identity.update((json.dumps([aid,name],ensure_ascii=False)+'\n').encode())
            self.catalog_id = identity.hexdigest()
            # Включаем в версию кэша фактические строки вычисленных индексов, а не только заявленные метаданные.
            release = hashlib.sha256(json.dumps([ALGORITHM_VERSION,self._model.graph_digest,digest,self._model.assignment_rows],ensure_ascii=False).encode())
            for db, sql in ((index_db,'SELECT src,dst,distance FROM distances ORDER BY src,dst'),
                            (index_db,'SELECT src,missing_expanded FROM bfs_coverage ORDER BY src'),
                            (matrix_db,'SELECT distances FROM distance_rows ORDER BY idx')):
                for row in db.execute(sql):
                    if isinstance(row[0], bytes):
                        release.update(row[0])

                    elif len(row) == 3 and type(row[0]) is type(row[1]) is type(row[2]) is int:
                        release.update(
                            f"[{row[0]}, {row[1]}, {row[2]}]\n".encode()
                        )

                    elif len(row) == 2 and type(row[0]) is type(row[1]) is int:
                        release.update(
                            f"[{row[0]}, {row[1]}]\n".encode()
                        )

                    else:
                        release.update(
                            (json.dumps(row) + "\n").encode()
                        )
            self.catalog_version = release.hexdigest()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        self._ensure_open()
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if not self._closed:
            self._stack.close()
            self._closed = True

    def _ensure_open(self):
        if self._closed:
            raise RuntimeError('MusicEngine is closed')

    def _validate_counts(self, counts):
        self._ensure_open()
        if not isinstance(counts, Mapping) or not counts:
            raise ValueError('At least one known artist is required')
        for aid, count in counts.items():
            if type(aid) is not int or aid not in self._model.names:
                raise ValueError(f'Unknown or invalid artist ID: {aid!r}')
            if type(count) is not int or count <= 0:
                raise ValueError('Track counts must be positive integers')

    def profile_from_ids(
        self,
        counts: Mapping[int, int],
        *,
        total_tracks: int | None,
        catalog_id: str
    ) -> MusicProfile:

        self._validate_counts(counts)

        if catalog_id != self.catalog_id:
            raise ValueError("Profile catalog identity changed")

        if total_tracks is None:
            if len(counts) > 50 or any(
                count != 1 for count in counts.values()
            ):
                raise ValueError("Invalid manual profile")

        elif (
            type(total_tracks) is not int
            or total_tracks < sum(counts.values())
        ):
            raise ValueError("Invalid total_tracks")

        return MusicProfile(
            tuple(sorted(counts.items())),
            total_tracks,
            catalog_id
        )
    def profile_from_artists(self, ids: list[int]) -> MusicProfile:
        if not 1 <= len(ids) <= 50:
            raise ValueError("Select 1–50 artists")

        if any(type(aid) is not int for aid in ids):
            raise ValueError("Invalid artist ID")

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate artists")

        return self.profile_from_ids(
            {aid: 1 for aid in ids},
            total_tracks=None,
            catalog_id=self.catalog_id
        )

    def import_counts(self, counts: Mapping[str,int]) -> MusicProfile:
        """Импортирует имена артистов с уже подсчитанным количеством треков, например из другого приложения."""
        self._ensure_open()
        if not isinstance(counts, Mapping) or any(not isinstance(k,str) or not k.strip() for k in counts):
            raise ValueError('Artist names must be nonempty strings')
        known, _ = self._model.import_counts(counts)
        return self.profile_from_ids(known, total_tracks=sum(counts.values()), catalog_id=self.catalog_id)

    def _parsed(self, counts, stats):
        p = self.profile_from_ids(counts,total_tracks=stats['unique_parsed'],catalog_id=self.catalog_id)
        return MusicProfile(p.artist_counts,p.total_tracks,p.catalog_id,stats['duplicate'],stats['invalid'],stats['ambiguous'])

    def import_library(self, path) -> MusicProfile:
        self._ensure_open()
        return self._parsed(*parse_library(path,self._model.ids))

    def import_text(self, text: str) -> MusicProfile:
        self._ensure_open()
        if not isinstance(text,str):
            raise TypeError('Expected TXT content as str')
        return self._parsed(*parse_text(text,self._model.ids))

    def _checked_profile(self, p):
        if not isinstance(p, MusicProfile):
            raise TypeError('Expected MusicProfile; import or restore it first')
        restored = self.profile_from_ids(p.counts,total_tracks=p.total_tracks,catalog_id=p.catalog_id)
        if restored.artist_counts != p.artist_counts:
            raise ValueError('Invalid or noncanonical profile entries')
        return restored.counts

    def compare(
        self,
        a: MusicProfile,
        b: MusicProfile
    ) -> CompatibilityResult:

        left = self._checked_profile(a)
        right = self._checked_profile(b)

        graph, genre, bounds, ca, cb = self._model.compare(
            left, right
        )

        coverage_a = a.known_coverage
        coverage_b = b.known_coverage

        return CompatibilityResult(
            ranking_score(graph, genre),
            graph[0],
            genre,
            bounds[1],
            graph[1],
            graph[2],
            graph[3],
            coverage_a,
            coverage_b,
            ca * coverage_a if coverage_a is not None else None,
            cb * coverage_b if coverage_b is not None else None,
            self.catalog_version
        )

    def score(self, a: MusicProfile, b: MusicProfile) -> float:
        left = self._checked_profile(a)
        right = self._checked_profile(b)
        return self._model.score(left, right)
