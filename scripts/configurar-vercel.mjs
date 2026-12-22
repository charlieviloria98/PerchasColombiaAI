#!/usr/bin/env node
// Uso: node scripts/configurar-vercel.mjs https://mi-motor.up.railway.app
// Reemplaza el marcador https://REEMPLAZAR-MOTOR.up.railway.app de frontend/vercel.json
// por la URL real del motor (Railway). Es repetible: si ya se configuró una URL, la cambia.
//
// M-2: las reglas hacia el motor van en "routes" con un transform que añade la cabecera
// x-origin-secret con "$PERCHAS_ORIGIN_SECRET". Vercel expande esa variable EN CADA PETICIÓN
// desde las variables de entorno del proyecto (documentado en vercel.com/docs/project-
// configuration/vercel-json#in-transforms), así que el secreto NUNCA se escribe en este
// archivo ni en el repositorio. Este script comprueba que esos transforms siguen ahí.
import { readFileSync, writeFileSync, renameSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const MARCADOR = 'https://REEMPLAZAR-MOTOR.up.railway.app';
const NOMBRE_VARIABLE_ORIGEN = 'PERCHAS_ORIGIN_SECRET';
const CABECERA_SECRETO = 'x-origin-secret';
const aqui = dirname(fileURLToPath(import.meta.url));
const archivo = resolve(aqui, '..', 'frontend', 'vercel.json');

function fallar(mensaje) {
  console.error(`Error: ${mensaje}`);
  process.exit(1);
}

const entrada = process.argv[2];
if (!entrada) fallar('falta la URL del motor. Ejemplo: node scripts/configurar-vercel.mjs https://mi-motor.up.railway.app');

let url;
try {
  url = new URL(entrada.trim());
} catch {
  fallar(`"${entrada}" no es una URL válida.`);
}
if (url.protocol !== 'https:') fallar('la URL del motor debe empezar por https://');
if (url.username || url.password) fallar('la URL no puede llevar usuario ni contraseña.');
if (url.search || url.hash || (url.pathname !== '/' && url.pathname !== '')) {
  fallar('use solo la dirección base, sin ruta, ni "?", ni "#". Ejemplo: https://mi-motor.up.railway.app');
}
if (!/^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$/i.test(url.hostname) || !url.hostname.includes('.')) {
  fallar('el dominio de la URL no parece válido.');
}
if (url.hostname.toLowerCase().startsWith('reemplazar-motor')) fallar('esa es la URL de ejemplo; use la real de Railway.');
const base = url.origin; // https://host[:puerto], sin barra final

const texto = readFileSync(archivo, 'utf8');
const config = JSON.parse(texto); // falla si el archivo ya estaba roto
// Reglas externas: "routes" (dest) y, por compatibilidad, "rewrites" (destination).
const externas = (cfg) => [
  ...(cfg.routes ?? []).map((r) => ({ regla: r, destino: r.dest ?? r.destination, esRuta: true })),
  ...(cfg.rewrites ?? []).map((r) => ({ regla: r, destino: r.destination, esRuta: false })),
].filter((e) => typeof e.destino === 'string' && /^https:\/\//.test(e.destino));

const reglas = externas(config);
if (reglas.length === 0) fallar('frontend/vercel.json no tiene reglas hacia el motor.');

// M-2: cada regla hacia el motor debe añadir el secreto de origen desde la variable de Vercel.
const llevaSecreto = ({ regla, esRuta }) =>
  esRuta &&
  (regla.transforms ?? []).some(
    (t) =>
      t.type === 'request.headers' &&
      t.op === 'set' &&
      (t.target?.key ?? '').toLowerCase() === CABECERA_SECRETO &&
      t.args === `$${NOMBRE_VARIABLE_ORIGEN}` &&
      Array.isArray(t.env) &&
      t.env.includes(NOMBRE_VARIABLE_ORIGEN),
  );
const sinSecreto = reglas.filter((e) => !llevaSecreto(e));
if (sinSecreto.length > 0) {
  fallar(
    `estas reglas hacia el motor no añaden la cabecera ${CABECERA_SECRETO} con $${NOMBRE_VARIABLE_ORIGEN}: ` +
      sinSecreto.map((e) => e.regla.src ?? e.regla.source).join(', ') +
      '. Use "routes" con el transform (vea frontend/vercel.json versionado).',
  );
}
// Nunca debe quedar el valor real del secreto escrito en el archivo.
const secretoLocal = (process.env[NOMBRE_VARIABLE_ORIGEN] ?? '').trim();
if (secretoLocal && texto.includes(secretoLocal)) {
  fallar(`frontend/vercel.json contiene el valor de ${NOMBRE_VARIABLE_ORIGEN}. Bórrelo: va solo en Vercel y Railway.`);
}

// Origen actual (marcador o URL ya configurada antes): se toma de la primera regla externa.
const actual = reglas[0].destino.match(/^https:\/\/[^/]+/)[0]; // texto tal cual (respeta mayúsculas)
const nuevo = texto.split(actual).join(base);
const comprobado = JSON.parse(nuevo); // el resultado sigue siendo JSON válido
const restantes = externas(comprobado).filter((e) => !e.destino.startsWith(`${base}/`));
if (restantes.length > 0) fallar('quedaron reglas con otro destino; revise frontend/vercel.json a mano.');

const tmp = `${archivo}.tmp`;
writeFileSync(tmp, nuevo, 'utf8');
renameSync(tmp, archivo);
const host = url.host;
console.log(`Listo: frontend/vercel.json ahora apunta al motor ${base}`);
console.log(`En Railway, PERCHAS_HOSTS_EXTRA debe incluir: ${host}`);
console.log(
  `Recuerde: ${NOMBRE_VARIABLE_ORIGEN} debe existir (mismo valor) en Railway (variable secreta) y en Vercel ` +
    '(Settings > Environment Variables, tipo Sensitive, entorno Production). No se escribe en ningún archivo.',
);
