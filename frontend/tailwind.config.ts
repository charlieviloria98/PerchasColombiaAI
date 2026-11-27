import type { Config } from 'tailwindcss';

const st = (n: string) => ({ fg: `var(--st-${n}-fg)`, bg: `var(--st-${n}-bg)` });

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: ['selector', '[data-theme="dark"]'],
  theme: {
    screens: { sm: '640px', md: '768px', lg: '1024px', xl: '1280px', '2xl': '1536px' },
    extend: {
      colors: {
        bg: 'var(--color-bg)',
        surface: { DEFAULT: 'var(--color-surface)', 2: 'var(--color-surface-2)', 3: 'var(--color-surface-3)' },
        line: { DEFAULT: 'var(--color-border)', strong: 'var(--color-border-strong)' },
        ink: { DEFAULT: 'var(--color-text)', 2: 'var(--color-text-2)', muted: 'var(--color-text-muted)' },
        primary: {
          DEFAULT: 'var(--color-primary)',
          hover: 'var(--color-primary-hover)',
          on: 'var(--color-on-primary)',
          soft: 'var(--color-primary-soft)',
        },
        accent: { DEFAULT: 'var(--color-accent)', soft: 'var(--color-accent-soft)' },
        danger: { DEFAULT: 'var(--color-danger)', on: 'var(--color-on-danger)' },
        sim: { bg: 'var(--color-sim-bg)', fg: 'var(--color-sim-fg)' },
        status: {
          pendiente: st('pendiente'),
          aprobar: st('aprobar'),
          programado: st('programado'),
          procesando: st('procesando'),
          publicado: st('publicado'),
          fallido: st('fallido'),
          reprogramado: st('reprogramado'),
          omitido: st('omitido'),
        },
        sem: {
          exito: { fg: 'var(--sem-exito-fg)', bg: 'var(--sem-exito-bg)' },
          aviso: { fg: 'var(--sem-aviso-fg)', bg: 'var(--sem-aviso-bg)' },
          error: { fg: 'var(--sem-error-fg)', bg: 'var(--sem-error-bg)' },
          info: { fg: 'var(--sem-info-fg)', bg: 'var(--sem-info-bg)' },
        },
        chart: {
          instagram: 'var(--chart-instagram)',
          facebook: 'var(--chart-facebook)',
          tiktok: 'var(--chart-tiktok)',
          whatsapp: 'var(--chart-whatsapp)',
        },
      },
      fontFamily: {
        display: ['Fraunces Variable', 'Fraunces', 'Georgia', 'Times New Roman', 'serif'],
        sans: ['IBM Plex Sans', 'system-ui', 'Segoe UI', 'Roboto', 'Arial', 'sans-serif'],
        mono: ['IBM Plex Mono', 'ui-monospace', 'Cascadia Mono', 'Consolas', 'monospace'],
      },
      fontSize: {
        chip: ['0.8125rem', { lineHeight: '1.125rem' }],
        small: ['0.875rem', { lineHeight: '1.25rem' }],
        table: ['0.9375rem', { lineHeight: '1.375rem' }],
        base: ['1rem', { lineHeight: '1.5rem' }],
        h3: ['1.0625rem', { lineHeight: '1.5rem' }],
        h2: ['1.25rem', { lineHeight: '1.75rem' }],
        h1: ['1.75rem', { lineHeight: '2.125rem' }],
        'h1-sm': ['1.5rem', { lineHeight: '1.875rem' }],
        display: ['2.25rem', { lineHeight: '2.5rem' }],
        'display-sm': ['1.875rem', { lineHeight: '2.25rem' }],
      },
      borderRadius: { sm: '6px', md: '10px', lg: '14px', xl: '20px' },
      boxShadow: { card: 'var(--shadow-card)', pop: 'var(--shadow-pop)', modal: 'var(--shadow-modal)' },
      spacing: { 13: '3.25rem', 18: '4.5rem', 66: '16.5rem', 72: '18rem' },
      minHeight: { touch: '44px' },
      minWidth: { touch: '44px' },
      maxWidth: { page: '1440px', prose: '70ch' },
      transitionDuration: { fast: '120ms', base: '160ms', panel: '200ms' },
      transitionTimingFunction: { panel: 'cubic-bezier(0.2, 0, 0, 1)' },
    },
  },
  plugins: [],
} satisfies Config;
