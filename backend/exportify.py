import csv
from collections import Counter
from io import StringIO


def parse_exportify(data: bytes):
    reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    required = ("Track URI", "Artist Name(s)")
    if any(header.count(name) != 1 for name in required):
        raise ValueError("Invalid Exportify header")
    uri_col, artists_col = map(header.index, required)
    counts = Counter()
    seen = set()
    duplicates = collaborations = 0

    for row in reader:
        if not row:
            continue
        if len(row) != len(header) or len(seen) + duplicates >= 20000:
            raise ValueError("Invalid or oversized playlist")
        uri = row[uri_col].strip()
        names = {name.strip() for name in row[artists_col].split(";") if name.strip()}
        if (not uri.startswith("spotify:track:") or not uri[14:] or not names
                or len(names) > 100 or any(len(name) > 512 for name in names)):
            raise ValueError("Invalid Spotify track")
        if uri in seen:
            duplicates += 1
            continue
        seen.add(uri)
        counts.update(names)
        collaborations += len(names) > 1

    if not seen:
        raise ValueError("Empty playlist")
    return dict(counts), {
        "unique_tracks": len(seen),
        "duplicate_tracks": duplicates,
        "collaborations": collaborations,
    }
