import { useEffect, useState } from 'react'
import { i18n } from '../i18n/index.js'

// 한국어 / English switch. Names the OTHER language; skipped by the translator.
export default function LangToggle() {
  const [lang, setLang] = useState(i18n.lang)
  useEffect(() => i18n.onChange(setLang), [])
  const next = lang === 'en' ? 'ko' : 'en'
  return (
    <button
      type="button"
      className="lang-toggle"
      data-i18n-skip=""
      lang={next}
      aria-label={next === 'en' ? 'Switch to English' : '한국어로 보기'}
      onClick={() => i18n.setLang(next)}
    >
      {next === 'en' ? 'English' : '한국어'}
    </button>
  )
}
