import argparse
from dataclasses import asdict
import json
from . import MusicEngine


def main():
    p = argparse.ArgumentParser(description='Сравнение двух TXT библиотек локально')
    p.add_argument('library_a')
    p.add_argument('library_b')
    p.add_argument('--data-dir', default='.')
    a = p.parse_args()
    with MusicEngine(a.data_dir) as engine:
        result = engine.compare(engine.import_library(a.library_a),engine.import_library(a.library_b))
        print(json.dumps(asdict(result),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
