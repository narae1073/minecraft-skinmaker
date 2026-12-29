import { i18n } from './i18n/index.js'

// English locale (2026-12-04): translated where it is shown (see i18n/engine.js).
i18n.start()
window.skinmakerI18n = i18n

// Two pages with two looks (2026-12-11): the outfit site, and the older photo
// converter on /photo. Each is its own chunk with its own CSS, and the two link
// to each other with full page loads, so neither page's styles leak into the other.
const root = document.getElementById('root')
const path = window.location.pathname
const photo = path === '/photo' || path.startsWith('/photo/')
// Each page's own heading font, asked for before its CSS arrives.
const font = document.createElement('link')
Object.assign(font, { rel: 'preload', as: 'font', type: 'font/woff2', crossOrigin: 'anonymous',
  href: photo ? '/fonts/NeoDunggeunmo.woff2' : '/fonts/GasoekOne-core.woff2' })
document.head.append(font)
// Two loaders, not `photo ? import(a) : import(b)`: the minifier may fold that into
// one preload call, and the page then loads without its CSS (2026-12-29). The
// build checks this (vite.config.js, entryKeepsCss).
const pages = {
  photo: () => import('./photoMain.jsx').then((m) => m.mount(root)),
  site: () => import('./site/main.jsx').then((m) => m.mount(root)),
}
pages[photo ? 'photo' : 'site']()
