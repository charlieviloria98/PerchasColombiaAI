/** Tema claro/oscuro/automático. Solo se guarda la preferencia (nunca secretos). */

export type ThemePreference = 'system' | 'light' | 'dark';
export const THEME_KEY = 'perchas.tema';

export function readStoredTheme(): ThemePreference {
  try {
    const v = window.localStorage.getItem(THEME_KEY);
    if (v === 'light' || v === 'dark') return v;
  } catch {
    /* localStorage bloqueado: se usa el esquema del sistema */
  }
  return 'system';
}

export function storeTheme(pref: ThemePreference): void {
  try {
    if (pref === 'system') window.localStorage.removeItem(THEME_KEY);
    else window.localStorage.setItem(THEME_KEY, pref);
  } catch {
    /* sin almacenamiento: el cambio solo dura esta sesión */
  }
}

export function applyTheme(pref: ThemePreference): void {
  const root = document.documentElement;
  if (pref === 'system') root.removeAttribute('data-theme');
  else root.setAttribute('data-theme', pref);
}

export function nextTheme(pref: ThemePreference): ThemePreference {
  return pref === 'system' ? 'light' : pref === 'light' ? 'dark' : 'system';
}

export const THEME_LABELS: Record<ThemePreference, string> = {
  system: 'Automático',
  light: 'Claro',
  dark: 'Oscuro',
};
