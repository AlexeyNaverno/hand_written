import { useEffect, useRef, type ChangeEvent } from 'react';
import { ALL_CHARS } from '../core/charset';
import { slotId, type GlyphData } from '../core/glyph';

interface Props {
  glyphs: Record<string, GlyphData>;
  variants: number;
  importing: boolean;
  message: string;
  onImportFiles: (files: File[]) => void;
  onClearVariant: (variant: number) => void;
  onClose: () => void;
}

export function LibraryPanel({ glyphs, variants, importing, message, onImportFiles, onClearVariant, onClose }: Props) {
  const folderInput = useRef<HTMLInputElement>(null);
  const filesInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // Non-standard directory picker supported by Chromium-based browsers.
    folderInput.current?.setAttribute('webkitdirectory', '');
    folderInput.current?.setAttribute('directory', '');
  }, []);

  const onChoose = (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = '';
    if (files.length) onImportFiles(files);
  };

  const filledForVariant = (variant: number) =>
    ALL_CHARS.filter((char) => Boolean(glyphs[slotId(char, variant)])).length;

  return (
    <div className="overlay">
      <div className="overlay-card wide library-card">
        <div className="overlay-head">
          <strong>Импорт и очистка вариантов</strong>
          <button onClick={onClose} aria-label="Закрыть">✕</button>
        </div>

        <section className="library-section">
          <h3>Импорт папки автора</h3>
          <p className="hint">
            Выберите одну папку автора с JSON-файлами. Импортируются все распознанные глифы;
            номер в имени файла задаёт вариант. Остальные символы и варианты не меняются.
          </p>
          <div className="library-actions">
            <button className="primary" disabled={importing} onClick={() => folderInput.current?.click()}>
              {importing ? 'Читаю JSON…' : 'Выбрать папку'}
            </button>
            <button disabled={importing} onClick={() => filesInput.current?.click()}>
              Выбрать JSON-файлы…
            </button>
          </div>
          <input ref={folderInput} className="hidden-file-input" type="file" multiple accept=".json,application/json" onChange={onChoose} />
          <input ref={filesInput} className="hidden-file-input" type="file" multiple accept=".json,application/json" onChange={onChoose} />
          <p className="hint">
            При совпадении символа и номера приложение спросит подтверждение перед заменой. Файлы с неверным форматом будут пропущены.
          </p>
          {message && <p className="library-message" role="status">{message}</p>}
        </section>

        <section className="library-section">
          <h3>Очистить вариант целиком</h3>
          <p className="hint">Удаляются глифы выбранного номера варианта для всех 151 символа. Остальные варианты сохраняются.</p>
          <div className="variant-clear-list">
            {Array.from({ length: variants }, (_, index) => index + 1).map((variant) => {
              const filled = filledForVariant(variant);
              return (
                <div className="variant-clear-row" key={variant}>
                  <span>Вариант {variant}: {filled}/{ALL_CHARS.length}</span>
                  <button className="danger" disabled={!filled || importing} onClick={() => onClearVariant(variant)}>
                    Очистить вариант {variant}
                  </button>
                </div>
              );
            })}
          </div>
        </section>

        <div className="overlay-actions">
          <button onClick={onClose}>Готово</button>
        </div>
      </div>
    </div>
  );
}
