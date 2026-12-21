# DISENO-REDXORIA — Sistema visual «Obsidiana»

Estado: especificación para implementar (no hay código tocado). Sustituye a «Puntada v2» (lino, añil, Fraunces, IBM Plex).
Base real revisada: `frontend/src/styles/tokens.css`, `index.css`, `tailwind.config.ts` (Tailwind 3.4.19), `components/layout/*`, `components/ui/*`, `pages/Clientes.tsx`, `backend/app/auth/login_page.py` + `static/login.css`, `frontend/e2e/*`, `vercel.json`.

Dos avisos que condicionan todo lo demás:

1. **Tailwind 3.4 no aplica modificadores de opacidad (`bg-primary/20`) a colores definidos como `var(--x)`.** Hoy el repo ya lo resuelve con `color-mix(in srgb, var(--x) N%, transparent)`. Se mantiene esa técnica. Los tokens se declaran en hex (fuente de verdad del contraste) y, debajo, una segunda declaración `oklch()` que gana en navegadores que la soportan (Safari 15.4+, Chrome 111+). Así el sistema es «perceptual» sin romper nada.
2. **No pude ejecutar `npm view` (esta sesión no tiene terminal).** Los nombres de paquete de la sección 3 son los publicados por Fontsource, pero deben confirmarse antes del paso F0 con:
   `npm view @fontsource-variable/geist version`, `npm view @fontsource-variable/geist-mono version`, `npm view @fontsource/instrument-serif version`.
   Si alguno no existe, el plan B está indicado en 3.1. El repo fija versiones exactas (sin `^`): hágase igual.

---

## 1. Concepto y principios

**Concepto.** REDXORIA es una sala de control oscura y silenciosa donde una sola luz roja marca lo que importa: el rojo aparece solo en la marca, la acción principal y lo que requiere atención. Todo lo demás es grafito.

Principios:

1. **Un solo foco por pantalla.** Una acción primaria roja por vista (regla que el repo ya tiene en `Button.tsx`). El rojo no se usa como decoración ni como color de estado «bueno».
2. **Profundidad por luz, no por sombra.** En oscuro, cada capa es un grafito un poco más claro (elevación por opacidad); las sombras solo existen en superficies flotantes (menús, diálogos, paleta).
3. **Legible antes que elegante.** El dueño trabaja con personas mayores: texto de cuerpo 16 px mínimo, objetivos de 44 px, estado siempre con icono + palabra, nunca solo color.

Tono visual de referencia: Linear (densidad y orden), Vercel (grafito, Geist, bordes de 1 px), con calidez propia por el rojo y el serif de los titulares de entrada.

### Marca

- **Nombre:** REDXORIA. En la UI, el wordmark va siempre en mayúsculas con tracking (`letter-spacing: 0.14em`, Geist 600). En texto corrido: «REDXORIA» (no «Redxoria»).
- **Logotipo (SVG, implementable con 2 formas):** cuadrado redondeado 32×32, `rx=9`, relleno `#E5484D`; dentro, una «X» formada por dos trazos de 2.6 px con `stroke-linecap: round`, de (10,10) a (22,22) y de (22,10) a (10,22), en blanco `#FFFFFF`; el trazo descendente (10,10→22,22) a opacidad 1 y el ascendente a opacidad 0.55 para dar sensación de «hilo que cruza» sin degradado. Variante monocroma: la misma X sin cuadrado, `currentColor`.
- **Favicon:** el mismo cuadrado rojo con X blanca (data-URI en el HTML de login, `viewBox 0 0 32 32`).
- Área de respeto = 1/4 del lado. Tamaños: 20 px (selector de espacio), 40 px (login), 16 px (favicon).
- `LogoMark` hoy tiene `aria-label="Perchas Colombia AI"`: cambiar a `REDXORIA`. Cuando el logo acompañe al texto «REDXORIA» visible, usar `aria-hidden="true"` para no leerlo dos veces.

---

## 2. Paleta con roles

Todos los contrastes calculados con la fórmula WCAG 2.x (luminancia relativa sRGB). `fg/bg` = texto sobre fondo. Umbral: 4.5:1 texto, 3:1 componentes gráficos y bordes de campos. Montos y cifras de cobro/gasto: apuntar a ≥7:1 (AAA) — se cumple con `--color-text` (16.9:1 oscuro, 18.9:1 claro).

### 2.1 Tema oscuro (por defecto)

| Rol | Token | Hex | oklch aprox. | Uso |
|---|---|---|---|---|
| Fondo | `--color-bg` | `#0A0A0B` | `oklch(14.5% .004 286)` | lienzo de la app |
| Superficie 1 | `--color-surface` | `#111113` | `oklch(17.8% .005 286)` | tarjetas, tabla, barra lateral |
| Superficie 2 | `--color-surface-2` | `#18181B` | `oklch(21% .006 286)` | hover de fila, cabecera de tabla, notas |
| Superficie 3 | `--color-surface-3` | `#202024` | `oklch(24.5% .007 286)` | campos, chips neutros, menús abiertos |
| Barra lateral | `--color-sidebar` | `#0D0D0F` | `oklch(16% .004 286)` | un paso más oscuro que superficie 1 |
| Borde sutil | `--color-border` | `#26262B` | `oklch(26% .008 286)` | divisores, contorno de tarjeta (decorativo) |
| Borde fuerte | `--color-border-strong` | `#6B6B75` | `oklch(53% .012 286)` | contorno de campos y casillas |
| Texto | `--color-text` | `#EDEDEF` | `oklch(95% .003 286)` | títulos, cuerpo, cifras |
| Texto 2 | `--color-text-2` | `#A1A1AA` | `oklch(71% .012 286)` | descripciones, etiquetas |
| Texto atenuado | `--color-text-muted` | `#8A8A93` | `oklch(63% .012 286)` | metadatos, marcadores |
| Marca (relleno) | `--color-primary` | `#D93036` | `oklch(57% .21 24)` | botón primario, activo del menú |
| Marca hover | `--color-primary-hover` | `#C42A30` | `oklch(53% .2 24)` | |
| Marca pulsado | `--color-primary-press` | `#AE2429` | `oklch(48% .19 24)` | |
| Texto sobre marca | `--color-on-primary` | `#FFFFFF` | | |
| Marca (texto/enlace) | `--color-brand-fg` | `#FF6B70` | `oklch(72% .17 20)` | enlaces, números activos |
| Marca suave | `--color-primary-soft` | `#2A1215` | `oklch(22% .05 22)` | fondo del ítem activo, halo |
| Marca gráfica | `--color-brand` | `#E5484D` | `oklch(63% .205 22)` | logotipo, anillo de foco, líneas de gráfico |
| Acento | `--color-accent` | `#FF6B70` | = brand-fg | contador de pendientes (texto) |
| Foco | `--color-focus` | `#FF8A8F` | `oklch(76% .15 20)` | anillo de 2 px |
| Peligro (relleno) | `--color-danger` | `#E5484D` | | botón destructivo: fondo rojo más claro, texto `#1A0607` |
| Texto sobre peligro | `--color-on-danger` | `#1A0607` | | |
| Scrim | `--scrim` | `rgb(0 0 0 / .66)` | | |

Por qué dos rojos de relleno: `#E5484D` con texto blanco da solo 3.91:1 (no pasa 4.5). El botón usa `#D93036` (4.74:1 con blanco; hover `#C42A30` 5.65:1). `#E5484D` queda para la marca gráfica (5.05:1 sobre `#0A0A0B`, cumple 3:1 de componentes).

Contrastes medidos (oscuro):

| Par | Razón |
|---|---|
| text `#EDEDEF` / bg `#0A0A0B` | 16.9 |
| text / surface-2 `#18181B` | 15.2 |
| text-2 `#A1A1AA` / surface-2 | 6.9 |
| text-2 / surface-3 | 6.3 |
| text-muted `#8A8A93` / surface-2 | 5.2 |
| text-muted / surface-3 | 4.7 |
| brand-fg `#FF6B70` / surface-2 | 6.4 |
| brand `#E5484D` / bg (gráfico) | 5.05 |
| border-strong `#6B6B75` / surface-2 (campo) | 3.4 |
| white / `#D93036` (botón) | 4.74 |

Prohibido: `--color-text-muted` sobre superficies más claras que `surface-3`. Prohibido `--color-brand` como color de texto de cuerpo.

### 2.2 Tema claro (mismo sistema, mismos roles)

