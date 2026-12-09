import { ALL_CHARS, parseStem } from './charset';
import { METRICS, type Anchors, type GlyphData, type Point, slotId } from './glyph';

export interface ImportIssue {
  file: string;
  reason: string;
}

export interface GlyphImportResult {
  glyphs: Record<string, GlyphData>;
  issues: ImportIssue[];
  jsonFiles: number;
}

const isPoint = (value: unknown): value is Point => {
  if (!value || typeof value !== 'object') return false;
  const point = value as Record<string, unknown>;
  return typeof point.x === 'number' && Number.isFinite(point.x) &&
    typeof point.y === 'number' && Number.isFinite(point.y);
};

function isAnchors(value: unknown): value is Anchors {
  if (!value || typeof value !== 'object') return false;
  const anchors = value as Record<string, unknown>;
  for (const end of ['entry', 'exit'] as const) {
    const pair = anchors[end];
    if (!pair || typeof pair !== 'object') return false;
    const points = pair as Record<string, unknown>;
    if (!isPoint(points.main) || !isPoint(points.handle)) return false;
  }
  return true;
}

function isGlyph(value: unknown, expectedChar: string): value is GlyphData {
  if (!value || typeof value !== 'object') return false;
  const glyph = value as Record<string, unknown>;
  if (glyph.char !== expectedChar) return false;
  if (!glyph.metrics || typeof glyph.metrics !== 'object') return false;
  const metrics = glyph.metrics as Record<string, unknown>;
  if (metrics.topLineY !== METRICS.topLineY || metrics.baselineY !== METRICS.baselineY ||
      metrics.canvasWidth !== METRICS.canvasWidth || metrics.canvasHeight !== METRICS.canvasHeight) return false;
  if (!Array.isArray(glyph.path) || glyph.path.length < 6 || glyph.path.length > 250 ||
      !glyph.path.every(isPoint)) return false;
  return isAnchors(glyph.anchors);
}

/**
 * Parse one selected author folder (or a batch of JSON files) and validate each
 * glyph against the app's file naming and current JSON schema. Invalid files
 * and variants outside the configured range are reported, not imported.
 */
export async function parseGlyphImport(files: File[], variants: number): Promise<GlyphImportResult> {
  const glyphs: Record<string, GlyphData> = {};
  const issues: ImportIssue[] = [];
  const jsonFiles = files.filter((file) => file.name.toLowerCase().endsWith('.json'));

  const relativePaths = jsonFiles
    .map((file) => (file as File & { webkitRelativePath?: string }).webkitRelativePath)
    .filter((path): path is string => Boolean(path));
  if (relativePaths.length) {
    const directories = new Set(relativePaths.map((path) => path.split('/').slice(0, -1).join('/')));
    const hasNestedFiles = relativePaths.some((path) => path.split('/').filter(Boolean).length !== 2);
    if (directories.size > 1 || hasNestedFiles) {
      return {
        glyphs,
        jsonFiles: jsonFiles.length,
        issues: [{ file: '', reason: 'Выберите одну папку автора: JSON должны лежать прямо в ней, а не во вложенных папках.' }],
      };
    }
  }

  const seen = new Set<string>();
  for (const file of jsonFiles) {
    const parsed = parseStem(file.name);
    if (!parsed || !ALL_CHARS.includes(parsed.char)) {
      issues.push({ file: file.name, reason: 'Имя файла не распознано как глиф приложения.' });
      continue;
    }
    if (parsed.variant < 1 || parsed.variant > variants) {
      issues.push({ file: file.name, reason: `Вариант ${parsed.variant} не входит в текущие настройки (1–${variants}).` });
      continue;
    }
    const key = slotId(parsed.char, parsed.variant);
    if (seen.has(key)) {
      delete glyphs[key];
      issues.push({ file: file.name, reason: 'В выбранной папке повторяется этот символ и вариант; дубликат не импортирован.' });
      continue;
    }
    seen.add(key);
    try {
      const value: unknown = JSON.parse(await file.text());
      if (!isGlyph(value, parsed.char)) {
        issues.push({ file: file.name, reason: 'JSON не соответствует формату глифа приложения или символ в файле не совпадает с именем.' });
        continue;
      }
      glyphs[key] = value;
    } catch {
      issues.push({ file: file.name, reason: 'Не удалось прочитать JSON.' });
    }
  }

  return { glyphs, issues, jsonFiles: jsonFiles.length };
}
