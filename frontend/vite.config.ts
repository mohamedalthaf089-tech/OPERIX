import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        xfwd: true, // passes on each visitor's address, so the backend's limits don't count everyone as one
        configure: (proxy) => {
          // When the backend stops, end the browser's side as well. Otherwise the live stream
          // looks connected forever and the page never tries to reconnect.
          proxy.on('proxyRes', (proxyRes, _req, res) => {
            proxyRes.on('close', () => {
              if (!res.writableEnded) res.end()
            })
          })
        },
      },
    },
  },
})
