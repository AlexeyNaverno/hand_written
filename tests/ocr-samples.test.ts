/**
 * Глифы, полученные OCR-конвейером из фото конспекта (tools/ocr), должны
 * без правок приниматься приложением: тем же кодом раскладки и печати.
 *
 * Этот тест — «приёмочный»: он читает samples/glyph-a/*.json и проверяет
 * формат, допустимые значения и пригодность для «Листа».
 */
import { describe, expect, it } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import {
  DEFAULT_SHEET,
  cleanText,
  layoutPages,
  tokenize,
  type SheetSettings,
} from '../src/core/sheet';
import { CANVAS_H, CANVAS_W, METRICS, MAX_PATH_POINTS, MIN_RAW_POINTS, type GlyphData } from '../src/core/glyph';
import { parseStem } from '../src/core/charset';

const DIR = join(__dirname, '..', 'samples', 'glyph-a');
const files = readdirSync(DIR).filter((f) => f.endsWith('.json'));

const load = (f: string): GlyphData => JSON.parse(readFileSync(join(DIR, f), 'utf8'));

describe('глифы из OCR: формат совпадает с приложением', () => {
  it('в samples есть хотя бы три варианта «а»', () => {
    expect(files.length).toBeGreaterThanOrEqual(3);
  });

  it.each(files)('%s — корректный GlyphData', (f) => {
    const g = load(f);
    expect(g.char).toBe('а');
    expect(g.metrics).toEqual(METRICS);
    expect(g.path.length).toBeGreaterThanOrEqual(MIN_RAW_POINTS);
    expect(g.path.length).toBeLessThanOrEqual(MAX_PATH_POINTS);

    for (const p of g.path) {
      expect(Number.isFinite(p.x)).toBe(true);
      expect(Number.isFinite(p.y)).toBe(true);
      // координаты с шагом 0.1 и внутри холста
      expect(Math.round(p.x * 10) / 10).toBe(p.x);
      expect(Math.round(p.y * 10) / 10).toBe(p.y);
      expect(p.x).toBeGreaterThanOrEqual(0);
      expect(p.x).toBeLessThanOrEqual(CANVAS_W);
      expect(p.y).toBeGreaterThanOrEqual(0);
      expect(p.y).toBeLessThanOrEqual(CANVAS_H);
    }

    for (const kind of ['entry', 'exit'] as const) {
      const a = g.anchors[kind];
      for (const key of ['main', 'handle'] as const) {
        expect(a[key].x).toBeGreaterThanOrEqual(0);
        expect(a[key].x).toBeLessThanOrEqual(CANVAS_W);
        expect(a[key].y).toBeGreaterThanOrEqual(0);
        expect(a[key].y).toBeLessThanOrEqual(CANVAS_H);
      }
    }
  });

  it('для кириллицы вход — начало, выход — конец штриха', () => {
    for (const f of files) {
      const g = load(f);
      expect(g.anchors.entry.main).toEqual(g.path[0]);
      expect(g.anchors.exit.main).toEqual(g.path[g.path.length - 1]);
    }
  });

  it('буква укладывается в поле: тело — в центральной клетке', () => {
    for (const f of files) {
      const g = load(f);
      const ys = g.path.map((p) => p.y);
      const minY = Math.min(...ys);
      const maxY = Math.max(...ys);
      // нижняя точка — рядом с базовой линией (строчная без выносов)
      expect(Math.abs(maxY - METRICS.baselineY)).toBeLessThan(12);
      // верх — на верхней линии центральной клетки (x-height = 200)
      expect(Math.abs(minY - METRICS.topLineY)).toBeLessThan(12);
    }
  });

  it('имена файлов парсятся приложением (fileStem/parseStem)', () => {
    for (const f of files) {
      const parsed = parseStem(f.replace(/\.json$/, ''));
      expect(parsed).not.toBeNull();
      expect(parsed!.char).toBe('а');
      // три варианта — это разные имена (а_1, а_2, а_3)
      expect(new Set(files.map((f) => parseStem(f.replace(/\.json$/, ''))!.variant)).size).toBe(files.length);
    }
  });

  it('«Лист» раскладывает текст всеми тремя вариантами', () => {
    const variants = files.map(load);
    const library = new Map<string, GlyphData[]>([['а', variants]]);
    const settings: SheetSettings = { ...DEFAULT_SHEET };
    const text = cleanText('ааа аа а', new Set(library.keys()));
    const { pages } = layoutPages(tokenize(text), library, settings, () => 0.5);
    expect(pages.length).toBeGreaterThan(0);
    const placed = pages[0].glyphs;
    expect(placed.length).toBe(6);
    for (const pg of placed) {
      expect(pg.glyph.char).toBe('а');
      expect(Number.isFinite(pg.xMm)).toBe(true);
      expect(Number.isFinite(pg.baselineMm)).toBe(true);
    }
  });
});
