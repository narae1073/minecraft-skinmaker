import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// The photo-to-skin page keeps its own dark Minecraft look. It is a separate
// entry (loaded only on /photo) so its global styles never reach the outfit site.
export function mount(root) {
  document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', 'dark')
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', '#14100c')
  document.title = '사진으로 스킨 만들기 · 스킨메이커'
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}
