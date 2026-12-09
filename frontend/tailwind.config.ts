import type { Config } from 'tailwindcss'

const config: Config = {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        // System fonts only: no network fonts.
        sans: ['system-ui', '-apple-system', '"Segoe UI"', 'Roboto', 'Helvetica', 'Arial', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
      colors: {
        ink: { DEFAULT: '#1c1f24', muted: '#5b6472', faint: '#8a93a1' },
        paper: { DEFAULT: '#ffffff', sunk: '#f5f6f8', line: '#e2e5ea' },
        brand: { DEFAULT: '#23407a', hover: '#1a305c', soft: '#e9eef8' },
      },
    },
  },
  plugins: [],
}

export default config