| Token | Hex | oklch aprox. |
|---|---|---|
| `--color-bg` | `#FAFAFA` | `oklch(98.5% 0 0)` |
| `--color-surface` | `#FFFFFF` | `oklch(100% 0 0)` |
| `--color-surface-2` | `#F4F4F5` | `oklch(96.8% .002 286)` |
| `--color-surface-3` | `#E9E9EC` | `oklch(93.4% .004 286)` |
| `--color-sidebar` | `#F4F4F5` | |
| `--color-border` | `#E4E4E7` | `oklch(92% .004 286)` |
| `--color-border-strong` | `#8B8B94` | `oklch(64% .012 286)` |
| `--color-text` | `#111113` | `oklch(17.8% .005 286)` |
| `--color-text-2` | `#52525B` | `oklch(44% .015 286)` |
| `--color-text-muted` | `#62626B` | `oklch(49% .013 286)` |
| `--color-primary` | `#D93036` | igual que oscuro |
| `--color-primary-hover` | `#C42A30` | |
| `--color-primary-press` | `#AE2429` | |
| `--color-on-primary` | `#FFFFFF` | |
| `--color-brand-fg` (texto/enlace) | `#CE2C31` | `oklch(54% .21 24)` |
| `--color-brand` | `#E5484D` | |
| `--color-primary-soft` | `#FDECEC` | `oklch(95.5% .025 20)` |
| `--color-focus` | `#CE2C31` | |
| `--color-danger` / `--color-on-danger` | `#B42318` / `#FFFFFF` | |
| `--scrim` | `rgb(10 10 11 / .5)` | |

Contrastes (claro): text/bg 18.9 · text-2/surface-2 7.0 · text-2/surface-3 6.4 · muted `#62626B`/surface-3 5.0 · muted/white 6.0 · brand-fg `#CE2C31`/white 5.2, /bg 5.0, /surface-2 4.7 · border-strong `#8B8B94`/white 3.4, /surface-2 3.1 · white/`#D93036` 4.74 · white/`#B42318` 6.5.

Nota: `#6B6B75` (el muted viejo que probé) quedaba en 4.35 sobre surface-3; por eso el muted claro es `#62626B`.

### 2.3 Estados de publicación (los 8 de `StatusChip`)

Cada par `fg/bg` verificado. Mantener `--st-<estado>-fg|bg` (los nombres ya usados por `tailwind.config.ts`). Icono + texto siempre; «Omitido» sigue con borde discontinuo (lo exige `StatusChip.test.tsx`).

| Estado (clave) | Oscuro fg / bg | Razón | Claro fg / bg | Razón |
|---|---|---|---|---|
| pendiente | `#A1A1AA` / `#1F1F23` | 6.4 | `#52525B` / `#EEEEF0` | 6.7 |
| pendiente_aprobacion «Por aprobar» | `#C4A1FF` / `#25173F` | 7.8 | `#5B33B0` / `#EEE8FF` | 6.9 |
| programado | `#7DB4FF` / `#0E2340` | 7.4 | `#1D4FA8` / `#E4EEFF` | 6.6 |
| procesando | `#F5B84A` / `#2E2108` | 8.8 | `#8A4B00` / `#FFF1D6` | 6.1 |
| publicado | `#5BD08A` / `#0F2A1A` | 7.9 | `#116B3A` / `#E3F5EA` | 5.8 |
| fallido | `#FF8A8F` / `#3B1114` | 7.3 | `#B42318` / `#FDE8E6` | 5.6 |
| reprogramado | `#5CD6D6` / `#0B2C30` | 8.5 | `#0B6670` / `#DDF4F6` | 5.8 |
| omitido | `#A1A1AA` / `#1F1F23` (borde discontinuo) | 6.4 | `#52525B` / `#F4F4F5` | 6.4 |
| «Listo para publicar a mano» | reutiliza `aprobar` | | | |

Decisión: «Por aprobar» pasa de fucsia a violeta para que el rojo de marca no se confunda con «Fallido».

Semánticos (`--sem-*`, usados por `Chip` en `Clientes.tsx`, Toast, alertas): éxito = par de «publicado»; aviso = par de «procesando»; error = par de «fallido»; info = par de «programado».

### 2.4 Redes sociales (gráficas y puntos de calendario)

Nunca solo color: junto a cada color va la inicial o el icono de la red y, en gráficas, marcador distinto (círculo / cuadrado / rombo / triángulo). Contraste de gráfico ≥3:1 contra su superficie.

| Red | Oscuro (sobre `#111113`) | Razón | Claro (sobre `#FFFFFF`) | Razón |
|---|---|---|---|---|
| Instagram (`--chart-instagram`) | `#F06292` | 6.2 | `#C2185B` | 5.9 |
| Facebook | `#5B9BFF` | 6.8 | `#1D5FD1` | 5.8 |
| TikTok | `#22D3EE` | 9.9 | `#0A7F8F` | 4.7 |
| WhatsApp | `#4ADE80` | 10.8 | `#1A7F37` | 5.1 |

### 2.5 Cinta SIMULADOR (sin cambios)

Se conserva `--color-sim-bg: #F6D04D`, `--color-sim-fg: #1F1500`. El e2e `01-pantallas` exige `rgb(r>=200, g>=150, b<=150)` y el texto «SIMULADOR»; no tocar su color de fondo.

### 2.6 Elevación por opacidad (oscuro)

Superficies en 4 niveles solo con luminosidad (ya tabuladas arriba: bg → surface → surface-2 → surface-3). Además dos capas translúcidas para hover/selección, que se usan con `color-mix` (compatibles con Tailwind 3.4):
- `--overlay-hover`: `color-mix(in oklab, white 5%, transparent)` (claro: `color-mix(in oklab, black 4%, transparent)`).
- `--overlay-press`: 8 % (claro 7 %).
- `--overlay-selected`: `color-mix(in oklab, var(--color-brand) 12%, transparent)`.

---

## 3. Tipografía

### 3.1 Familias (todas autoalojadas; el CSP del repo es `font-src 'self'`)

| Rol | Familia | Paquete npm (confirmar con `npm view`) | `font-family` |
|---|---|---|---|
| Interfaz | Geist Sans (variable) | `@fontsource-variable/geist` | `'Geist Variable', system-ui, 'Segoe UI', Roboto, Arial, sans-serif` |
| Cifras / código / IDs | Geist Mono (variable) | `@fontsource-variable/geist-mono` | `'Geist Mono Variable', ui-monospace, 'Cascadia Mono', Consolas, monospace` |
| Titular de entrada y vacíos | Instrument Serif 400 + cursiva | `@fontsource/instrument-serif` | `'Instrument Serif', Georgia, 'Times New Roman', serif` |

Plan B si algún paquete no existe: usar el paquete oficial `geist` (Vercel) y copiar los `.woff2` a `frontend/public/fonts/` con `@font-face` manual en `index.css`; para el serif, quedarse con Georgia del sistema (el diseño aguanta). Eliminar al terminar F0 las dependencias `@fontsource-variable/fraunces`, `@fontsource/ibm-plex-mono`, `@fontsource/ibm-plex-sans` (todo import en `main.tsx` que las cite).

Importaciones (solo latín, para peso): en `main.tsx` `import '@fontsource-variable/geist/wght.css'`, `import '@fontsource-variable/geist-mono/wght.css'`, `import '@fontsource/instrument-serif/latin-400.css'` y `.../latin-400-italic.css`. Verificar que la acentuación española (á é í ó ú ñ ¿ ¡) está en el subconjunto `latin` (lo está; `latin-ext` no hace falta).

### 3.2 Escala

Cuerpo mínimo 16 px (el repo hoy: `base` 1rem). Texto de ayuda/etiquetas nunca por debajo de 13 px y solo en chips/eyebrows en mayúsculas. Los nombres de utilidades Tailwind existentes se mantienen para no tocar las 40+ pantallas; solo cambian valores.

| Utilidad | Tamaño / interlínea | Peso | Tracking | Uso |
|---|---|---|---|---|
| `text-eyebrow` | 12 / 16 px | 600, MAYÚSC. | +0.08em | etiqueta de grupo, «REDXORIA» del selector (+0.14em) |
| `text-chip` | 13 / 18 px | 600 | 0 | chips, contadores |
| `text-small` | 14 / 20 px | 400–500 | 0 | metadatos, descripciones |
| `text-table` | 15 / 22 px | 400 | 0 | celdas de tabla (fila 40 px) |
| `text-base` | 16 / 24 px | 400 | 0 | cuerpo, campos, botones |
| `text-h3` | 18 / 26 px | 600 | -0.005em | título de tarjeta |
| `text-h2` | 20 / 28 px | 600 | -0.01em | sección |
| `text-h1-sm` | 26 / 32 px | 600 | -0.02em | título de página (móvil) |
| `text-h1` | 30 / 36 px | 600 | -0.022em | título de página (≥640 px) |
| `text-display-sm` | 32 / 36 px | 600 | -0.025em | cifra de KPI (móvil), Geist, números tabulares |
| `text-display` | 40 / 44 px | 600 | -0.03em | cifra de KPI (≥640 px) |
| `text-hero` (nuevo) | 44 / 48 px (≥640) · 36 / 40 (móvil) | 400 serif | -0.01em | solo login y estados vacíos |

