/** @type {import('tailwindcss').Config} */
export default {
  // Include .ts/.tsx: state/priority tone classes live in the Log Security
  // TypeScript helpers, so without them Tailwind drops their colors.
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Dark charcoal developer-tool palette.
        ink: {
          950: '#0a0e14', // app background
          900: '#0f141c', // panels
          850: '#131a24', // raised cards
          800: '#1a2330', // borders / hover
          700: '#243040',
        },
        accent: {
          DEFAULT: '#34d399', // subtle green accent (emerald-400)
          500: '#10b981',
          600: '#059669',
        },
      },
    },
  },
  plugins: [],
}
