import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { i18n } from './i18n/index.js'

// English locale (2026-12-04): translated where it is shown (see i18n/engine.js).
i18n.start()
window.skinmakerI18n = i18n

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
