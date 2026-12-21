/**
 * Tema oscuro/claro/sistema (docs/DISENO-REDXORIA.md, F0). Solo se guarda la preferencia (nunca secretos).
 *
 * - Sin preferencia guardada: OSCURO (decisión del dueño).
 * - «Sistema»: sigue al sistema operativo (`data-theme="system"` + `prefers-color-scheme` en tokens.css).
 */

export type ThemePreference = 'system' | 'light' | 'dark';
export const THEME_KEY = 'perchas.tema';
export const DEFAULT_THEME: ThemePreference = 'dark';

export function readStoredTheme(): ThemePreference {
  try {
    const v = window.localStorage.getItem(THEME_KEY);
    if (v === 'light' || v === 'dark' || v === 'system') return v;
  } catch {
    /* localStorage bloqueado: se usa el tema por defecto */
  }
  return DEFAULT_THEME;
}

export function storeTheme(pref: ThemePreference): void {
  try {
    window.localStorage.setItem(THEME_KEY, pref);
  } catch {
    /* sin almacenamiento: el cambio solo dura esta sesión */
  }
}

export function applyTheme(pref: ThemePreference): void {
  document.documentElement.setAttribute('data-theme', pref);
}

/** Ciclo del botón de tema: oscuro → claro → sistema → oscuro. */
export function nextTheme(pref: ThemePreference): ThemePreference {
  return pref === 'dark' ? 'light' : pref === 'light' ? 'system' : 'dark';
}

/** Cambia, guarda y aplica el tema en un solo paso. */
export function setTheme(pref: ThemePreference): void {
  storeTheme(pref);
  applyTheme(pref);
}

export const THEME_LABELS: Record<ThemePreference, string> = {
  system: 'Sistema',
  light: 'Claro',
  dark: 'Oscuro',
};

export const THEME_ORDER: ThemePreference[] = ['dark', 'light', 'system'];
