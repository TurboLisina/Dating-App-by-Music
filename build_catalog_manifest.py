import hashlib
import json
from pathlib import Path
from time import perf_counter

from music_engine import MusicEngine
from music_engine.engine import ALGORITHM_VERSION

DATA_DIR = Path(__file__).resolve().parent / "music_engine" / "databases"

FILES = (
    "dam_music.sqlite",
    "dam_artist_distances.sqlite",
    "dam_genres.sqlite",
    "dam_genre_distances.sqlite"
)


def file_hashes():
    hashes = {}

    for name in FILES:
        path = DATA_DIR / name

        for suffix in ("-wal", "-journal"):
            if Path(str(path) + suffix).exists():
                raise RuntimeError(f"Active SQLite journal: {name}")

        with path.open("rb") as file:
            hashes[name] = hashlib.file_digest(
                file, "sha256"
            ).hexdigest()

    return hashes


start = perf_counter()
hashes = file_hashes()

with MusicEngine(DATA_DIR) as engine:
    manifest = {
        "format_version": 1,
        "algorithm_version": ALGORITHM_VERSION,
        "catalog_id": engine.catalog_id,
        "catalog_version": engine.catalog_version,
        "files": hashes
    }

if hashes != file_hashes():
    raise RuntimeError("Databases changed during validation")

output = DATA_DIR / "catalog_manifest.json"
output.write_text(
    json.dumps(manifest, indent=2),
    encoding="utf-8"
)

print("Manifest created:", output)
print("TIME:", round(perf_counter() - start, 3))