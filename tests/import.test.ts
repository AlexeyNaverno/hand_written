import { describe, expect, it } from 'vitest';
import { strokeToGlyph, slotId } from '../src/core/glyph';
import { parseGlyphImport } from '../src/core/glyphImport';

const glyphJson = (char = 'а') => JSON.stringify(strokeToGlyph(char, Array.from({ length: 12 }, (_, i) => ({ x: 100 + i, y: 200 + i }))));
const jsonFile = (name: string, char = 'а') => new File([glyphJson(char)], name, { type: 'application/json' });

function withRelativePath(file: File, relativePath: string): File {
  Object.defineProperty(file, 'webkitRelativePath', { value: relativePath });
  return file;
}

describe('glyph folder import', () => {
  it('imports correctly named glyphs to their matching character/variant slots', async () => {
    const result = await parseGlyphImport([
      jsonFile('а_1.json'),
      jsonFile('загл_а_2.json', 'А'),
      jsonFile('digit_5_1.json', '5'),
    ], 4);

    expect(Object.keys(result.glyphs).sort()).toEqual([slotId('5', 1), slotId('А', 2), slotId('а', 1)].sort());
    expect(result.glyphs[slotId('А', 2)].char).toBe('А');
    expect(result.issues).toEqual([]);
  });

  it('skips variants outside configured queue and malformed JSON', async () => {
    const bad = new File(['not json'], 'б_1.json', { type: 'application/json' });
    const result = await parseGlyphImport([jsonFile('а_2.json'), bad], 1);
    expect(result.glyphs).toEqual({});
    expect(result.issues).toHaveLength(2);
  });

  it('rejects a glyph whose embedded character does not match its filename', async () => {
    const result = await parseGlyphImport([jsonFile('б_1.json', 'а')], 4);
    expect(result.glyphs).toEqual({});
    expect(result.issues[0].reason).toMatch(/символ в файле не совпадает/);
  });

  it('accepts multiple JSON files from the same selected author folder', async () => {
    const first = withRelativePath(jsonFile('а_1.json'), 'w_3/а_1.json');
    const second = withRelativePath(jsonFile('digit_5_1.json', '5'), 'w_3/digit_5_1.json');
    const result = await parseGlyphImport([first, second], 4);
    expect(Object.keys(result.glyphs)).toHaveLength(2);
    expect(result.issues).toEqual([]);
  });

  it('requires files with relative paths to come from one flat author folder', async () => {
    const one = withRelativePath(jsonFile('а_1.json'), 'w_0/а_1.json');
    const two = withRelativePath(jsonFile('б_1.json', 'б'), 'w_1/б_1.json');
    const result = await parseGlyphImport([one, two], 4);
    expect(result.glyphs).toEqual({});
    expect(result.issues[0].reason).toMatch(/одну папку автора/);
  });

  it('does not import a duplicated slot twice', async () => {
    const result = await parseGlyphImport([jsonFile('а_1.json'), jsonFile('а_1.json')], 4);
    expect(result.glyphs).toEqual({});
    expect(result.issues).toHaveLength(1);
    expect(result.issues[0].reason).toMatch(/повторяется/);
  });
});
