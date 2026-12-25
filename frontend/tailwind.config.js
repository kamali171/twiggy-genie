/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        cream: {
          50: '#FDFBF7',
          100: '#FAF6EE',
          200: '#F2EBE0',
        },
        forest: {
          700: '#1D523B',
          800: '#143B2A',
          900: '#0D281C',
          950: '#081911',
        },
        limeaccent: {
          300: '#C3F264',
          400: '#A3E635',
          500: '#84CC16',
        },
      },
      fontFamily: {
        sans: ['Plus Jakarta Sans', 'Inter', 'system-ui', 'sans-serif'],
        display: ['Fraunces', 'Georgia', 'serif'],
      },
      boxShadow: {
        glass: '0 8px 32px rgba(13, 40, 28, 0.08)',
        card: '0 4px 20px rgba(13, 40, 28, 0.06)',
        lift: '0 14px 36px rgba(13, 40, 28, 0.12)',
      },
    },
  },
  plugins: [],
};