- `font-display` en Tailwind pasa a ser **Geist** (no serif) para que las cifras y títulos existentes (`KpiCard`, `Topbar`, `UnauthorizedScreen`) no se vuelvan serif de golpe. El serif se expone como `font-serif` (nuevo) y se usa solo en login y `EmptyState`.
- Números: clase `.num` = `font-variant-numeric: tabular-nums` (Geist lo soporta). Montos y conteos de tablas: `.num` + alineación a la derecha. IDs, horas, códigos de confirmación, hashes: `font-mono` 14 px.
- Interlineado de párrafos largos: 1.6, ancho máximo `70ch` (ya existe `max-w-prose`).
- Ajuste de renderizado: `font-feature-settings: 'cv11', 'ss01'` NO se activa (alteraría la «a»/«1» de Geist y complica la lectura). Dejar por defecto.

---

## 4. Espaciado, rejilla y formas

- **Escala (px):** 4 · 8 · 12 · 16 · 24 · 32 · 48 · 64. Utilidades Tailwind equivalentes: 1, 2, 3, 4, 6, 8, 12, 16. No usar valores intermedios (5, 7) salvo `py-2.5` en ítems de menú.
- **Anchos:** barra lateral 264 px (`w-66`, existente) en ≥1024 px; contenido `max-w-page` 1440 px; relleno lateral 16 / 24 / 40 px (móvil / ≥640 / ≥1024).
- **Rejilla de página:** 12 columnas con gap 16 px (móvil: 1 columna, gap 12). Tarjetas de métricas: `grid-cols-2` en 360 px, `sm:grid-cols-2`, `lg:grid-cols-4`.
- **Altura de fila:** tabla densa 40 px (`h-10`); lista táctil de acciones 44 px (`min-h-touch`). Si la fila contiene un botón o enlace propio, la fila crece a 48 px: el objetivo manda sobre la densidad.
- **Radios:** `sm` 6 px (chips pequeños, casillas) · `md` 8 px (campos, botones, ítems de menú) · `lg` 12 px (tarjetas, tabla) · `xl` 16 px (diálogos, paleta Cmd+K, panel lateral) · `full` (avatar, píldoras de estado). Cambio respecto a hoy: md 10→8, lg 16→12, xl 20→16 (sensación más técnica).
- **Bordes:** 1 px `--color-border` en todo contenedor; campos con `--color-border-strong`. Sin franjas laterales de color en tarjetas.
- **Sombras / materiales (oscuro: casi ninguna):**

| Nivel | Dónde | Oscuro | Claro |
|---|---|---|---|
| 0 | tarjetas, tabla | solo borde + `surface` | borde + `0 1px 2px rgb(10 10 11/.04)` |
| 1 | menú de cuenta, desplegables | borde + `0 8px 24px -8px rgb(0 0 0/.6)` | `0 8px 24px -8px rgb(10 10 11/.14)` |
| 2 | diálogo, panel lateral, paleta | borde + `0 24px 64px -16px rgb(0 0 0/.75)` + scrim | `0 24px 64px -16px rgb(10 10 11/.28)` |
| Brillo superior (solo oscuro, nivel 1–2) | `inset 0 1px 0 rgb(255 255 255/.04)` | | |

- **Material translúcido:** únicamente la barra superior (`backdrop-blur-md` + `color-mix(in srgb, var(--color-bg) 80%, transparent)`, ya existe) y la paleta Cmd+K (`blur-lg`, fondo `surface` al 92 %). Nada más usa blur.
- **Contra «todo son tarjetas»:** (1) una pantalla tiene como mucho un nivel de tarjeta; dentro de ella se separa con filas y divisores `border-t`, no con tarjetas anidadas. (2) Las listas largas (historial, errores, clientes) son tabla/lista continua sobre `surface`, sin tarjeta por elemento. (3) Los datos de cabecera (título + métricas) viven sobre el `bg`, sin contenedor. (4) El resumen de métricas es una sola franja de 4 celdas separadas por divisores verticales dentro de una única superficie, no 4 tarjetas con sombra.

---

## 5. Iconografía e ilustración

- **Set único:** `lucide-react` 0.577.0 (ya instalado, no se añade nada). Trazo 1.75 px, esquinas redondeadas, tamaños 16 (en chips y botones), 18 (menú, campos), 20 (barra superior), 40 (estados vacíos).
- **Cuándo NO usar icono:** botones de texto claro («Aprobar», «Guardar cambios») salvo acción con efecto fuera de pantalla; encabezados de tarjeta; celdas de tabla que ya tienen chip con icono. Un icono por elemento, nunca dos.
- Icono decorativo siempre `aria-hidden="true"`; icono solitario con `aria-label` (ya lo exige `IconButton`).
- **Iconos de redes:** lucide no trae marcas. Se usan círculos de 20 px con la inicial («I», «f», «T», «W») en el color de la red de 2.4, texto del color de superficie. Sin SVG de marca de terceros.
- **Estados vacíos (SVG propio, 120×96, trazo `currentColor` 1.5 px, un único toque `--color-brand`):**
  - Sin publicaciones por aprobar: una pila de 3 rectángulos redondeados desplazados con un check en el superior.
  - Calendario vacío: rejilla de 7×3 puntos con un punto rojo en el día de hoy.
  - Historial / errores: una línea de tiempo con 3 nodos, el último de rojo si es error.
  - Drive sin conectar: carpeta con un enchufe cortado.
  - Negocios (admin): tres bloques de distinta altura (edificios) con el más alto de rojo.
  Cada estado vacío = ilustración + titular en serif (`text-hero` reducido a 28/32) + una línea de ayuda + **una** acción.
- **Retícula de puntos (fondo de login y estados vacíos):** puntos de 1 px cada 24 px, `--color-border` al 70 %, con máscara radial para desvanecer en los bordes (se especifica en 8.1).

---

## 6. Componentes clave

Todos los estados: normal, hover, pulsado, foco, deshabilitado, error, cargando. Foco global: `outline: 2px solid var(--color-focus); outline-offset: 2px` (ya existe en `tokens.css`) — no se elimina nunca. En campos el anillo es `0 0 0 3px color-mix(in srgb, var(--color-brand) 28%, transparent)` más borde `--color-brand`.

### 6.1 Botones (`ui/Button.tsx`)

Alto mínimo 44 px, padding 0 20 px, radio 8 px, texto 16 px/600.

| Variante | Normal | Hover | Pulsado | Deshabilitado | Cargando |
|---|---|---|---|---|---|
| primary | fondo `#D93036`, texto blanco, sin sombra, `inset 0 1px 0 rgb(255 255 255/.18)` | `#C42A30` | `#AE2429` + `translateY(1px)` | fondo `surface-3`, texto `muted`, borde `border` | spinner 16 px + `loadingLabel`; mismo ancho; `aria-busy` |
| secondary | fondo `surface-2`, borde `border-strong`, texto `text` | fondo `surface-3` | `overlay-press` | igual que primary | idem |
| tertiary | transparente, texto `brand-fg` | fondo `primary-soft`, subrayado | idem | texto `muted` | idem |
| danger | fondo `#E5484D` (oscuro) / `#B42318` (claro), texto `on-danger` | -6 % brillo | +1 px | igual | idem |

Botón de Google (solo login): fondo `#FFFFFF`, texto `#1F1F1F`, borde `#DADCE0`, altura 48 px, «G» a color 20 px; hover `#F8F9FA`; foco con anillo rojo. Contraste texto 16.1:1.

### 6.2 Campos (`.field-control`, `FormField`)

Alto 44 px, radio 8, fondo `surface-3` (oscuro) / `surface` (claro), borde `border-strong`, texto 16 px, placeholder `muted`. Etiqueta siempre visible encima (14 px/500, `text-2`), no placeholder-como-etiqueta. Error: borde `--sem-error-fg`, icono 16 px + mensaje 14 px debajo con `role="alert"` o `aria-describedby`, **nunca solo rojo**. Deshabilitado: fondo `surface-2`, texto `muted`, cursor `not-allowed`. Cargando (validación remota): spinner 16 px a la derecha del campo.

