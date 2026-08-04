/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui'],
        mono: ['JetBrains Mono', 'Cascadia Code', 'ui-monospace', 'monospace'],
      },
      colors: {
        ink: '#080a0e',
        panel: '#0e1118',
        line: '#202631',
        acid: '#b6ff6a',
        violet: '#8c7cff',
      },
    },
  },
  plugins: [],
}

