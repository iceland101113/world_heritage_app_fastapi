import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Plain multi-entry Vite build (no Rails). FastAPI renders the pages and
// reads `public/vite/.vite/manifest.json` to emit the <script>/<link> tags,
// or points them at this dev server when VITE_DEV_SERVER_URL is set.
const DEV_PORT = 3036

export default defineConfig({
  plugins: [vue()],
  base: '/vite/',
  publicDir: false,
  server: {
    port: DEV_PORT,
    strictPort: true,
    // Asset URLs inside CSS (e.g. bootstrap-icons fonts) must point at the
    // dev server, not at the FastAPI origin serving the page.
    origin: `http://localhost:${DEV_PORT}`,
  },
  build: {
    outDir: 'public/vite',
    emptyOutDir: true,
    manifest: true,
    rollupOptions: {
      input: {
        application: 'app/frontend/entrypoints/application.js',
        home: 'app/frontend/entrypoints/home.js',
        api_docs: 'app/frontend/entrypoints/api_docs.js',
      },
    },
  },
  test: {
    include: ['app/frontend/**/*.spec.js'],
    globals: true,
    environment: 'happy-dom',
    coverage: {
      provider: 'istanbul',
      include: ['app/frontend/**'],
      // Entrypoints only mount Vue; there is no logic in them to test.
      exclude: ['app/frontend/entrypoints/**', '**/spec/**'],
      reportsDirectory: 'app/frontend/coverage',
      // Raise these as coverage improves; `yarn coverage` fails below them.
      thresholds: {
        lines: 95,
        branches: 95,
      },
    },
  }
})