### 6.3 Tabla de datos (`DataTable`)

Cabecera 36 px, `surface-2`, `eyebrow`. Filas 40 px (48 px si hay acción), divisor `border-t border`, hover `overlay-hover`, fila seleccionada `overlay-selected`. Cifras con `.num` alineadas a la derecha. Cabecera pegajosa (`sticky top-16`). En <640 px cada fila se convierte en bloque de 2 líneas (nombre + estado, metadato debajo): sin scroll horizontal (lo exige el e2e).

### 6.4 Tarjeta de métrica con minigráfico (`KpiCard`)

Franja única de 4 celdas (ver sección 4). Cada celda: etiqueta 14/600 `text-2` → cifra `text-display` Geist 600 `.num` → fila inferior con flecha + palabra («sube», «baja», «sin cambios», se conserva el `sr-only`) y minigráfico a la derecha. Minigráfico: SVG 96×32, línea 1.5 px color `--color-brand` (o color de la red si la métrica es de una red) con área bajo la línea al 12 %; sin ejes, sin etiquetas, `role="img"` con `aria-label` «Últimos 7 días: 3, 5, 4, 8, 6, 9, 12». Se dibuja con SVG propio (`<polyline>`), sin cargar Recharts en el Dashboard. Cargando: `Skeleton` 96×40 para la cifra y 96×32 para el gráfico. Alerta (fallidas>0): borde `--sem-error-fg` 1 px + icono triángulo (se mantiene).

### 6.5 Indicador de estado (`StatusChip`)

Alto 28 px, radio full, padding 0 10 px, borde 1 px al 30 % del color, icono 16 + texto 13/600. Colores de 2.3. Tooltip `title` con el significado (se conserva: lo comprueba el test). «Procesando» gira el icono solo con `.spin-motion`.

### 6.6 Selector de espacio de trabajo (esquina superior izquierda)

Ver sección 7. Bloque de 56 px de alto, ancho 232 px, radio 8, borde 1 px `border`, fondo `surface`.

### 6.7 Paleta de comandos Cmd+K

Disparo: `Cmd/Ctrl+K` y botón de lupa «Buscar» en la barra superior (visible en móvil: es la única forma táctil). Panel 560 px (móvil: ancho completo − 16 px, anclado arriba), radio 16, nivel de sombra 2, scrim. Campo de 52 px sin borde, lupa de 18 px a la izquierda, `Esc` como chip a la derecha. Resultados agrupados con `eyebrow` («Ir a», «Acciones», «Negocios» solo si es admin); filas de 44 px, la activa con `overlay-selected` y `aria-selected`. Patrón ARIA: `role="dialog" aria-modal`, input `role="combobox" aria-expanded aria-controls aria-activedescendant`, lista `role="listbox"`, opciones `role="option"`. Fuente de datos: `NAV_GROUPS` (misma lista que el menú) más 4 acciones: «Aprobar publicaciones», «Nueva publicación manual», «Cambiar tema», «Cerrar sesión». Sin dependencias nuevas (no `cmdk`); reutiliza `useFocusTrap`. Vacío: «Sin resultados para "…"». Atajos de secuencia estilo Linear («g d») quedan **fuera de alcance** (conflictan con lectores de pantalla).

### 6.8 Esqueletos de carga (`Skeleton`)

Bloque `surface-3` con destello: `linear-gradient(90deg, transparent, rgb(255 255 255/.05), transparent)` desplazándose 1.4 s linear infinito (claro: negro al 4 %). Con `prefers-reduced-motion`, sin destello (bloque estático). Un esqueleto reproduce la forma real (tabla = 6 filas de 40 px; KPI = franja de 4 celdas; calendario = rejilla). Contenedor con `aria-busy="true"` (el e2e espera que `main [aria-busy="true"]` desaparezca).

### 6.9 Diálogos de confirmación (`ConfirmDialog`)

Radio 16, ancho 440 px (móvil: 100 % − 24 px, hoja inferior), nivel 2. Título 20/600 (es el nombre accesible: no cambiar los textos de `Clientes`), descripción 16 `text-2`, línea «Lo que se conserva» (prop `keeps`) con icono de escudo. Pie: `Cancelar` (secondary, a la izquierda del primario) + acción. El botón destructivo arranca deshabilitado si hay `requireText`; el campo lleva `autocapitalize="off"`. Foco inicial en «Cancelar» en destructivos. `role="alertdialog"` (se conserva).

### 6.10 Toasts

Abajo a la derecha (móvil: arriba, ancho completo), 360 px, radio 12, nivel 1, borde izquierdo NO; icono 18 + título 16/600 + mensaje 14. `role="status"` (éxito/info) o `role="alert"` (error). Duración: 5 s éxito, 8 s aviso, error no se cierra solo. Entrada 200 ms.

### 6.11 Calendario con vista previa

Mes en rejilla 7 columnas, celda mínima 96 px (móvil: 48 px, solo puntos + número; el día abre la lista del día abajo). Hoy: círculo `--color-brand` 28 px con número blanco (blanco sobre `#D93036` = 4.74). Publicaciones del día: hasta 3 «píldoras» de 20 px con punto de la red + hora `.num` mono + texto truncado; el resto «+3 más» (botón). **Vista previa:** al elegir una píldora (clic/Enter/toque), panel lateral derecho de 400 px (móvil: hoja inferior al 85 %) con `PostPreview` (ya existe) en marco de teléfono neutro (borde 1 px, radio 24), estado (`StatusChip`), red, hora y botones «Editar»/«Reprogramar». Al pasar el puntero por una píldora (solo escritorio) aparece una vista previa compacta 280 px tras 400 ms; con teclado se obtiene con foco + Enter (nunca solo hover). Cierra con `Esc`.

### 6.12 Estado vacío (`EmptyState`)

Centrado, ilustración 120×96 de la sección 5, titular `font-serif` 28/32 `text` (cursiva en la palabra clave, p. ej. «Nada por *aprobar*»), línea de ayuda 16 `text-2` máx. 52ch, **una** acción (primary) opcional. Fondo: retícula de puntos tenue detrás.

---

## 7. Armazón y selector de espacio de trabajo

### 7.1 Esquina superior izquierda tras iniciar sesión

Sustituye el `<Logo />` de `SidebarContent` (que hoy dice «Perchas Colombia / Asistente AI») por un nuevo `WorkspaceSwitcher`:

```
┌──────────────────────────────┐
│ [X] REDXORIA             ⌄   │   línea 1: eyebrow 11–12 px, MAYÚSC., tracking .14em, color text-muted, peso 600
│     Perchas Colombia         │   línea 2: nombre de la EMPRESA, 16 px, peso 700, color text, truncado con elipsis
└──────────────────────────────┘
```

- Contenedor: botón de 56 px de alto × 232 px, radio 8, hover `overlay-hover`, foco visible estándar. Logo 28 px a la izquierda (cuadrado rojo con X).
- Nombre de empresa: `session.data.cliente_activo.nombre`; sin sesión/cliente: «REDXORIA» solo (una línea) y sin chevrón.
- **Nunca** muestra «Perchas Colombia AI»; `titleForPath` hoy devuelve `'Perchas Colombia AI'` por defecto: cambiar a `'REDXORIA'`.
- Al activarlo (clic/Enter/Espacio) abre un menú (`role="menu"`, patrón de `UserMenu`: `aria-expanded`, `aria-controls`, Esc y clic fuera cierran, foco devuelto al botón). Ancho 264 px, nivel 1, filas de 44 px:
  1. Cabecera: nombre de persona, correo (14 px `text-2`), rol (`eyebrow` en `brand-fg`; texto «Administrador de la plataforma» exacto, lo comprueba un test).
  2. **Solo administrador:** grupo `eyebrow` «Administración» → enlace «Panel de negocios» (`/clientes`), icono `Building2`. Si el admin está viendo el panel de un negocio, también «Viendo como: {empresa}».
  3. «Tema: Claro/Oscuro/Sistema» (lista de 3 opciones o ciclo; hoy es ciclo, se mantiene).
  4. «Cerrar sesión» (con `LogOut`), texto «Cerrando sesión…» mientras sale.
