'use client';

import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands';
import { python } from '@codemirror/lang-python';
import {
  bracketMatching,
  HighlightStyle,
  indentOnInput,
  indentUnit,
  syntaxHighlighting,
} from '@codemirror/language';
import { EditorState, StateEffect, StateField } from '@codemirror/state';
import {
  Decoration,
  type DecorationSet,
  drawSelection,
  EditorView,
  highlightActiveLine,
  highlightActiveLineGutter,
  keymap,
  lineNumbers,
} from '@codemirror/view';
import { tags } from '@lezer/highlight';
import { useEffect, useRef } from 'react';

const theme = EditorView.theme({
  '&': { height: '100%', fontSize: '14px', color: 'var(--foreground)' },
  '&.cm-focused': { outline: 'none' },
  '.cm-scroller': { fontFamily: 'var(--font-geist-mono)', lineHeight: '1.6' },
  '.cm-content': { caretColor: 'var(--foreground)', padding: '12px 0' },
  '.cm-cursor': { borderLeftColor: 'var(--foreground)' },
  '.cm-gutters': { backgroundColor: 'transparent', color: 'var(--muted)', border: 'none' },
  '.cm-activeLine, .cm-activeLineGutter': { backgroundColor: 'var(--item-hover)' },
  '.cm-selectionBackground, &.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground':
    { backgroundColor: 'var(--primary-light)' },
  '.cm-activeLine': { backgroundColor: 'color-mix(in srgb, var(--item-hover) 60%, transparent)' },
  '.cm-mentioned': { backgroundColor: 'var(--warning-bg)' },
});

const colours = syntaxHighlighting(
  HighlightStyle.define([
    { tag: [tags.keyword, tags.operatorKeyword, tags.modifier], color: 'var(--primary)' },
    { tag: [tags.string, tags.special(tags.string)], color: 'var(--success)' },
    { tag: [tags.number, tags.bool, tags.null], color: 'var(--warning)' },
    { tag: tags.comment, color: 'var(--muted)', fontStyle: 'italic' },
    { tag: tags.definition(tags.function(tags.variableName)), fontWeight: '600' },
  ]),
);

const mention = StateEffect.define<number[]>();
const mentionedLines = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(marks, { changes, effects, newDoc }) {
    const lines = effects.find((effect) => effect.is(mention))?.value as number[] | undefined;
    if (!lines) return marks.map(changes);
    return Decoration.set(
      lines.map((line) => Decoration.line({ class: 'cm-mentioned' }).range(newDoc.line(line).from)),
      true,
    );
  },
  provide: (field) => EditorView.decorations.from(field),
});

/** The backend takes no longer program. */
const MAX_CODE_CHARS = 20_000;

/** A Python editor without suggestions, as in a real coding round. `value` is only read when it is created. */
export default function CodeEditor({
  value,
  label,
  mentioned,
  onChange,
}: {
  value: string;
  label: string;
  /** Line numbers the interviewer talks about. */
  mentioned: number[];
  onChange: (code: string) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const start = useRef({ value, label });
  const changed = useRef(onChange);
  useEffect(() => {
    changed.current = onChange;
  });

  useEffect(() => {
    const editor = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc: start.current.value,
        extensions: [
          lineNumbers(),
          highlightActiveLine(),
          highlightActiveLineGutter(),
          history(),
          drawSelection(),
          indentUnit.of('    '),
          indentOnInput(),
          bracketMatching(),
          python(),
          colours,
          theme,
          mentionedLines,
          EditorState.changeFilter.of(({ newDoc }) => newDoc.length <= MAX_CODE_CHARS),
          EditorView.contentAttributes.of({ 'aria-label': start.current.label }),
          // Escape, then Tab leaves the editor (CodeMirror's own rule for keyboards).
          keymap.of([...defaultKeymap, ...historyKeymap, indentWithTab]),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) changed.current(update.state.doc.toString());
          }),
        ],
      }),
    });
    view.current = editor;
    return () => editor.destroy();
  }, []);

  const lines = mentioned.join(',');
  useEffect(() => {
    const editor = view.current;
    if (!editor) return;
    const { doc } = editor.state;
    const found = lines
      .split(',')
      .map(Number)
      .filter((line) => line >= 1 && line <= doc.lines);
    editor.dispatch({
      effects: [
        mention.of(found),
        ...(found.length ? [EditorView.scrollIntoView(doc.line(found[0]).from)] : []),
      ],
    });
  }, [lines]);

  return <div ref={host} className="h-full min-h-0 overflow-hidden" />;
}
