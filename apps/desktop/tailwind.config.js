/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./src/renderer/index.html', './src/renderer/src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ws: {
          bg: '#0E1117',
          panel: '#151A23',
          surface: '#1B2230',
          border: '#273142',
          hover: '#242E40',
          accent: '#3B82F6',
          accentHover: '#2563EB',
          text: '#E6ECF5',
          muted: '#8D9BB0',
          warnBg: '#3B2F12',
          warnBorder: '#B4831D',
          warnText: '#FDE68A'
        }
      },
      fontFamily: {
        sans: ['"Segoe UI"', 'Inter', '"PingFang SC"', '"Microsoft YaHei"', 'sans-serif'],
        mono: ['"Cascadia Code"', 'Consolas', '"JetBrains Mono"', 'monospace']
      }
    }
  },
  plugins: []
}