- El menú de `UserMenu` (avatar a la derecha) **se conserva** con el mismo botón `Cuenta: {nombre}` y los mismos textos, porque `Clientes.test.tsx` y los e2e lo usan; el selector del espacio de trabajo es adicional y duplica «Cerrar sesión» y «Panel de negocios». Para evitar dos `role="button"` con el mismo nombre en la misma pantalla, el botón del selector se llama `Espacio de trabajo: {empresa}` y el ítem «Cerrar sesión» solo existe cuando el menú del selector está abierto (los tests actuales abren `UserMenu` y no el selector, por lo que no ven duplicados).
- **Móvil (<1024 px):** barra superior de 56 px: izquierda botón `Abrir menú` (44 px) + `LogoMark` 24 px + dos líneas («REDXORIA» eyebrow 11 px / empresa 15 px/700 truncada, `max-w` = ancho − 4 botones). El título de página sale de la barra y pasa a un `h1` dentro del contenido (el e2e exige `main h1`). Tema en el menú de la cuenta (se conserva la regla `max-sm:hidden`).
- Pie de la barra lateral: tarjeta «Versión / Último respaldo» se conserva con `surface-2`, 14 px.

### 7.2 Navegación

- Ítem 44 px, radio 8, icono 18 px, texto 15 px/500. Activo: fondo `overlay-selected`, texto `text`, **icono y barra izquierda de 2 px en `--color-brand`**, `aria-current="page"` (lo comprueban tests). Hover: `overlay-hover`.
- Insignia de pendientes (`data-testid="approvals-badge"`, `aria-hidden`): píldora 20 px, fondo `primary-soft`, texto `brand-fg`, `.num`. El span `sr-only` «, N pendientes» se conserva exacto.
- Agrupación: Hoy / Contenido / Rendimiento / Sistema / **Administración** (solo admin). Se renombra la etiqueta del ítem de `Clientes` a **«Panel de negocios»** manteniendo `path: '/clientes'` y `adminOnly: true` (`Clientes.test.tsx` comprueba solo el path).

---

## 8. Login y panel de administrador

### 8.1 Login (`/login`)

**Dos implementaciones con la misma apariencia:** (A) HTML + CSS que sirve el backend (`login_page.py` + `static/login.css`, ya enrutado por Vercel hacia Railway); (B) ruta React `/login` opcional para desarrollo local con Vite (reutiliza la misma hoja `login.css` importada, sin duplicar estilos). La fuente de verdad visual es `login.css`.

Restricciones del HTML servido: CSP `default-src 'none'`: **sin `<script>`, sin atributos `style=""`, sin estilos en línea, sin fuentes externas**. Todo en `/auth/login.css`; fuentes en `/auth/fonts/*.woff2` (el CSP ya admite `font-src 'self'`; hay que añadir en el backend una ruta de archivos estáticos para `/auth/fonts/` — ver F1). El rewrite de Vercel `/auth/:path*` ya las proxea.

Estructura (HTML, manteniendo contratos de pruebas):

```html
<body class="login">
  <div class="halo" aria-hidden="true"></div>
  <div class="grid-dots" aria-hidden="true"></div>
  <main class="card" aria-labelledby="titulo">
    <div class="brand"> {logo 40px} <span class="brand-word">REDXORIA</span> </div>
    <h1 id="titulo">Inicie sesión</h1>              <!-- texto exacto: lo exige e2e -->
    <p class="lead">Entre con la cuenta de Google que su administrador autorizó.</p>
    <p class="notice notice-error" role="alert">…</p>   <!-- o notice-info role="status"; lugar fijo, aria-live implícito -->
    <a class="google" href="/api/auth/google/start">{G} <span>Continuar con Google</span></a>  <!-- ES ENLACE, no botón -->
    <p class="help">…</p>
  </main>
  <footer class="legal"><a>Términos</a> · <a>Privacidad</a></footer>
</body>
```

Restricciones de accesibilidad y pruebas: `h1` = «Inicie sesión» (nombre exacto); el control es un **enlace** (`getByRole('link', {name:'Continuar con Google'})`); el aviso de error es `role="alert"` y contiene «todavía no está configurado» (mensajes de `LOGIN_ERROR_MESSAGES`, no tocar); el aviso informativo `role="status"`; sin desbordamiento horizontal a 360 px; cero violaciones axe serias/críticas en claro y oscuro.

**Fondo (todo en `login.css`):**
- Base `--color-bg` (`#0A0A0B`; el login es oscuro por defecto y sigue `prefers-color-scheme: light` con el mismo sistema de tokens; sin `localStorage` porque no hay JS: si el usuario eligió tema en el panel, el login lo sigue por el SO).
- Halo: `.halo { position:fixed; inset:0; background: radial-gradient(60% 50% at 50% 38%, rgb(229 72 77 / .18), transparent 70%); }` (claro: alfa .10). Es un solo halo rojo, no degradado multicolor.
- Retícula: `.grid-dots { position:fixed; inset:0; background-image: radial-gradient(rgb(255 255 255 / .09) 1px, transparent 1.2px); background-size: 24px 24px; mask-image: radial-gradient(70% 60% at 50% 40%, #000 20%, transparent 75%); }` (claro: puntos negros al .10).
- Ambos con `pointer-events:none` y `z-index:0`; la tarjeta `position:relative; z-index:1`.

**Tarjeta:** ancho `min(380px, 100% - 32px)`, padding 32 px (móvil 24), radio 16, fondo `color-mix(in srgb, var(--color-surface) 88%, transparent)`, borde 1 px `--color-border`, brillo `inset 0 1px 0 rgb(255 255 255/.05)`, nivel de sombra 2, `backdrop-filter: blur(12px)`. Centrada vertical con `min-height:100dvh` y `display:grid; place-items:center`.

**Contenido:**
- Marca: logo 40 px + «REDXORIA» Geist 600 18 px, tracking .14em; centrados, arriba.
- Titular: **Instrument Serif** 36/40 (móvil 32/36), centrado, color `text`: el texto del `h1` sigue siendo «Inicie sesión». Debajo, `lead` 16/24 `text-2`.
- Botón «Continuar con Google»: según 6.1 (blanco), ancho 100 %, alto 48 px, `margin-top:24px`. Hover: fondo `#F8F9FA`; pulsado: `translateY(1px)`; foco: `outline:2px solid #FF8A8F; outline-offset:2px`.
- Estado de carga (al hacer clic, sin JS): CSS `.google:active` y `:focus` solamente; no se puede cambiar el texto sin JS. Se acepta: la navegación a Google es inmediata. En la ruta React (B), el enlace pasa a `aria-busy="true"` con spinner 16 px y texto «Abriendo Google…» en un `<span role="status">`.
- Error: `.notice-error` — fondo `--sem-error-bg`, texto `--sem-error-fg`, borde 1 px al 30 %, icono triángulo SVG 16 px (en línea, presentation attributes), radio 8, padding 12/14, 14/20 px, **fuera del flujo de animación** para que lectores de pantalla lo anuncien al cargar (`role="alert"` ya lo anuncia). Info: mismo patrón con `--sem-info-*`.
- Pie dentro de la tarjeta (`help`, 14 px `text-muted`): «Solo entran los correos que su administrador registró. REDXORIA solo recibe de Google su nombre y su correo.»
- **Pie de página** (`.legal`, fijo abajo, 14 px, `text-muted`, 24 px de margen): «Términos» · «Privacidad» · «© 2026 REDXORIA». Enlaces a `PUBLIC_PRIVACY_URL` (existe) y una URL de términos por definir (**pregunta pendiente al dueño**: hoy solo hay política de privacidad). Objetivo táctil de cada enlace ≥44 px de alto con padding.
- **Fundido de entrada:** `.card { animation: login-in 320ms cubic-bezier(.2,0,0,1) both }`, `@keyframes login-in { from{opacity:0; transform:translateY(8px)} to{opacity:1; transform:none} }`; halo `login-halo 600ms ease-out both` desde opacidad 0. Dentro de `@media (prefers-reduced-motion: no-preference)`; con reducción, aparece directo.
- Contrastes verificados: `text` sobre tarjeta 16.5:1; `text-2` 6.9; `text-muted` ≥4.7; botón Google 16.1; `notice-error` fg `#FF8A8F` / `#3B1114` 7.3.
- Título del documento: «Iniciar sesión · REDXORIA».

### 8.2 Sin sesión (`UnauthorizedScreen`) y cuenta suspendida

