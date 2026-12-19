// Placeholder for the Interview Agent project scaffold.
import type { Config } from 'tailwindcss';

const config: Config = {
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
        accent: 'var(--accent)',
        'accent-foreground': 'var(--accent-foreground)',
        pop: 'var(--pop)',
        ink: 'var(--ink)',
        'ink-raised': 'var(--ink-raised)',
        'ink-line': 'var(--ink-line)',
        'ink-foreground': 'var(--ink-foreground)',
        'ink-muted': 'var(--ink-muted)',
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
        soft: '0 1px 3px rgb(15 23 42 / 0.1), 0 14px 30px -18px rgb(15 23 42 / 0.32)',
        lift: '0 2px 4px rgb(15 23 42 / 0.1), 0 26px 48px -26px rgb(15 23 42 / 0.45)',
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
