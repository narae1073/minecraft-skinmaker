// The page's one translator (English locale, 2026-12-04); see engine.js.
import { createI18n } from './engine.js'
import { WEB_DICT, WEB_PATTERNS } from './en.js'
import { SERVER_DICT, SERVER_PATTERNS } from './server_en.js'

export const i18n = createI18n({
  dict: { ...SERVER_DICT, ...WEB_DICT },
  patterns: [...SERVER_PATTERNS, ...WEB_PATTERNS],
})