- `UnauthorizedScreen`: se rehace con el mismo fondo de halo + retícula (clases compartidas), `LockKeyhole` 40 px en `text-2`, `h1` serif 36 «Su sesión terminó», botón primary «Iniciar sesión». Textos conservados.
- **Cuenta suspendida** (nueva pantalla, componente `CuentaSuspendida` renderizado por `AppShell` cuando `session.data.cliente_activo.estado === 'suspendido'`, igual que hoy `NoClientPanel` para «en preparación»): misma composición centrada; icono `PauseCircle` 40 px en `--sem-aviso-fg`; `h1` serif 36 «Cuenta suspendida»; párrafo 16 `text-2`: «El acceso de {empresa} está en pausa. Sus datos están guardados y no se perdió nada.» Si el admin dejó motivo, línea aparte en `note`: «Motivo: {motivo}». Acción secundaria: «Cerrar sesión»; enlace de contacto con el administrador por correo (`mailto:redxoria@gmail.com`). Sin botón de reintentar.
  - Importante: la suspensión actual deja `operativo: true` y saca a las personas de inmediato (ver diálogo en `Clientes.tsx`); la pantalla se muestra en la próxima petición. **Dependencia backend:** exponer `estado` y `motivo_suspension` en `/api/auth/me` (hoy `cliente_activo` trae `estado`, falta `motivo`).

### 8.3 Panel de administrador de negocios (`pages/Clientes.tsx`, ruta `/clientes`)

Solo visible/utilizable para el correo `redxoria@gmail.com` (la restricción real es del backend; el frontend usa `isAdmin`, como hoy, y `AdminOnlyPanel` para los demás).

**Cabecera:** `h1` «Negocios» (eyebrow superior «Administración»), descripción 16 `text-2`: «Cada negocio tiene sus propios datos, conexiones y personas con acceso.» A la derecha, botón primary **«+ Nuevo negocio»** (icono `Plus` 18; texto accesible «Nuevo negocio»; 44 px).

**Tabla de negocios (superficie única, filas de 48 px):**

| Columna | Contenido |
|---|---|
| Negocio | avatar cuadrado 32 px con inicial (`surface-3`) + nombre 16/600; debajo `n.º {id}` 13 `muted` |
| Estado | chip: «Activo» (éxito), «Suspendido» (error), «En preparación» (aviso) — icono + texto |
| Personas | `.num` «2 con acceso» |
| Último acceso | fecha relativa («hace 2 h») `.num`, con `title` absoluto |
| Acciones | «Entrar al panel» (primary pequeño 40→mantener 44) y menú `⋯` («Suspender acceso», «Reactivar», «Borrar negocio») |

La fila entera NO es un enlace; solo los botones. Al pulsar el nombre se despliega (acordeón) el bloque «Personas con acceso» con el formulario «Dar acceso a {negocio}» (el `aria-label` se conserva). Plataforma (id 1) nunca ofrece «Borrar». Móvil: filas en bloque de 2 líneas con el menú `⋯` a la derecha.

**«+ Nuevo negocio» → panel lateral** (`role="dialog"`, `aria-modal`, `aria-labelledby`): entra desde la derecha, ancho 440 px (móvil: hoja de pantalla completa), radio izquierdo 16, nivel 2, scrim, `useFocusTrap`, Esc cierra, foco inicial en el campo. Contiene el formulario actual: campo «Nombre del negocio» (etiqueta, pista y error conservados), botón primary «Crear cliente» (texto conservado, ver tests) y «Cancelar». Tras crear: cierra, toast «Cliente creado — Ahora dele acceso a sus correos.» y la fila nueva se resalta 2 s (`overlay-selected` que se desvanece).
> Cambio de pruebas inevitable: hoy el formulario está siempre visible. `Clientes.test.tsx` («crea un cliente con el nombre escrito») y `07-multicliente.spec.ts` deben pulsar primero «Nuevo negocio». Es el único cambio permitido; el resto de nombres accesibles no cambia.

**Suspender (diálogo):** título «¿Suspender el acceso de {nombre}?» (conservar), descripción y `keeps` actuales, y **un campo opcional «Motivo (lo verá la persona)»**, `textarea` 3 filas, máx. 200 caracteres, contador 13 px. Botón «Suspender» (danger). Dependencia backend: `setClientState(id, 'suspendido', motivo)`.

**Borrar (diálogo):** título «¿Borrar {nombre} y todos sus datos?» (conservar), texto de `AVISO_BORRAR_CLIENTE`, campo «Para continuar, escriba {nombre}» con `autocapitalize="off"`, botón «Borrar para siempre» deshabilitado hasta coincidir exactamente (conservar `requireText`); sigue pasando por el código de confirmación (`useCodeGate`). Solo disponible con el negocio ya suspendido (regla actual, la prueba la exige: `Borrar cliente` no existe si está activo).

**Sección «Administradores de la plataforma»:** debajo de la tabla, lista continua con los mismos textos; encabezado `h2` «Administradores de la plataforma» (se conserva).

**Estado vacío:** ilustración «tres edificios», serif «Aún no hay *negocios*», acción «+ Nuevo negocio».

---

## 9. Movimiento y retroalimentación

Duración 120–250 ms; curvas existentes en `tailwind.config.ts`: `ease-out` estándar y `panel = cubic-bezier(0.2, 0, 0, 1)`. Nada se mueve en bucle salvo el spinner de carga y el destello del esqueleto.

| Elemento | Propiedad | Duración | Curva |
|---|---|---|---|
| Hover de botones, ítems, filas | color, fondo, borde | 120 ms | ease-out |
| Pulsado de botón | `translateY(1px)` | 80 ms | ease-out |
| Foco de campo | borde + anillo | 120 ms | ease-out |
| Menú desplegable / selector | opacidad + `translateY(-4px→0)` | 140 ms | panel |
| Diálogo / paleta | opacidad + `scale(.98→1)`; scrim sólo opacidad | 180 ms | panel |
| Panel lateral / cajón | `translateX(100%→0)` (cajón de menú: -100%) | 220 ms | panel |
| Cambio de página | `fade-in` opacidad + `translateY(4px→0)` (ya existe) | 200 ms | panel |
| Toast | opacidad + `translateY(8px→0)` | 200 ms | panel |
| Barra de ítem activo | `scaleY` | 160 ms | panel |
| Esqueleto | destello | 1400 ms | linear, loop |
| Fila nueva resaltada | fondo `overlay-selected` → transparente | 2000 ms | ease-out |
| Spinner | rotación | 1200 ms | linear, loop |

- `prefers-reduced-motion: reduce`: ya hay un bloque global en `tokens.css` que reduce animaciones a 0.001 ms; se conserva. Además `scroll-behavior:auto` y esqueleto sin destello.
- No se animan: cifras de KPI (sin contadores que suben), cambio de tema (solo `background-color` 150 ms, ya existe en `index.css`), tablas.
- Retroalimentación: toda acción asíncrona tiene estado «Cargando» en su botón (`loading`) y desenlace anunciado en un toast (`role=status|alert`). La región `aria-live="polite"` del login (aviso) existe en el HTML servidor (role=status/alert).

---

## 10. Voz y copy

Tono: usted, frases cortas, verbos directos, sin jerga técnica ni siglas. Dominio: publicaciones, redes, aprobar, programar, negocio, cliente, respaldo. El producto se llama REDXORIA; el negocio activo es «{empresa}».
Reglas para personas mayores: (1) decir qué pasó, por qué y qué hacer, en ese orden y en una frase cada uno; (2) nunca culpar a la persona; (3) sin códigos de error visibles (van a «Registro de errores»); (4) el botón repite el verbo de la acción («Aprobar», no «Aceptar»); (5) tranquilizar cuando haya riesgo («Sus datos están a salvo»); (6) fechas en palabras («mañana a las 3:00 p. m.»).

Reescrituras (genérico → REDXORIA):

| Antes | Después |
|---|---|
| «Error» | «No se pudo guardar. Revise su conexión e inténtelo de nuevo.» |
| «Operación exitosa» | «Listo. La publicación quedó programada.» (se conserva el texto exacto del e2e) |
| «Sin datos» | «Todavía no hay publicaciones. Cuando apruebe la primera, aparecerá aquí.» |
| «Acceso denegado» | «Esta sección es del administrador. Si la necesita, pídasela a su administrador.» |
| «Sesión expirada» | «Su sesión terminó. Entre de nuevo con Google; sus datos están a salvo.» |
| «Cargando…» | «Buscando sus publicaciones…» |
| «¿Está seguro?» | «¿Suspender el acceso de {negocio}? Nadie podrá entrar hasta que usted lo reactive.» |
| «404 No encontrado» | «No encontramos esa página. Vuelva al inicio o use la búsqueda (Cmd+K).» |
| «Credenciales inválidas» | «Esa cuenta de Google no tiene permiso en REDXORIA. Pregunte a su administrador.» |
| «Falla en el servidor» | «REDXORIA no pudo responder ahora. Sus publicaciones programadas siguen su curso.» |

