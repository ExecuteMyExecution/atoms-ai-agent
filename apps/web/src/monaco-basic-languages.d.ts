// monaco-editor ships no declarations for the individual basic-languages grammars; they are
// imported directly so their Monarch definitions register synchronously (see MonacoEditor).
declare module 'monaco-editor/esm/vs/basic-languages/*' {
  import type { languages } from 'monaco-editor'

  export const conf: languages.LanguageConfiguration
  export const language: languages.IMonarchLanguage
}
