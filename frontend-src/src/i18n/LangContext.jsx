/**
 * Language context.
 *
 * Holds the current language, exposes t(), and — importantly — sets `lang` and
 * `dir` on <html>. That `dir` attribute is what makes the whole layout flip for
 * Hebrew: the CSS uses logical properties (margin-inline-start, text-align:
 * start, border-inline-start), so the browser mirrors everything without a
 * single RTL-specific rule.
 */

import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { LANGUAGES, translate } from './strings'

const STORAGE_KEY = 'ym_lang'
const LangContext = createContext(null)

function initialLang() {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved && LANGUAGES[saved]) return saved

  // Fall back to the browser's preference before defaulting to English.
  const browser = navigator.language?.slice(0, 2)
  return LANGUAGES[browser] ? browser : 'en'
}

export function LangProvider({ children }) {
  const [lang, setLangState] = useState(initialLang)

  const dir = LANGUAGES[lang].dir

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = dir
  }, [lang, dir])

  const setLang = useCallback((next) => {
    if (!LANGUAGES[next]) return
    localStorage.setItem(STORAGE_KEY, next)
    setLangState(next)
  }, [])

  // Bound to `lang`, so every component re-renders when the language changes.
  const t = useCallback(
    (key, values) => translate(lang, key, values),
    [lang]
  )

  return (
    <LangContext.Provider value={{ lang, dir, setLang, t, languages: LANGUAGES }}>
      {children}
    </LangContext.Provider>
  )
}

export function useLang() {
  const ctx = useContext(LangContext)
  if (!ctx) throw new Error('useLang must be used inside <LangProvider>')
  return ctx
}

/** Shorthand for the common case. */
export function useT() {
  return useLang().t
}