Etiquetas fijas: «Panel de negocios», «Nuevo negocio», «Cuenta suspendida», «Espacio de trabajo». Nunca «Perchas Colombia AI» en la interfaz, salvo si el negocio activo se llama así (dato, no marca).

---

## 11. Reglas existentes que no se rompen (inventario de pruebas)

No cambiar nombres accesibles, roles ni `data-testid` de la lista; si una fase obliga a cambiarlos, se anota aquí qué prueba se toca.

**Armazón** (`AppShell.test.tsx`, `Sidebar.test.tsx`, e2e):
- `<aside aria-label="Menú lateral">` solo en escritorio; `<nav aria-label="Principal">`; enlace «Dashboard» con `aria-current="page"` en `/`.
- Cajón móvil: `role="dialog"`, `aria-modal="true"`, `aria-label="Menú de navegación"`, `id="menu-cajon"`, `data-testid="drawer-scrim"`, botón «Cerrar menú», botón «Abrir menú» con `aria-expanded` y `aria-controls`; Esc cierra y devuelve el foco al botón «Abrir menú»; atrapa el foco.
- Landmarks `banner` (`<header>`), `main#contenido` (con `tabIndex=-1`), enlace «Saltar al contenido» → `#contenido`, primer elemento enfocable.
- `data-testid="simulator-ribbon"`, texto «SIMULADOR», enlace «Ver cuáles» (`/redes`), sin botón dentro de la cinta, fondo amarillo.
- `data-testid="approvals-badge"` `aria-hidden="true"`; enlace «Por aprobar, N pendientes» / «1 pendiente»; `data-testid="header-pending"`.
- Cuenta: botón «Cuenta: {nombre}», texto «Administrador de la plataforma», botón «Cerrar sesión», redirección a `/login?error=sesion_cerrada`; «Viendo como» (`ViewingAsBar`).
- Todas las pantallas tienen `main h1` visible; sin desbordamiento horizontal a 360/768/1440; objetivo táctil del menú ≥40 px; cero violaciones axe serias/críticas; cero errores de consola y peticiones fallidas.

**Login** (`06-login.spec.ts`): h1 «Inicie sesión»; enlace «Continuar con Google»; `role="alert"` con «todavía no está configurado» en `/login?error=no_configurado`; `/aprobaciones` sin sesión → `/login`.

**Negocios** (`Clientes.test.tsx`, `07-multicliente.spec.ts`): headings de negocio (h2 con el nombre); «Administradores de la plataforma»; «En preparación»; campo «Nombre del negocio» y botón «Crear cliente» (ahora dentro del panel lateral: paso previo «Nuevo negocio»); formulario «Dar acceso a {negocio}» con `input[type=email]`; «Escriba un correo válido…»; botones «Borrar cliente», «Suspender acceso», «Suspender», «Borrar para siempre», «Reactivar», «Entrar al panel», «Ver su panel»; `alertdialog` «¿Borrar {n} y todos sus datos?» con «No se puede deshacer»; etiqueta «Para continuar, escriba {n}» con `autocapitalize="off"`; toast «Cliente borrado»; nav: `navGroupsFor(false)` sin `/conexiones`, `/respaldos`, `/clientes`; `navGroupsFor(true)` los incluye.

**Componentes** (`StatusChip.test.tsx`): 8 estados, icono `svg` `aria-hidden`, `title`, «Omitido» con `border-dashed`, «Procesando» con clase `spin-motion`, «Listo para publicar a mano».

**Flujos de aprobación y códigos** (`03`, `04`, `08`): textos «Programar publicación», «Editar texto», «Guardar texto», «Aprobar», «Rechazar», «Pedir código», «Pedir otro código», «Guardar cambios», «Guardar horarios», «Pausar todo», «Reanudar», «Automatización en pausa/activa», «Cambios sin guardar», «Elegir música de fondo», «Poner esta música», «Cambiar o quitar la música», «Quitar música», y los mensajes de éxito citados. Ningún rediseño reescribe estos textos.

**Accesibilidad permanente:** foco visible 2 px con offset 2 (no `outline:none` sin sustituto), objetivos ≥44×44 (`min-h-touch`/`min-w-touch`), tema Claro/Oscuro/Sistema con `data-theme` (misma lógica de `lib/theme.ts`), `prefers-reduced-motion`, estado nunca solo por color.

---

## 12. Plan de implementación por fases

Cada fase se cierra con: `npm run typecheck && npm run lint && npm test` en verde, `npm run build` sin avisos nuevos, `npm run test:e2e` en verde (los 3 tamaños × 2 temas del login incluidos), y capturas antes/después de `frontend/e2e` (`RESULTADOS/capturas/*`).

### F0 — Cimientos de tokens y fuentes (impacto máximo, esfuerzo bajo)

- Confirmar paquetes con `npm view` (ver aviso 2) y pasar por `dependency-checker`.
- `frontend/package.json` (+ lockfile): añadir `@fontsource-variable/geist`, `@fontsource-variable/geist-mono`, `@fontsource/instrument-serif`; quitar los 3 paquetes antiguos tras el paso.
- `frontend/src/main.tsx`: cambiar imports de fuentes (3.1).
- `frontend/src/styles/tokens.css`: reescribir los bloques `:root/[data-theme=light]`, `[data-theme=dark]` y el espejo `@media (prefers-color-scheme: dark)` con las tablas 2.1–2.4. Default sin atributo = **oscuro**: invertir la lógica (`:root` oscuro; claro con `[data-theme='light']` y `@media (prefers-color-scheme: light) { :root:not([data-theme]) {…} }` si la preferencia guardada es «Sistema»). **Decisión del dueño:** ¿oscuro por defecto aunque el SO esté en claro? (recomendado: sí; «Sistema» sigue al SO).
- Añadir `--overlay-*`, `--color-brand`, `--color-brand-fg`, `--color-primary-press` y las sombras de 4.
- `frontend/tailwind.config.ts`: mapear `brand`, `brand-fg`, `overlay`; `fontFamily` (`display`→Geist, `sans`→Geist, `mono`→Geist Mono, `serif`→Instrument Serif); `fontSize` según 3.2 (añadir `hero`); `borderRadius` (sm 6, md 8, lg 12, xl 16); `colors.chart` y `st-*` sin cambiar nombres.
- `frontend/src/styles/index.css`: `body` sin `font-feature-settings`; `.card` pasa a radio `lg`, sin sombra en oscuro; `.card-link` sin `translateY`, solo borde `border-strong`; `.skeleton` con destello; `.field-control` con fondo `surface-3` y anillo de marca; flecha de `select` en color de `text-2` del tema; `.eyebrow`.
- `frontend/src/lib/theme.ts`: valor por defecto = «Sistema» y que sin preferencia se aplique oscuro (ver decisión).
- Verificación: build, tests Vitest (los de `StatusChip` no dependen de colores), captura de las 20 pantallas del e2e. Terminado cuando todo el panel se ve grafito/rojo sin tocar un solo componente.

### F1 — Login y pantallas sin sesión (impacto máximo de percepción)

- `backend/app/auth/static/login.css`: reescribir completo (halo, retícula, tarjeta 380, botón blanco, `@font-face` locales, fundido, `prefers-color-scheme`, `prefers-reduced-motion`).
- `backend/app/auth/static/fonts/`: Geist-Variable latin `.woff2`, InstrumentSerif-Regular latin `.woff2` (tomados del paquete npm; licencia OFL, guardar `OFL.txt`).
- `backend/app/api/auth.py` (donde se monta `/auth/login.css`): servir `/auth/fonts/{archivo}` con lista blanca de nombres y `Cache-Control: public, max-age=31536000, immutable`, `Content-Type: font/woff2`; no tocar el CSP (ya `font-src 'self'`). Añadir test en `backend/tests/auth/test_login_google.py` (200 con `font/woff2`, 404 para otros nombres, sin `..`).
- `backend/app/auth/login_page.py`: nuevo `_LOGO` (X), título «Iniciar sesión · REDXORIA», marca «REDXORIA», pie `footer.legal`, mismos `h1`, enlace, `role`; conservar `html.escape` y mensajes fijos.
- `frontend/src/components/layout/UnauthorizedScreen.tsx` y `frontend/src/components/ui/Logo.tsx` (nuevo logo y wordmark «REDXORIA»).
- Opcional (B): `frontend/src/pages/Login.tsx` + ruta `login` fuera de `AppShell` en `App.tsx`, importando `login.css`.
- Verificación: `06-login.spec.ts` (6 combinaciones + 2) y capturas; comprobar el login real con CSP (consola sin violaciones); contraste con axe. Terminado: h1/enlace/alert intactos, fundido OK, 360 px sin desbordamiento.

