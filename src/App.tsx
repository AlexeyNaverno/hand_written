import { useEffect, useMemo, useRef, useState } from 'react';
import { ALL_CHARS, GROUPS, fileStem } from './core/charset';
import { batchSlots, buildQueue, fieldMm, mmToPx, slotId, type GlyphData, type Slot } from './core/glyph';
import { clearAllData, emptyState, loadState, saveState, saveStateNow, type AppState, type Settings } from './core/store';
import { buildZip, completeness } from './core/zip';
import { parseGlyphImport } from './core/glyphImport';
import { saveFile } from './platform';
import { CellCanvas } from './components/CellCanvas';
import { AnchorEditor } from './components/AnchorEditor';
import { SettingsPanel } from './components/SettingsPanel';
import { ProgressPanel } from './components/ProgressPanel';
import { SheetTab } from './components/SheetTab';
import { LibraryPanel } from './components/LibraryPanel';
import type { SheetSettings } from './core/sheet';

type View = 'write' | 'settings' | 'progress' | 'library';
type Tab = 'write' | 'sheet';

const groupOf = (ch: string) => {
  const g = GROUPS.find((gr) => gr.chars.includes(ch));
  return { id: g?.id ?? 'other', title: g?.title ?? 'Прочее' };
};

export function App() {
  const [state, setState] = useState<AppState>(() => emptyState());
  const [loaded, setLoaded] = useState(false);
  const [view, setView] = useState<View>('write');
  const [tab, setTab] = useState<Tab>('write');
  const [editorSlot, setEditorSlot] = useState<Slot | null>(null);
  const [status, setStatus] = useState('Нарисуйте букву одним штрихом: низ буквы — на нижней линии центральной клетки');
  const [exporting, setExporting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [libraryMessage, setLibraryMessage] = useState('');
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => {
    loadState().then((s) => {
      stateRef.current = s;
      setState(s);
      setLoaded(true);
    });
  }, []);

  const commit = (next: AppState) => {
    stateRef.current = next;
    setState(next);
    saveState(next);
  };

  const queue = useMemo(
    () => buildQueue(ALL_CHARS, groupOf, state.settings.variants),
    [state.settings.variants],
  );
  const done = useMemo(() => completeness(queue, state.glyphs), [queue, state.glyphs]);

  const batchSize = state.settings.cols * state.settings.rows;
  const cursor = Math.max(0, Math.min(state.cursor, Math.max(0, queue.length - 1)));
  const slots = batchSlots(queue, cursor, batchSize);
  // холст всегда квадратный: одинаковый округлённый размер по обеим сторонам
  const displayPx = Math.max(1, Math.round(mmToPx(fieldMm(state.settings.cellMm, state.settings.fieldCells))));
  const isLastScreen = cursor + batchSize >= queue.length;
  const firstSlot = slots[0];
  const lastSlot = slots[slots.length - 1];

  const onStroke = (slot: Slot, glyph: GlyphData) => {
    const s = stateRef.current;
    commit({ ...s, glyphs: { ...s.glyphs, [slotId(slot.char, slot.variant)]: glyph } });
    setStatus(`«${slot.char}», вариант ${slot.variant} — сохранено ✓`);
  };

  const onClear = (slot: Slot) => {
    const s = stateRef.current;
    const glyphs = { ...s.glyphs };
    delete glyphs[slotId(slot.char, slot.variant)];
    commit({ ...s, glyphs });
    setStatus(`«${slot.char}», вариант ${slot.variant} — клетка очищена`);
  };

  const onClearScreen = () => {
    const s = stateRef.current;
    const glyphs = { ...s.glyphs };
    for (const slot of slots) delete glyphs[slotId(slot.char, slot.variant)];
    commit({ ...s, glyphs });
    setStatus('Все клетки на экране очищены');
  };

  const onImportFiles = async (files: File[]) => {
    setImporting(true);
    setLibraryMessage('Читаю выбранные JSON-файлы…');
    try {
      const current = stateRef.current;
      const result = await parseGlyphImport(files, current.settings.variants);
      const entries = Object.entries(result.glyphs);
      if (!entries.length) {
        const details = result.issues.slice(0, 2).map((issue) => issue.reason).join(' ');
        const message = `Не найдено подходящих глифов.${details ? ` ${details}` : ''}`;
        setStatus(message);
        setLibraryMessage(message);
        return;
      }

      const replaced = entries.filter(([key]) => Boolean(stateRef.current.glyphs[key])).length;
      if (replaced && !window.confirm(`Будет импортировано ${entries.length} глифов; ${replaced} существующих слотов будут заменены. Продолжить?`)) {
        setStatus('Импорт отменён; существующие данные не изменены.');
        setLibraryMessage('Импорт отменён; существующие данные не изменены.');
        return;
      }

      const latest = stateRef.current;
      const next: AppState = { ...latest, glyphs: { ...latest.glyphs, ...result.glyphs } };
      commit(next);
      await saveStateNow(next);
      const skipped = result.issues.length;
      const message = `Импортировано ${entries.length} глифов${replaced ? `, заменено ${replaced}` : ''}${skipped ? `; пропущено файлов: ${skipped}` : ''}.`;
      setStatus(message);
      setLibraryMessage(message);
    } catch (err) {
      const message = `Ошибка импорта: ${err instanceof Error ? err.message : String(err)}`;
      setStatus(message);
      setLibraryMessage(message);
    } finally {
      setImporting(false);
    }
  };

  const onClearVariant = async (variant: number) => {
    const s = stateRef.current;
    const keys = ALL_CHARS.map((char) => slotId(char, variant));
    const filled = keys.filter((key) => Boolean(s.glyphs[key]));
    if (!filled.length) return;
    if (!window.confirm(`Удалить ${filled.length} глифов варианта ${variant} для всех символов? Остальные варианты останутся.`)) return;
    const glyphs = { ...s.glyphs };
    for (const key of keys) delete glyphs[key];
    const next = { ...s, glyphs };
    commit(next);
    await saveStateNow(next);
    const message = `Вариант ${variant} очищен: удалено ${filled.length} глифов.`;
    setStatus(message);
    setLibraryMessage(message);
  };

  const onNext = () => {
    const s = stateRef.current;
    // сохранение именно по нажатию «Следующий» — немедленно и надёжно
    void saveStateNow(s).then(() => {
      if (isLastScreen) {
        setStatus(
          done.complete
            ? 'Все символы заполнены! Можно экспортировать ZIP.'
            : `Последний экран сохранён. Осталось заполнить: ${done.missing.length}. Откройте «Обзор», чтобы перейти к пропущенным.`,
        );
      } else {
        setStatus('Сохранено ✓. Следующий экран.');
      }
    });
    if (!isLastScreen) commit({ ...s, cursor: cursor + batchSize });
  };

  const onBack = () => {
    const s = stateRef.current;
    void saveStateNow(s);
    commit({ ...s, cursor: Math.max(0, cursor - batchSize) });
    setStatus('Сохранено ✓. Предыдущий экран — варианты можно перерисовать.');
  };

  const onJump = (slotIndex: number) => {
    const s = stateRef.current;
    void saveStateNow(s);
    commit({ ...s, cursor: Math.floor(slotIndex / batchSize) * batchSize });
    setView('write');
    setStatus('Переход к выбранному символу. Нарисованное можно перерисовать.');
  };

  const onSheet = (sheet: SheetSettings) => {
    const s = stateRef.current;
    commit({ ...s, sheet });
  };

  const onSettings = (settings: Settings) => {
    const s = stateRef.current;
    commit({ ...s, settings, cursor: Math.min(s.cursor, Math.max(0, queue.length - 1)) });
  };

  const onResetAll = () => {
    void clearAllData().then(() => {
      const s = stateRef.current;
      commit({ ...emptyState(), settings: s.settings, sheet: s.sheet });
      setView('write');
      setStatus('Все данные очищены. Начинаем сначала.');
    });
  };

  /** Экспорт одного глифа отдельным JSON — для проверки формата и функциональности. */
  const onExportOne = async (slot: Slot) => {
    const glyph = stateRef.current.glyphs[slotId(slot.char, slot.variant)];
    if (!glyph) return;
    const name = `${fileStem(slot.char, slot.variant)}.json`;
    const bytes = new TextEncoder().encode(JSON.stringify(glyph, null, 2));
    try {
      const msg = await saveFile(name, bytes, 'application/json');
      setStatus(msg);
    } catch (err) {
      setStatus(`Ошибка экспорта: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const onExport = async () => {
    if (!done.complete || exporting) return;
    setExporting(true);
    try {
      const bytes = buildZip(queue, stateRef.current.glyphs);
      const msg = await saveFile('pocherk-glyphs.zip', bytes, 'application/zip');
      setStatus(msg);
    } catch (err) {
      setStatus(`Ошибка экспорта: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setExporting(false);
    }
  };

  const editorGlyph = editorSlot ? state.glyphs[slotId(editorSlot.char, editorSlot.variant)] : null;

  if (!loaded) return <div className="loading">Загрузка…</div>;

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-title">
          <strong>Почерк — буквы</strong>
          <span>
            {done.filled}/{done.total}
            {done.complete ? ' · всё готово!' : ''}
          </span>
        </div>
        <nav className="tabs">
          <button className={tab === 'write' ? 'tab active' : 'tab'} onClick={() => setTab('write')}>
            Прописи
          </button>
          <button className={tab === 'sheet' ? 'tab active' : 'tab'} onClick={() => setTab('sheet')}>
            Лист
          </button>
        </nav>
        <div className="topbar-actions">
          <button onClick={() => setView('progress')}>Обзор</button>
          <button onClick={() => { setLibraryMessage(''); setView('library'); }}>Импорт / варианты</button>
          <button onClick={() => setView('settings')}>⚙</button>
          <button
            className="primary"
            disabled={!done.complete || exporting}
            title={done.complete ? 'Скачать ZIP со всеми глифами' : `Экспорт после заполнения всех символов (осталось ${done.missing.length})`}
            onClick={() => void onExport()}
          >
            {exporting ? 'Собираю…' : 'Экспорт ZIP'}
          </button>
        </div>
      </header>

      {tab === 'write' && <div className="progress-bar slim">
        <div style={{ width: `${done.total ? (done.filled / done.total) * 100 : 0}%` }} />
      </div>}

      {tab === 'sheet' ? (
        <SheetTab glyphs={state.glyphs} sheet={state.sheet} onChange={onSheet} />
      ) : (
        <>
      <main className="workspace">
        <p className="screen-info">
          {firstSlot && lastSlot
            ? `Экран: «${firstSlot.char}» (вар. ${firstSlot.variant}) — «${lastSlot.char}» (вар. ${lastSlot.variant}) · ${firstSlot.groupTitle} · слоты ${cursor + 1}–${cursor + slots.length} из ${queue.length}`
            : 'Очередь пуста'}
        </p>
        <div
          className="grid"
          style={{ gridTemplateColumns: `repeat(${state.settings.cols}, ${displayPx + 14}px)` }}
        >
          {slots.map((slot) => {
            const glyph = state.glyphs[slotId(slot.char, slot.variant)] ?? null;
            const hasGlyph = glyph !== null;
            return (
              <div key={slot.index} className={hasGlyph ? 'cell filled' : 'cell'} style={{ width: displayPx + 14 }}>
                <div className="cell-head" style={{ width: displayPx }}>
                  <span className="cell-label">
                    <b>{slot.char}</b>
                    {state.settings.variants > 1 && <span className="variant-badge">{slot.variant}</span>}
                  </span>
                </div>
                <CellCanvas
                  char={slot.char}
                  glyph={glyph}
                  displayPx={displayPx}
                  fieldCells={state.settings.fieldCells}
                  strokeWidth={state.settings.strokeWidth}
                  showGuides={state.settings.showGuides}
                  onStroke={(g) => onStroke(slot, g)}
                  onTooShort={() => setStatus('Слишком короткий штрих — нарисуйте букву одним движением')}
                />
                <div className="cell-actions" style={{ width: displayPx }}>
                  <button disabled={!hasGlyph} title="Скачать JSON этой буквы" onClick={() => void onExportOne(slot)}>
                    ⬇
                  </button>
                  <button disabled={!hasGlyph} title="Точки входа/выхода" onClick={() => setEditorSlot(slot)}>
                    ✎
                  </button>
                  <button disabled={!hasGlyph} title="Очистить клетку" onClick={() => onClear(slot)}>
                    ✕
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </main>

      <footer className="bottombar">
        <button disabled={cursor === 0} onClick={onBack}>
          ← Назад
        </button>
        <button onClick={onClearScreen}>Очистить экран</button>
        <button className="primary big" onClick={onNext}>
          {isLastScreen ? 'Сохранить' : 'Следующий →'}
        </button>
        <span className="status">{status}</span>
      </footer>
        </>
      )}

      {view === 'settings' && (
        <SettingsPanel settings={state.settings} onChange={onSettings} onResetAll={onResetAll} onClose={() => setView('write')} />
      )}
      {view === 'progress' && (
        <ProgressPanel
          queue={queue}
          glyphs={state.glyphs}
          completeness={done}
          variants={state.settings.variants}
          onJump={onJump}
          onClose={() => setView('write')}
        />
      )}
      {view === 'library' && (
        <LibraryPanel
          glyphs={state.glyphs}
          variants={state.settings.variants}
          importing={importing}
          message={libraryMessage}
          onImportFiles={(files) => void onImportFiles(files)}
          onClearVariant={(variant) => void onClearVariant(variant)}
          onClose={() => setView('write')}
        />
      )}
      {editorSlot && editorGlyph && (
        <AnchorEditor
          glyph={editorGlyph}
          displayPx={Math.min(Math.max(displayPx, 260), 420)}
          fieldCells={state.settings.fieldCells}
          strokeWidth={state.settings.strokeWidth}
          showGuides={state.settings.showGuides}
          onSave={(anchors) => {
            const s = stateRef.current;
            const glyph = { ...editorGlyph, anchors };
            void saveStateNow({ ...s, glyphs: { ...s.glyphs, [slotId(editorSlot.char, editorSlot.variant)]: glyph } });
            commit({ ...s, glyphs: { ...s.glyphs, [slotId(editorSlot.char, editorSlot.variant)]: glyph } });
            setEditorSlot(null);
            setStatus('Точки входа/выхода сохранены ✓');
          }}
          onClose={() => setEditorSlot(null)}
        />
      )}
    </div>
  );
}
