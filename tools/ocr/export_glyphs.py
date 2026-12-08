#!/usr/bin/env python3
"""Фото конспекта -> JSON-глифы в формате приложения (и ZIP как у «Экспорт»).

Примеры:
  # одна буква по прямоугольнику
  python tools/ocr/export_glyphs.py --out local/out \
      local/photos/a.jpg "а:(165,205,415,436)"

  # несколько букв и вариантов с одного фото
  python tools/ocr/export_glyphs.py --out local/out \
      local/photos/a.jpg "а:(165,205,415,436)" "а:(250,271,271,304)"

  # несколько фото за один вызов: пара «фото + его боксы» идёт подряд
  python tools/ocr/export_glyphs.py --out local/out --preview --zip \
      local/photos/p21.jpg "а:(165,205,415,436)" \
      local/photos/p20.jpg "а:(250,267,271,304)"

  # только проверить, что получилось (PNG-превью)
  python tools/ocr/export_glyphs.py --out local/out --preview \
      local/photos/a.jpg "а:(165,205,415,436)"

Имя файла — по правилам приложения (а_1.json, lat_a_1.json, digit_5_1.json,
точка_1.json), вариант нумеруется автоматически по порядку для каждого символа.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2
import numpy as np

from pipeline import Page
from preview import draw_glyph

PUNCT_NAMES = {
    '.': 'точка', ',': 'запятая', ':': 'двоеточие', ';': 'точка_с_запятой',
    '!': 'воскл', '?': 'вопрос', '-': 'дефис', '—': 'тире',
    '(': 'скобка_откр', ')': 'скобка_закр', '«': 'левая_ёлочка', '»': 'правая_ёлочка',
    '"': 'кавычка', "'": 'апостроф',
    '=': 'равно', '+': 'плюс', '×': 'умножить', '*': 'звёздочка', '/': 'дробь',
    '<': 'меньше', '>': 'больше', '%': 'процент', '№': 'номер',
}


def is_upper(ch: str) -> bool:
    return ch.isupper()


def script_of(ch: str) -> str:
    if ch.isdigit():
        return 'digit'
    if re.match(r'[а-яё]', ch, re.I):
        return 'cyr'
    if re.match(r'[a-z]', ch, re.I):
        return 'lat'
    return 'punct'


def file_stem(ch: str, variant: int) -> str:
    sc = script_of(ch)
    if sc == 'digit':
        return f'digit_{ch}_{variant}'
    if ch in PUNCT_NAMES:
        return f'{PUNCT_NAMES[ch]}_{variant}'
    if sc == 'lat':
        return f"{'lat_upper_' if is_upper(ch) else 'lat_'}{ch.lower()}_{variant}"
    if is_upper(ch):
        return f'загл_{ch.lower()}_{variant}'
    return f'{ch}_{variant}'


def parse_box(spec: str):
    """'а:(165,205,415,436)' -> ('а', (165,205,415,436))"""
    m = re.match(r'^\s*(.+?)\s*:\s*\(?\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)?\s*$', spec)
    if not m:
        raise SystemExit(f'не понял спецификацию {spec!r}: нужно "символ:(x0,x1,y0,y1)"')
    ch = m.group(1)
    if len(ch) > 1:
        raise SystemExit(f'символ должен быть один: {ch!r}')
    x0, x1, y0, y1 = (int(m.group(i)) for i in range(2, 6))
    return ch, (min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1))


def group_items(items):
    """Разбить «фото / бокс / бокс / фото / бокс…» на группы по фото."""
    groups = []
    for it in items:
        if os.path.exists(it) or not os.path.exists(it) and ':' not in it:
            groups.append([it, []])
        else:
            if not groups:
                raise SystemExit(f'сначала нужно фото, потом боксы: {it!r}')
            groups[-1][1].append(it)
    for photo, specs in groups:
        if not specs:
            raise SystemExit(f'для {photo!r} не задано ни одного бокса')
    return groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('items', nargs='+',
                    help='фото, затем его боксы "символ:(x0,x1,y0,y1)"; можно несколько фото подряд')
    ap.add_argument('--out', required=True, help='каталог для JSON/PNG')
    ap.add_argument('--preview', action='store_true', help='сохранить PNG-превью')
    ap.add_argument('--zip', action='store_true', help='собрать pocherk-glyphs.zip')
    ap.add_argument('--pad', type=int, default=3, help='запас вокруг буквы, px')
    ap.add_argument('--xheight', type=float, default=None,
                    help='высота строчной на странице, px (по умолчанию — по самой букве)')
    ap.add_argument('--angle', type=float, default=None)
    ap.add_argument('--min-cover', type=float, default=0.85,
                    help='минимальное покрытие скелета трассой')
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    counters = {}
    manifest = []
    failed = []

    for photo, specs in group_items(args.items):
      page = Page(photo, angle=args.angle)
      for spec in specs:
        ch, box = parse_box(spec)
        g, info = page.glyph(ch, box, pad=args.pad, xheight=args.xheight)
        if g is None:
            failed.append((spec, info.get('reason', 'нет траектории')))
            print(f'FAIL {spec}: {info.get("reason")}')
            continue
        counters[ch] = counters.get(ch, 0) + 1
        variant = counters[ch]
        name = file_stem(ch, variant)
        path = os.path.join(args.out, f'{name}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(g, f, ensure_ascii=False, indent=1)
        ok = info.get('cover', 0) >= args.min_cover
        print(json.dumps({
            'file': os.path.basename(path), 'char': ch, 'variant': variant,
            'points': len(g['path']), 'cover': info.get('cover'),
            'xheight_px': info.get('xheight_px'), 'box': box,
            'quality': 'ok' if ok else 'LOW (проверить глазами)',
        }, ensure_ascii=False))
        manifest.append({'file': f'{name}.json', 'char': ch, 'variant': variant,
                         'box': box, 'cover': info.get('cover')})

        if args.preview:
            crop = page.crop(box, args.pad + 3)
            z = 420 / max(1, crop.shape[0])
            thumb = cv2.resize(crop, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
            vis = draw_glyph(g, 420)
            out = np.full((430, thumb.shape[1] + 430, 3), 255, np.uint8)
            out[:thumb.shape[0], :thumb.shape[1]] = thumb
            out[:420, thumb.shape[1] + 10:] = vis
            cv2.putText(out, f'{name}  cover={info.get("cover")}',
                        (3, 424), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 180), 1)
            cv2.imwrite(os.path.join(args.out, f'{name}.png'), out)

    if args.zip and manifest:
        zpath = os.path.join(args.out, 'pocherk-glyphs.zip')
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
            for m in manifest:
                z.write(os.path.join(args.out, m['file']), f"symbols/{m['file']}")
            z.writestr('manifest.json', json.dumps({
                'schema': 1, 'app': 'hand-written (ocr import)',
                'canvas': {'width': 600, 'height': 600},
                'symbols': [{'file': m['file'], 'char': m['char'],
                             'variant': m['variant']} for m in manifest],
            }, ensure_ascii=False, indent=2))
        print(json.dumps({'zip': zpath}, ensure_ascii=False))

    if failed:
        print(json.dumps({'failed': failed}, ensure_ascii=False))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
