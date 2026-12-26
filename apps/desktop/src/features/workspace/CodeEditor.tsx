import { useEffect, useRef } from "react";
import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { css } from "@codemirror/lang-css";
import { javascript } from "@codemirror/lang-javascript";
import { json } from "@codemirror/lang-json";
import { markdown } from "@codemirror/lang-markdown";
import { python } from "@codemirror/lang-python";
import { rust } from "@codemirror/lang-rust";
import { bracketMatching, indentOnInput } from "@codemirror/language";
import { EditorState, Transaction, type Extension } from "@codemirror/state";
import { oneDark } from "@codemirror/theme-one-dark";
import {
  EditorView,
  highlightActiveLine,
  highlightActiveLineGutter,
  keymap,
  lineNumbers,
} from "@codemirror/view";

interface CodeEditorProps {
  filePath: string;
  value: string;
  onChange: (nextValue: string) => void;
  onSave?: () => void;
  readOnly?: boolean;
}

function languageForPath(filePath: string): Extension[] {
  const lower = filePath.toLowerCase();
  if (lower.endsWith(".ts") || lower.endsWith(".tsx") || lower.endsWith(".mts") || lower.endsWith(".cts")) {
    return [javascript({ typescript: true, jsx: lower.endsWith(".tsx") })];
  }
  if (lower.endsWith(".js") || lower.endsWith(".jsx") || lower.endsWith(".mjs") || lower.endsWith(".cjs")) {
    return [javascript({ jsx: lower.endsWith(".jsx") })];
  }
  if (lower.endsWith(".py") || lower.endsWith(".pyi")) return [python()];
  if (lower.endsWith(".rs")) return [rust()];
  if (lower.endsWith(".json")) return [json()];
  if (lower.endsWith(".md") || lower.endsWith(".markdown")) return [markdown()];
  if (lower.endsWith(".css")) return [css()];
  return [];
}

const kilnTheme = EditorView.theme({
  "&": {
    height: "100%",
    backgroundColor: "#121110",
    color: "#F3EFEA",
    fontSize: "13px",
    fontFamily: "'IBM Plex Mono', monospace",
  },
  ".cm-gutters": {
    backgroundColor: "#1A1816",
    color: "#8E877F",
    borderRight: "1px solid #2E2A26",
  },
  ".cm-activeLine": {
    backgroundColor: "rgba(249, 115, 22, 0.08)",
  },
  ".cm-activeLineGutter": {
    backgroundColor: "#23201D",
    color: "#F3EFEA",
  },
  ".cm-cursor": {
    borderLeftColor: "#F97316",
  },
});

export function CodeEditor({
  filePath,
  value,
  onChange,
  onSave,
  readOnly = false,
}: CodeEditorProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const viewRef = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);
  const onSaveRef = useRef(onSave);

  useEffect(() => {
    onChangeRef.current = onChange;
    onSaveRef.current = onSave;
  }, [onChange, onSave]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const extensions: Extension[] = [
      lineNumbers(),
      highlightActiveLine(),
      highlightActiveLineGutter(),
      history(),
      indentOnInput(),
      bracketMatching(),
      oneDark,
      kilnTheme,
      ...languageForPath(filePath),
      EditorState.readOnly.of(readOnly),
      EditorView.contentAttributes.of({ "aria-label": `Code editor for ${filePath}` }),
      keymap.of([
        {
          key: "Mod-s",
          preventDefault: true,
          run: () => {
            onSaveRef.current?.();
            return true;
          },
        },
        ...defaultKeymap,
        ...historyKeymap,
      ]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged) {
          onChangeRef.current(update.state.doc.toString());
        }
      }),
    ];

    const state = EditorState.create({
      doc: value,
      extensions,
    });
    const view = new EditorView({ state, parent: host });
    viewRef.current = view;

    return () => {
      view.destroy();
      viewRef.current = null;
    };
    // Recreate editor when filePath or readOnly changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filePath, readOnly]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    const currentDoc = view.state.doc.toString();
    if (currentDoc !== value) {
      view.dispatch({
        changes: { from: 0, to: currentDoc.length, insert: value },
        annotations: Transaction.addToHistory.of(false),
      });
    }
  }, [value]);

  return (
    <div
      ref={hostRef}
      className="h-full min-h-[220px] w-full overflow-hidden rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)]"
    />
  );
}
