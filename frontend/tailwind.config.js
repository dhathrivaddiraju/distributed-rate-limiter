/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#090d16',
        panel: '#111827',
        border: '#1f2937',
      },
    },
  },
  plugins: [],
}
