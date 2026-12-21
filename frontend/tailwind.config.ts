import type { Config } from 'tailwindcss';

const st = (n: string) => ({ fg: `var(--st-${n}-fg)`, bg: `var(--st-${n}-bg)` });

/** Sistema visual «Obsidiana» de REDXORIA (docs/DISENO-REDXORIA.md). Nombres de utilidades conservados. */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: ['selector', ':root:not([data-theme="light"])'],
  theme: {
    screens: { sm: '640px', md: '768px', lg: '1024px', xl: '1280px', '2xl': '1536px' },
    extend: {
      colors: {
        bg: 'var(--color-bg)',
        sidebar: 'var(--color-sidebar)',
        surface: { DEFAULT: 'var(--color-surface)', 2: 'var(--color-surface-2)', 3: 'var(--color-surface-3)' },
        line: { DEFAULT: 'var(--color-border)', strong: 'var(--color-border-strong)' },
        ink: { DEFAULT: 'var(--color-text)', 2: 'var(--color-text-2)', muted: 'var(--color-text-muted)' },
        primary: {
          DEFAULT: 'var(--color-primary)',
          hover: 'var(--color-primary-hover)',
          press: 'var(--color-primary-press)',
          on: 'var(--color-on-primary)',
          soft: 'var(--color-primary-soft)',
        },
        brand: { DEFAULT: 'var(--color-brand)', fg: 'var(--color-brand-fg)' },
        overlay: {
          hover: 'var(--overlay-hover)',
          press: 'var(--overlay-press)',
          selected: 'var(--overlay-selected)',
        },
        accent: { DEFAULT: 'var(--color-accent)', soft: 'var(--color-accent-soft)' },
        danger: { DEFAULT: 'var(--color-danger)', on: 'var(--color-on-danger)' },
        sim: {
          bg: 'var(--color-sim-bg)',
          fg: 'var(--color-sim-fg)',
          soft: 'var(--color-sim-soft)',
          'soft-fg': 'var(--color-sim-soft-fg)',
          line: 'var(--color-sim-line)',
        },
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
        // `display` pasa a Geist (no serif) para que cifras y títulos existentes no cambien de golpe.
        display: ['Geist Variable', 'system-ui', 'Segoe UI', 'Roboto', 'Arial', 'sans-serif'],
        sans: ['Geist Variable', 'system-ui', 'Segoe UI', 'Roboto', 'Arial', 'sans-serif'],
        mono: ['Geist Mono Variable', 'ui-monospace', 'Cascadia Mono', 'Consolas', 'monospace'],
        // Solo login, pantallas sin sesión y estados vacíos.
        serif: ['Instrument Serif', 'Georgia', 'Times New Roman', 'serif'],
      },
      fontSize: {
        chip: ['0.8125rem', { lineHeight: '1.125rem' }],
        small: ['0.875rem', { lineHeight: '1.25rem' }],
        table: ['0.9375rem', { lineHeight: '1.375rem' }],
        base: ['1rem', { lineHeight: '1.5rem' }],
        h3: ['1.125rem', { lineHeight: '1.625rem', letterSpacing: '-0.005em' }],
        h2: ['1.25rem', { lineHeight: '1.75rem', letterSpacing: '-0.01em' }],
        h1: ['1.875rem', { lineHeight: '2.25rem', letterSpacing: '-0.022em' }],
        'h1-sm': ['1.625rem', { lineHeight: '2rem', letterSpacing: '-0.02em' }],
        eyebrow: ['0.75rem', { lineHeight: '1rem', letterSpacing: '0.08em' }],
        display: ['2.5rem', { lineHeight: '2.75rem', letterSpacing: '-0.03em' }],
        'display-sm': ['2rem', { lineHeight: '2.25rem', letterSpacing: '-0.025em' }],
        hero: ['2.75rem', { lineHeight: '3rem', letterSpacing: '-0.01em' }],
        'hero-sm': ['2.25rem', { lineHeight: '2.5rem', letterSpacing: '-0.01em' }],
        'hero-xs': ['1.75rem', { lineHeight: '2rem', letterSpacing: '-0.01em' }],
      },
      borderRadius: { sm: '6px', md: '8px', lg: '12px', xl: '16px', '2xl': '16px' },
      boxShadow: {
        card: 'var(--shadow-card)',
        'card-hover': 'var(--shadow-card-hover)',
        soft: 'var(--shadow-soft)',
        pop: 'var(--shadow-pop)',
        modal: 'var(--shadow-modal)',
      },
      spacing: { 13: '3.25rem', 18: '4.5rem', 58: '14.5rem', 66: '16.5rem', 72: '18rem' },
      minHeight: { touch: '44px' },
      minWidth: { touch: '44px' },
      maxWidth: { page: '1440px', prose: '70ch' },
      transitionDuration: { fast: '120ms', base: '160ms', panel: '200ms' },
      transitionTimingFunction: { panel: 'cubic-bezier(0.2, 0, 0, 1)' },
    },
  },
  plugins: [],
} satisfies Config;
