import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],

  build: {
    // Build straight into the Python project's dist/ folder, so there is no
    // manual copy step between `npm run build` and running the app.
    // Assumes frontend/ sits inside the YardMaster project root.
    outDir: '../dist',
    emptyOutDir: true,
    sourcemap: false,
  },

  server: {
    port: 5173,
    proxy: {
      // Forward API calls to FastAPI during development.
      // `changeOrigin` keeps the cookie's domain consistent — without it the
      // auth cookie is set for the wrong host and silently never comes back.
      '/api': {
        target: 'http://localhost:8025',
        changeOrigin: true,
      },
      // Uploads and the remaining Jinja pages also live on FastAPI.
      '/uploads': { target: 'http://localhost:8025', changeOrigin: true },
    },
  },
})
