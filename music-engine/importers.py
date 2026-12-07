"""ТХТ парсер для стандартизации библиотек"""
import re
from collections import Counter
from pathlib import Path

SEPARATOR = re.compile(r'\s+[-–—]\s+')
NUMBER = re.compile(r'^\d+[.)]\s+')


def parse_text(text, catalog):
    counts = Counter()
    seen = set()
    stats = Counter()
    for raw in text.removeprefix('\ufeff').splitlines():
        line = raw.strip()
        if not line:
            continue
        stats['nonempty'] += 1
        line = NUMBER.sub('', line)
        candidates = []
        for sep in SEPARATOR.finditer(line):
            artist = line[:sep.start()].strip().lower()
            track = line[sep.end():].strip().lower()
            if artist and track:
                candidates.append((artist, track))
        known = [pair for pair in candidates if pair[0] in catalog]
        if len(known) > 1:
            stats['ambiguous'] += 1
            continue
        if not candidates:
            stats['invalid'] += 1
            continue
        if not known and len(candidates) != 1:
            stats['ambiguous'] += 1
            continue
        artist, track = known[0] if known else candidates[0]
        if (artist, track) in seen:
            stats['duplicate'] += 1
            continue
        seen.add((artist, track))
        stats['unique_parsed'] += 1
        if artist in catalog:
            counts[catalog[artist]] += 1
            stats['known_tracks'] += 1
        else:
            stats['unknown_tracks'] += 1
    return dict(counts), stats



def parse_library(path, catalog):
    return parse_text(Path(path).read_text(encoding="utf-8-sig"), catalog)
