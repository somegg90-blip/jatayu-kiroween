/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        // Forensic "black box" palette
        ink: {
          950: '#05070a',
          900: '#0a0e14',
          850: '#0e131b',
          800: '#131a24',
          700: '#1c2635',
          600: '#28374a',
        },
        pulse: {
          DEFAULT: '#39ff9e',
          dim: '#1f8f5b',
        },
        caution: {
          DEFAULT: '#ffb454',
          dim: '#8f642f',
        },
        fatal: {
          DEFAULT: '#ff5c72',
          dim: '#8f3341',
        },
        trace: {
          DEFAULT: '#4cc9ff',
          dim: '#2b6f96',
        },
      },
      fontFamily: {
        mono: ['"JetBrains Mono"', '"Fira Code"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        glow: '0 0 24px -4px rgba(57, 255, 158, 0.45)',
        'glow-fatal': '0 0 24px -4px rgba(255, 92, 114, 0.45)',
      },
      keyframes: {
        flicker: {
          '0%, 19%, 21%, 23%, 25%, 54%, 56%, 100%': { opacity: '1' },
          '20%, 24%, 55%': { opacity: '0.4' },
        },
        scan: {
          '0%': { transform: 'translateY(-100%)' },
          '100%': { transform: 'translateY(400%)' },
        },
        'trace-draw': {
          '0%': { strokeDashoffset: '1000' },
          '100%': { strokeDashoffset: '0' },
        },
        'ping-slow': {
          '0%': { transform: 'scale(1)', opacity: '0.7' },
          '75%, 100%': { transform: 'scale(2.4)', opacity: '0' },
        },
      },
      animation: {
        flicker: 'flicker 4s infinite',
        scan: 'scan 6s linear infinite',
        'trace-draw': 'trace-draw 2.5s ease-out forwards',
        'ping-slow': 'ping-slow 2.2s cubic-bezier(0, 0, 0.2, 1) infinite',
      },
    },
  },
  plugins: [],
};
