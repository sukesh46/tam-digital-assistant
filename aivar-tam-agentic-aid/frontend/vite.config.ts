import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY || 'https://jlbqb8sme5.execute-api.ap-south-1.amazonaws.com',
        changeOrigin: true,
        secure: true,
      },
    },
  },
})
