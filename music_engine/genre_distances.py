"""Подсчёт дистанции жанров по графу"""
import argparse
import hashlib
import heapq
import json
import math
import os
import sqlite3
import struct
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

# Integer half-units avoid floating point errors; 65535 marks no path.
COST = {'high': 2, 'medium': 3, 'low': 6}
UNREACHABLE = 65535
SCALE = 2


def readonly(path, *, check_same_thread=True):
    return sqlite3.connect(
        Path(path).resolve().as_uri() + "?mode=ro",
        uri=True,
        check_same_thread=check_same_thread
    )


def load_graph(db):
    with closing(readonly(db)) as c:
        c.execute('BEGIN')
        nodes = c.execute('SELECT key,name FROM genres ORDER BY key').fetchall()
        links = c.execute('SELECT child,parent,confidence FROM genre_links').fetchall()
    if not nodes:
        raise ValueError('Empty taxonomy')
    index = {key: i for i, (key, _) in enumerate(nodes)}
    pairs = {}
    for child, parent, confidence in links:
        if confidence not in COST:
            raise ValueError(f'Unsupported confidence {confidence!r}; review source data')
        a, b = sorted((index[child], index[parent]))
        if a == b:
            continue
        w = COST[confidence]
        pairs[a, b] = min(w, pairs.get((a, b), w))
    adj = [[] for _ in nodes]
    for (a, b), w in pairs.items():
        adj[a].append((b, w))
        adj[b].append((a, w))
    digest = hashlib.sha256(json.dumps([nodes, sorted((a,b,w) for (a,b),w in pairs.items()), SCALE, COST], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return nodes, adj, len(links), len(pairs), digest


def shortest(adj, source):
    dist = [math.inf] * len(adj)
    dist[source] = 0
    heap = [(0, source)]
    while heap:
        d, a = heapq.heappop(heap)
        if d != dist[a]:
            continue
        for b, w in adj[a]:
            nd = d + w
            if nd < dist[b]:
                dist[b] = nd
                heapq.heappush(heap, (nd, b))
    return dist


def pack_row(dist):
    values = []
    for d in dist:
        if d == math.inf:
            values.append(UNREACHABLE)
        elif 0 <= d < UNREACHABLE and int(d) == d:
            values.append(int(d))
        else:
            raise ValueError(f'Distance outside encoding range: {d}')
    return struct.pack(f'<{len(values)}H', *values)


def build(db, output, replace=False):
    db, output = Path(db).resolve(), Path(output).resolve()
    if db == output or (output.exists() and os.path.samefile(db, output)):
        raise ValueError('Input and output must be different files')
    if output.exists() and not replace:
        raise ValueError('Output already exists; use --replace to rebuild it')
    nodes, adj, raw, edges, digest = load_graph(db)
    n = len(nodes)
    print(f'Genres: {n} | Original links: {raw} | Unique edges: {edges}', flush=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=output.name + '.', suffix='.tmp', dir=output.parent)
    os.close(fd)
    reachable, max_cost = 0, 0
    sizes = Counter()
    try:
        with closing(sqlite3.connect(tmp)) as c:
            c.execute('PRAGMA foreign_keys=ON')
            c.executescript('''
                CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE genre_index(idx INTEGER PRIMARY KEY, genre_key TEXT UNIQUE NOT NULL, name TEXT NOT NULL);
                CREATE TABLE distance_rows(idx INTEGER PRIMARY KEY REFERENCES genre_index(idx), distances BLOB NOT NULL);
            ''')
            with c:
                c.executemany('INSERT INTO genre_index VALUES (?,?,?)', [(i,k,name) for i,(k,name) in enumerate(nodes)])
                for i in range(n):
                    ds = shortest(adj, i)
                    finite = [d for d in ds if d != math.inf]
                    reachable += len(finite)
                    sizes[len(finite)] += 1
                    max_cost = max(max_cost, max(finite))
                    c.execute('INSERT INTO distance_rows VALUES (?,?)', (i, pack_row(ds)))
                    if (i+1) % 250 == 0 or i+1 == n:
                        print(f'{i+1}/{n} rows', flush=True)
                components = sum(count // size for size,count in sizes.items())
                meta = {'format_version':1,'graph_sha256':digest,'scale':SCALE,'unreachable':UNREACHABLE,'encoding':'uint16_le','nodes':n,'original_links':raw,'unique_edges':edges,'costs':{'high':1,'medium':1.5,'low':3},'reachable_cells':reachable,'unreachable_cells':n*n-reachable,'components':components,'isolated':sizes[1],'largest_component':max(sizes),'max_finite_distance':max_cost/SCALE}
                c.executemany('INSERT INTO metadata VALUES (?,?)', [(k,json.dumps(v)) for k,v in meta.items()])
            if c.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('SQLite integrity check failed')
        # All rows are complete before the output is published.
        if output.exists() and not replace:
            raise ValueError('Output appeared during build; not overwriting')
        os.replace(tmp, output)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    print('Saved:', output)
    print_stats(output)


def metadata(c):
    result = {k: json.loads(v) for k,v in c.execute('SELECT key,value FROM metadata')}
    if (result.get('format_version'), result.get('encoding'), result.get('scale'), result.get('unreachable')) != (1,'uint16_le',SCALE,UNREACHABLE):
        raise ValueError('Unsupported distance matrix format')
    return result


def lookup(c, genre_a, genre_b, *,
           index_cache=None, row_cache=None):

    if index_cache is None:
        index_cache = {}

    if row_cache is None:
        row_cache = {}

    indices = []

    for key in (genre_a, genre_b):
        if key not in index_cache:
            row = c.execute(
                "SELECT idx FROM genre_index WHERE genre_key=?",
                (key,)
            ).fetchone()

            if row is None:
                raise KeyError(key)

            index_cache[key] = row[0]

        indices.append(index_cache[key])

    a, b = indices

    if a not in row_cache:
        row = c.execute(
            "SELECT distances FROM distance_rows WHERE idx=?",
            (a,)
        ).fetchone()

        if row is None:
            raise ValueError("Matrix row missing")

        row_cache[a] = row[0]

    val = struct.unpack_from("<H", row_cache[a], 2 * b)[0]

    return None if val == UNREACHABLE else val / SCALE


def resolve(c, text):
    row = c.execute('SELECT genre_key,name FROM genre_index WHERE genre_key=?',(text,)).fetchone()
    if row:
        return row
    rows = [(k,n) for k,n in c.execute('SELECT genre_key,name FROM genre_index') if n.casefold() == text.casefold()]
    if len(rows) != 1:
        raise ValueError(f'Unknown or ambiguous name {text!r}; use a genre key')
    return rows[0]


def print_stats(output):
    with closing(readonly(output)) as c:
        for k,v in metadata(c).items():
            print(f'{k}: {v}')
        print('Matrix rows:', c.execute('SELECT count(*) FROM distance_rows').fetchone()[0])
    print('File bytes:', Path(output).stat().st_size)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', default='dam_genres.sqlite')
    p.add_argument('--output', default='dam_genre_distances.sqlite')
    sub = p.add_subparsers(dest='command',required=True)
    b = sub.add_parser('build')
    b.add_argument('--replace',action='store_true')
    sub.add_parser('stats')
    d = sub.add_parser('distance')
    d.add_argument('genre_a')
    d.add_argument('genre_b')
    sub.add_parser('verify')
    args = p.parse_args()
    try:
        if args.command == 'build':
            build(args.db,args.output,args.replace)
        elif args.command == 'stats':
            print_stats(args.output)
        elif args.command == 'verify':
            _,_,_,_,digest = load_graph(args.db)
            with closing(readonly(args.output)) as c:
                m = metadata(c)
                if m['graph_sha256'] != digest:
                    raise ValueError('Graph changed; rebuild matrix')
                n = m['nodes']
                count, lo, hi = c.execute('SELECT count(*),min(length(distances)),max(length(distances)) FROM distance_rows').fetchone()
                if (count,lo,hi) != (n,2*n,2*n):
                    raise ValueError('Incomplete matrix')
                if c.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('SQLite integrity check failed')
            print('Matrix matches current graph; row sizes and SQLite integrity OK')
        else:
            with closing(readonly(args.output)) as c:
                metadata(c)
                a,an = resolve(c,args.genre_a)
                b,bn = resolve(c,args.genre_b)
                d = lookup(c,a,b)
                print(f'{an} -> {bn}: '+('no path' if d is None else str(d)))
    except (ValueError, KeyError, OSError, sqlite3.Error) as e:
        p.exit(1,f'Error: {e}\n')


if __name__ == '__main__':
    main()
