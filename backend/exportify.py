import csv
import re
from collections import Counter
from io import StringIO


# Читаем только корректные поля до последнего нужного столбца,
# если в метаданных после него Exportify не экранировал кавычки.
_FIELD = re.compile(r'(?:"(?:[^"]|"")*"|[^",\r\n]*)(?:,|$)')


def _rows(stream, reader, last_col):
    while True:
        start = stream.tell()
        try:
            yield next(reader)
        except StopIteration:
            return
        except csv.Error:
            end = stream.tell()
            stream.seek(start)
            raw = stream.read(end - start)
            pos = 0
            for _ in range(last_col + 1):
                match = _FIELD.match(raw, pos)
                if not match or not match.group().endswith(","):
                    yield None
                    break
                pos = match.end()
            else:
                yield next(csv.reader([raw[:pos - 1]], strict=True))


def parse_exportify(data: bytes):
    stream = StringIO(data.decode("utf-8-sig"), newline="")
    reader = csv.reader(stream, strict=True)
    header = next(reader, [])
    required = ("Track URI", "Artist Name(s)")
    if any(header.count(name) != 1 for name in required):
        raise ValueError("Invalid Exportify header")
    uri_col, artists_col = map(header.index, required)
    counts = Counter()
    seen = set()
    duplicates = collaborations = skipped = 0

    last_col = max(uri_col, artists_col)
    for row in _rows(stream, reader, last_col):
        if row == []:
            continue
        if row is None or len(row) <= last_col:
            skipped += 1
            continue
        uri = row[uri_col].strip()
        names = {name.strip() for name in row[artists_col].split(";") if name.strip()}
        if (not uri.startswith("spotify:track:") or not uri[14:] or not names
                or len(names) > 100 or any(len(name) > 512 for name in names)):
            skipped += 1
            continue
        if uri in seen:
            duplicates += 1
            continue
        seen.add(uri)
        counts.update(names)
        collaborations += len(names) > 1

    if not seen:
        raise ValueError("No valid Spotify tracks")
    return dict(counts), {
        "skipped_tracks": skipped,
        "unique_tracks": len(seen),
        "duplicate_tracks": duplicates,
        "collaborations": collaborations,
    }
