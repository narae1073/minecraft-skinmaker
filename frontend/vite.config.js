import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// Second agent/worktree: VITE_API_TARGET=http://localhost:8002 npm run dev
const apiTarget = globalThis.process?.env?.VITE_API_TARGET || 'http://localhost:8001'

// The entry must name the stylesheet of both pages it can start; without it a page
// renders unstyled and nothing else fails.
function entryKeepsCss() {
  return {
    name: 'entry-keeps-css',
    apply: 'build',
    writeBundle(_options, bundle) {
      const entry = Object.values(bundle).find((c) => c.type === 'chunk' && c.isEntry)
      const sheets = Object.keys(bundle).filter((f) => /\/(main|photoMain)-[^/]+\.css$/.test(f))
      const lost = sheets.filter((f) => !entry.code.includes(f))
      if (sheets.length !== 2 || lost.length) {
        this.error(`the entry does not load every page's CSS (found ${sheets.join(', ')}; not loaded: ${lost.join(', ') || 'none'})`)
      }
    },
  }
}

export default defineConfig({
  plugins: [react(), entryKeepsCss()],
  test: {
    environment: 'node',
    include: ['src/**/*.test.{js,jsx}'],
  },
  build: {
    rollupOptions: {
      output: {
        // three.js is only needed once a result card/editor opens; keep it out of
        // the entry chunk so the first paint stays small.
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined
          if (id.includes('three') || id.includes('@react-three')) return 'three'
          if (id.includes('react') || id.includes('scheduler')) return 'react'
          return undefined
        },
      },
    },
  },
  server: {
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
      '/static': {
        target: apiTarget,
        changeOrigin: true,
      }
    }
  }
})