### F2 — Armazón: selector de espacio, navegación, barra superior, Cmd+K

- Nuevo `frontend/src/components/layout/WorkspaceSwitcher.tsx`; editar `Sidebar.tsx` (sustituye `<Logo/>`), `Topbar.tsx` (variante móvil de 7.1, botón «Buscar»), `AppShell.tsx` (cuenta suspendida, paleta, ancho de 264 px sin cambios), `nav.ts` (label «Panel de negocios», `titleForPath` por defecto «REDXORIA»), `UserMenu.tsx` (sin cambios de texto).
- Nuevo `frontend/src/components/layout/CommandPalette.tsx` (+ test).
- Nuevo `frontend/src/components/ui/CuentaSuspendida.tsx` (en `components/layout/ClientGate.tsx` junto a `NoClientPanel`).
- Tests nuevos: `WorkspaceSwitcher.test.tsx` (muestra «REDXORIA» y empresa; admin ve «Administración → Panel de negocios»; cliente no; Esc devuelve foco), `CommandPalette.test.tsx` (abre con Ctrl+K, flechas, Enter navega, Esc).
- Verificación: `AppShell.test.tsx`, `Sidebar.test.tsx`, `Clientes.test.tsx` sin tocar y en verde; e2e `01`, `02-teclado`, `07`; captura de la esquina a 360 y 1440 px.

### F3 — Biblioteca de componentes (`components/ui/*`)

- `Button.tsx` (variantes de 6.1), `FormField.tsx` y `MoneyInput.tsx` (6.2), `DataTable.tsx` (6.3), `KpiCard.tsx` + nuevo `Sparkline.tsx` (6.4), `StatusChip.tsx` (solo clases; textos y atributos intactos), `Skeleton.tsx` (6.8), `EmptyState.tsx` + nuevo `ui/illustrations.tsx` (5 SVG), `ConfirmDialog.tsx` (6.9), `Toast.tsx`, `PageParts.tsx` (`PageHeader` con eyebrow opcional), `SimulatorBadge.tsx` (solo forma, mismo color).
- Verificación: `ConfirmDialog.test.tsx`, `ConfirmationCodeDialog.test.tsx`, `StatusChip.test.tsx`, `DashboardAvisos.test.tsx` en verde.

### F4 — Panel de negocios (admin)

- `frontend/src/pages/Clientes.tsx` (tabla 8.3, panel lateral, diálogo con motivo, estado vacío), nuevo `components/ui/SidePanel.tsx` (reusa `useFocusTrap`), `api/auth.ts` (`setClientState(id, estado, motivo?)`, tipos `motivo_suspension`).
- Backend: `backend/app/api/...` rutas `admin/clientes` aceptan `motivo` opcional (máx. 200) y `/api/auth/me` devuelve `estado` y `motivo_suspension`. **Requiere decisión del dueño** (cambio de API y de base de datos: columna `motivo_suspension`). Comprobar que solo `redxoria@gmail.com` es administrador (depende de `scripts/Crear-Administrador.ps1` y de la lista de administradores del backend, no del frontend).
- Pruebas: actualizar `Clientes.test.tsx` y `07-multicliente.spec.ts` para abrir «Nuevo negocio» primero; añadir un test de «Suspender con motivo» y otro de `CuentaSuspendida`.
- Criterio: se puede crear, suspender (con motivo), reactivar y borrar (escribiendo el nombre y el código) sin mouse.

### F5 — Pantallas, una por una

| Pantalla (archivo) | Cambios | Criterio de «terminado» |
|---|---|---|
| Dashboard (`pages/Dashboard.tsx`, `dashboard/DashboardAvisos.tsx`) | franja de 4 KPI con sparklines, lista «Qué sigue» como lista continua, avisos con `sem-*` | un solo nivel de tarjeta; `DashboardAvisos.test.tsx` verde; <2 s a ver la primera cifra con esqueleto |
| Calendario (`pages/Calendario.tsx`, `calendario/ProposalsSection.tsx`) | rejilla, píldoras por red, vista previa lateral (6.11) | previa accesible con teclado; `Calendario.test.tsx` verde; 360 px sin desbordamiento |
| Por aprobar (`pages/PorAprobar.tsx`, `approvals/ApprovalCard.tsx`, `MusicDialog.tsx`) | tarjeta con vista previa a la izquierda y acciones fijas abajo; «Aprobar» primary, «Rechazar» secondary | `PorAprobar*.test.tsx`, `03`, `08` verdes; botones ≥44 px |
| Publicar (`pages/Publicar.tsx`) | formulario en una columna con pasos numerados | `Publicar.test.tsx` verde |
| Historial (`pages/Historial.tsx`) | tabla de 40 px con chips, filtros en barra | sin tarjeta por fila |
| Drive (`pages/Drive.tsx`, `conexiones/DriveBrowser.tsx`) | árbol y rejilla de miniaturas con esqueleto | estado vacío «Drive sin conectar» |
| Campañas (`pages/Campanas.tsx`, `campanas/PromotionsPanel.tsx`) | lista con estado y fechas `.num` | |
| Estadísticas (`pages/Estadisticas.tsx`) y Analítica (`pages/Analitica.tsx`, `analitica/*`) | colores de redes de 2.4, marcadores distintos, tabla alternativa bajo cada gráfico | `Analitica.test.tsx` verde; gráficos legibles en claro/oscuro |
| Conexiones (`pages/Conexiones.tsx`, `conexiones/*`) | filas de conexión con chip de estado, secciones en lista | `Conexiones.test.tsx` verde |
| Respaldos (`pages/Respaldos.tsx`) | lista con fecha/tamaño `.num`, botón «Crear respaldo» primary | |
| Configuración (`pages/Configuracion.tsx`, `configuracion/Tabs.tsx`) | pestañas con subrayado de marca 2 px, formularios en secciones | `Configuracion.test.tsx`, `02-teclado` verdes |
| Negocios (ver F4) | | |
| Login (ver F1) | | |
| NotFound (`pages/NotFound.tsx`) | ilustración + serif «No encontramos esa página» + acción «Ir al inicio» | un `h1` |
| Resto (Prioridades, Competidores, Fuentes, Errores, Redes, Horarios, Control, Notificaciones, Privacidad) | solo heredan F0–F3; revisar capturas | sin regresiones en `01-pantallas` |

Cada fila se verifica con: Vitest de su archivo, la captura del e2e en 360/768/1440 en oscuro y claro, y axe sin serias/críticas.

### F6 — Pulido y cierre

- Barrido de los hex directos en `*.tsx`: `Grep` de `#[0-9a-fA-F]{3,6}` fuera de `tokens.css`/ilustraciones; mover a tokens.
- Comprobar contraste automático con axe en todas las pantallas (claro y oscuro).
- Actualizar `docs/DISENO.md` (sección 13) con un puntero a este documento, y la bóveda de Obsidian REDXORIA.
- Pasar `preservador` y `security-auditor` (regla permanente) antes de dar por terminado.

---

## 13. Decisiones y preguntas pendientes para el dueño

1. **Tema por defecto:** ¿oscuro siempre al primer ingreso, o seguir al sistema? (recomendado oscuro.)
2. **Términos:** hoy solo existe la política de privacidad; el pie de login pide «Términos». ¿Hay un documento o se redacta? (pasa por `terminos-legales`.)
3. **Motivo de suspensión:** requiere cambio de base de datos y de API (F4). ¿Se aprueba?
4. **Logotipo:** la «X» sobre cuadrado rojo es una propuesta; ¿hay un logo previo de REDXORIA?
5. **Paquetes de fuentes:** confirmar con `npm view` (no verificado en esta sesión) y aprobar quitar IBM Plex y Fraunces.
6. **Paleta de comandos** `Cmd+K` y vista previa al pasar el puntero en calendario: son extras; se pueden diferir a una segunda entrega si el plazo aprieta (F2/F5 siguen funcionando sin ellos).

## 14. Orden recomendado por impacto/esfuerzo

F0 (todo el panel cambia con pocos archivos) → F1 (primera pantalla visible) → F2 (esquina REDXORIA + empresa, lo que pidió el dueño) → F4 (panel de negocios) → F3 (componentes) → F5 (pantallas) → F6. F3 puede ir antes de F4 si se prefiere reutilizar `SidePanel` y `Sparkline` desde el principio.
