import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

const repoRoot = fileURLToPath(new URL('..', import.meta.url))
const sourceDirectory = fileURLToPath(new URL('./src', import.meta.url))
const PRIMARY_FONT_FILE = /ibm-plex-sans-latin-400-normal-[\w-]+\.woff2$/

function preloadPrimaryFont(): Plugin {
  return {
    name: 'preload-primary-font',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(_html, context) {
        const fontFile = Object.keys(context.bundle ?? {}).find((fileName) => PRIMARY_FONT_FILE.test(fileName))
        if (fontFile === undefined) {
          return []
        }
        return [
          {
            tag: 'link',
            attrs: { rel: 'preload', as: 'font', type: 'font/woff2', href: `/${fontFile}`, crossorigin: '' },
            injectTo: 'head',
          },
        ]
      },
    },
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), preloadPrimaryFont()],
  envDir: repoRoot,
  resolve: {
    alias: {
      '@': sourceDirectory,
    },
  },
  server: {
    port: 5173,
    strictPort: true,
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    setupFiles: ['./src/test/setup.ts'],
  },
})
