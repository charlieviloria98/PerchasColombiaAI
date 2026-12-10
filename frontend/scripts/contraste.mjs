// Verificación de contraste WCAG 2.x del sistema de diseño "Puntada" (DISENO.md §14).
// Lee los tokens reales de src/styles/tokens.css (claro y oscuro) y comprueba los pares de uso.
// Uso: node scripts/contraste.mjs   (sale con código 1 si algún par falla)
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '../src/styles/tokens.css'), 'utf8');
const block = (sel) => {
  const i = css.indexOf(sel);
  const body = css.slice(css.indexOf('{', i) + 1, css.indexOf('}', i));
  return Object.fromEntries([...body.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)].map((m) => [m[1], m[2]]));
};
const light = block(':root,');
const dark = { ...light, ...block("[data-theme='dark']") };

const lum = (h) => {
  const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
const ratio = (a, b) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};

const pairs = (t) => {
  const p = [];
  const txt = (fg, bg, min = 4.5) => p.push([fg, bg, min]);
  for (const bg of ['color-bg', 'color-surface', 'color-surface-2', 'color-surface-3']) {
    txt('color-text', bg);
    txt('color-text-2', bg);
    txt('color-text-muted', bg);
    txt('color-primary', bg);
    txt('color-accent', bg);
    txt('color-border-strong', bg, 3);
  }
  txt('color-on-primary', 'color-primary');
  txt('color-on-primary', 'color-primary-hover');
  txt('color-primary', 'color-primary-soft');
  txt('color-accent', 'color-accent-soft');
  txt('color-on-danger', 'color-danger');
  txt('color-sim-fg', 'color-sim-bg');
  txt('color-focus', 'color-bg', 3);
  txt('color-focus', 'color-surface', 3);
  for (const s of ['pendiente', 'programado', 'procesando', 'publicado', 'fallido', 'reprogramado', 'omitido']) txt(`st-${s}-fg`, `st-${s}-bg`);
  for (const s of ['exito', 'aviso', 'error', 'info']) txt(`sem-${s}-fg`, `sem-${s}-bg`);
  for (const n of ['instagram', 'facebook', 'tiktok', 'whatsapp']) txt(`chart-${n}`, 'color-surface', 3);
  // Textos de aviso sobre superficies (p. ej. "Cambios sin guardar", errores de campo)
  for (const bg of ['color-bg', 'color-surface']) {
    txt('sem-aviso-fg', bg);
    txt('sem-error-fg', bg);
  }
  // Fase 7b: avisos legales, diff del documento maestro, confirmación de código, chips de la cabecera.
  for (const bg of ['color-surface-2', 'color-surface-3']) {
    for (const s of ['exito', 'aviso', 'error', 'info']) txt(`sem-${s}-fg`, bg);
    txt('color-accent', bg);
    txt('color-text-muted', bg);
  }
  for (const bg of ['color-primary-soft', 'sem-info-bg', 'sem-aviso-bg', 'sem-error-bg', 'sem-exito-bg', 'color-accent-soft']) {
    txt('color-text', bg);
    txt('color-text-2', bg);
  }
  txt('color-on-primary', 'color-accent'); // contador "Por aprobar" del menú (fondo fucsia)
  txt('color-accent', 'color-accent-soft'); // chip "Nueva" de las notificaciones
  txt('color-on-primary', 'color-primary'); // botón primario
  txt('color-on-danger', 'color-danger'); // botones de acciones críticas
  txt('color-primary', 'color-surface-3'); // enlaces sobre superficies tintadas
  txt('color-focus', 'color-surface-2', 3);
  txt('color-focus', 'color-surface-3', 3);
  txt('color-focus', 'color-primary-soft', 3);
  txt('color-border-strong', 'color-surface-2', 3); // contorno de campos sobre tarjetas
  // Puntada v2: menú lateral en lino oscuro y distintivo SIMULADOR suave.
  for (const fg of ['color-text', 'color-text-2', 'color-text-muted', 'color-primary', 'color-accent']) txt(fg, 'color-sidebar');
  txt('color-focus', 'color-sidebar', 3);
  txt('color-sim-soft-fg', 'color-sim-soft');
  txt('color-sim-line', 'color-sim-soft', 3);
  return p.filter(([a, b]) => t[a] && t[b]);
};

let fallo = false;
for (const [name, t] of [['claro', light], ['oscuro', dark]]) {
  console.log(`\n== Tema ${name} ==`);
  for (const [a, b, min] of pairs(t)) {
    const r = ratio(t[a], t[b]);
    const ok = r >= min;
    if (!ok) fallo = true;
    console.log(`${ok ? 'OK   ' : 'FALLA'} ${r.toFixed(2).padStart(5)} (min ${min})  ${a} ${t[a]} sobre ${b} ${t[b]}`);
  }
}
process.exit(fallo ? 1 : 0);
