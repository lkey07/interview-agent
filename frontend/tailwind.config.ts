// Placeholder for the Interview Agent project scaffold.
import type { Config } from 'tailwindcss';

const config: Config = {
  darkMode: 'class',
  content: [
    './src/pages/**/*.{js,ts,jsx,tsx,mdx}',
    './src/components/**/*.{js,ts,jsx,tsx,mdx}',
    './src/app/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  theme: {
    extend: {
      colors: {
        primary: 'var(--primary)',
        'primary-hover': 'var(--primary-hover)',
        'primary-foreground': 'var(--primary-foreground)',
        'primary-light': 'var(--primary-light)',
        field: 'var(--field)',
        'field-deep': 'var(--field-deep)',
        inset: 'var(--inset)',
        band: 'var(--band)',
        'band-foreground': 'var(--band-foreground)',
        sun: 'var(--sun)',
        'sun-foreground': 'var(--sun-foreground)',
        background: 'var(--background)',
        'background-hover': 'var(--background-hover)',
        'surface-hover': 'var(--surface-hover)',
        foreground: 'var(--foreground)',
        muted: 'var(--muted)',
        border: 'var(--border)',
        'border-strong': 'var(--border-strong)',
        'item-hover': 'var(--item-hover)',
        secondary: 'var(--secondary)',
        'secondary-hover': 'var(--secondary-hover)',
        'button-hover': 'var(--button-hover)',
        success: 'var(--success)',
        'success-bg': 'var(--success-bg)',
        warning: 'var(--warning)',
        'warning-bg': 'var(--warning-bg)',
        danger: 'var(--danger)',
        'danger-hover': 'var(--danger-hover)',
        'danger-bg': 'var(--danger-bg)',
        error: 'var(--error-text)',
        'error-bg': 'var(--error-bg)',
        focus: 'var(--primary)',
        'focus-ring': 'var(--focus-ring)',
        surface: 'var(--surface)',
      },
      boxShadow: {
        card: '0 1px 2px rgb(34 26 51 / 0.04), 0 12px 32px -24px rgb(34 26 51 / 0.2)',
        soft: '0 1px 2px rgb(34 26 51 / 0.08), 0 10px 24px -16px rgb(34 26 51 / 0.3)',
        lift: '0 2px 4px rgb(34 26 51 / 0.08), 0 28px 56px -24px rgb(34 26 51 / 0.4)',
      },
      fontFamily: {
        sans: ['var(--font-geist-sans)', 'system-ui', 'sans-serif'],
        display: ['var(--font-display)', 'system-ui', 'sans-serif'],
        mono: ['var(--font-geist-mono)', 'monospace'],
      },
    },
  },
  plugins: [],
};

export default config;
