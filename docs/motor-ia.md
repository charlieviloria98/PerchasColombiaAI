# Motor de IA (Fase 5)

Genera textos comerciales y análisis con Claude, con la IA siempre detrás de un validador
determinista. Código en `backend/app/ai/`; pruebas en `backend/tests/ai/`.

## Piezas

| Archivo | Responsabilidad |
|---|---|
| `ai/ports.py` | Puerto `TextProvider` (`generate_copy`, `analyze`, `is_simulated`). |
| `ai/models.py` | Contexto de entrada de lista blanca, `AuthorizedFacts`, esquemas de salida y resultados. |
| `ai/prompts.py` | System prompts congelados y versionados; constructor de prompts con delimitadores. |
| `ai/claude_provider.py` | `ClaudeProvider`: SDK oficial `anthropic` 2.8.0, errores, refusal, truncado, costos. |
| `ai/transport.py` | Transporte `httpx2` con la política de `core/http.py` (lista blanca, IP públicas). |
| `ai/simulated.py` | `SimulatedTextProvider` (SIMULADO, determinista, sin red). |
| `ai/validators.py`, `ai/emoji.py` | `CopyValidator` y `AnalysisValidator` deterministas. |
| `ai/revalidator.py` | `CopyRevalidator` + `DbFactsProvider`: el validador como `Revalidator`. |
| `ai/costs.py` | `CostGuard`: topes, avisos, registro en `ai_generations` y `ai_usage_daily`. |
| `ai/service.py` | `CopyService`: genera, valida, regenera (máx. 2), descarta y pausa. |
| `ai/pricing.py` | Modelos permitidos y tabla de precios (micro-USD). |
| `api/ai_settings.py`, `schemas/ai.py` | `GET/PUT /api/settings/ai`. |

## Uso del SDK (llamada exacta)

```python
client = anthropic.Anthropic(
    api_key=<SecretStore "anthropic_api_key">,
    base_url="https://api.anthropic.com",      # explícita: el entorno no puede redirigir
    http_client=<httpx2.Client con AllowListTransport + PinnedSyncTransport>,
    max_retries=0,                             # reintentos propios: cada petición HTTP reserva presupuesto (M-02)
)
response = client.beta.messages.create(
    model="claude-opus-5-5",                   # ia.modelo; solo opus/sonnet/haiku 5.5
    max_tokens=6000,                           # copy; análisis 10000; reintento por truncado 16000
    system=[{"type": "text", "text": COPY_SYSTEM_PROMPT,
             "cache_control": {"type": "ephemeral"}}],
    messages=[{"role": "user", "content": <prompt variable>}],
    output_config={"effort": "low",            # copy: ia.effort_copy; análisis: ia.effort_analisis
                   "format": {"type": "json_schema", "schema": anthropic.transform_schema(CopyDraft)}},
    betas=["server-side-fallback-2026-07-01"], # solo Opus 5.5 y Sonnet 5.5 (Haiku da 400)
    fallbacks="default",
)
```

Sin `temperature`, `top_p`, `top_k`, `thinking`, `tools`, `tool_choice` ni prefill.

### Por qué `create` + `output_config.format` y no `messages.parse`

`messages.parse` valida el JSON dentro del SDK y lanza `ValidationError` antes de que el código
pueda leer `stop_reason` (respuesta truncada) o `usage` (los tokens ya se facturaron), y no
acepta `fallbacks`/`betas` fuera de `beta.messages`. Aquí se usa el mismo contrato
(esquema Pydantic -> `transform_schema` -> JSON validado con Pydantic) pero se revisa primero
`stop_reason` y se registra siempre `usage`. Los `maxLength` los aplica Pydantic del lado cliente,
porque el esquema del servidor no los admite.

### Cliente HTTP

`anthropic` 2.x usa `httpx2` (no `httpx`) y rechaza objetos de `httpx`, así que no se puede pasar el
`SafeHttpClient` de `core/http.py`. `ai/transport.py` replica la misma política con
`httpx2`: solo HTTPS, puerto 443, host exacto `api.anthropic.com`, sin credenciales en la URL,
sin proxies ni entorno, sin redirecciones, todas las IP resueltas deben ser públicas y se conecta a la
IP validada (anti-rebinding). Reutiliza `assert_public_addresses`, `default_resolver` y
`BlockedRequestError` de `core/http.py`. Nota: la clave viaja en `Authorization: Bearer` (así lo
envía el SDK 2.8.0). La prueba F1-14 que busca `httpx.Client(` no se ve afectada (`httpx2.Client(`).

### Caching

El system prompt es una constante sin fechas ni IDs; lleva `cache_control` en su propio bloque
(no a nivel superior, para no escribir en caché el mensaje variable). Se verifica byte a byte entre
llamadas. El caché solo se activa cuando el prefijo supera el mínimo del modelo; `usage` registra
`cache_read_input_tokens` y `cache_creation_input_tokens`.

### Rechazos, truncado y fallback

* `stop_reason == "refusal"` -> `AIRefusalError(category)` con `stop_details.category`; se registra.
* `max_tokens` -> un único reintento con 16 000 tokens; si vuelve a truncarse, `AITruncatedError`.
* Cualquier otro `stop_reason` distinto de `end_turn` -> `AIUnexpectedStopError`.
* Fallback de servidor (`fallbacks="default"` + beta `server-side-fallback-2026-07-01`) en Opus y
  Sonnet. Si respondió el modelo de reemplazo (`usage.iterations`, tipo `fallback_message`) se
  factura cada tramo con el precio de su modelo y `meta.fallback_used` queda en `True`.

### Errores (mensajes en español, sin la clave)

| SDK | Dominio | ¿Reintentable? |
|---|---|---|
| `BadRequestError` | `AIBadRequestError` (o `AIBillingError` si "credit balance") | no |
| `AuthenticationError`, `PermissionDeniedError` | `AIAuthError` | no |
| `NotFoundError` | `AIModelNotFoundError` | no |
| `RateLimitError` | `AIRateLimitError(retry_after_seconds)` | sí |
| `APIStatusError` >= 500 / 529 | `AIServerError` | sí |
| 402 | `AIBillingError` | no |
| `APIConnectionError`, `APITimeoutError` | `AIConnectionError` | sí |

El SDK va con `max_retries=0`: `ClaudeProvider` reintenta él mismo (hasta 3 peticiones por ronda) 408/409/429/5xx y
conexión, y CADA petición HTTP (también el reintento por truncamiento) reserva presupuesto antes de salir (M-02).
El motor de colas añade los suyos.

## Validador determinista (`CopyValidator`)

No tiene parámetro para desactivarse; solo se pueden ampliar la lista de bloqueo y los emoticonos.
Reglas: EMOJI (rangos Unicode, ZWJ, selectores de variación, banderas, keycaps, etiquetas, y todo
carácter de categoría `So`), CONTROL (control, ancho cero, bidi), DINERO, AFIRMACION, MATERIAL,
BLOQUEO (con tildes, mayúsculas, leetspeak y letras repetidas), URL, CORREO, TELEFONO, MENCION,
LONGITUD, HASHTAG, IDIOMA, VACIO, STOP_REASON y CARACTER.

C-01 (auditoría): además de las reglas anteriores hay una LISTA BLANCA de caracteres (tras NFC): ASCII
imprimible, `
`, letras con tilde/ñ/ü, `¿¡«»“”‘’–—…°№`. Todo lo demás (marcas invisibles Mn/Me/Cf como U+034F,
U+180B-D o U+17B4-5; homoglifos como ı, ᴅ, ɡ, ɘ o cirílico; dígitos y `٪` no ASCII; separadores raros) se rechaza
con CARACTER/CONTROL. Para que el resto de reglas lo vea igual, el texto se canonicaliza (NFKC, sin invisibles,
homoglifos y dígitos a ASCII). Teléfono = 7 o más dígitos con hasta 3 separadores (no `:`) entre ellos, o dígitos
escritos con letras. URL = cualquier `token.token` cuyo dominio no esté autorizado (sin lista de TLD), tras
desofuscar `[.]`, `(.)`, ` . `, `(at)`; correos igual. Cifras sin símbolo (`25 lucas`, `25K`, `50 off`, `25 000`,
`desde 25`, `cincuenta por ciento`, `mitad de`, `paga 2 lleva 3`) cuentan como cifra comercial. Los emoticonos
ASCII (`8)`, `:/`, `>.<`, `uwu`...) y cualquier no-ASCII fuera de la lista se rechazan. Los emojis NO están
permitidos (no hay lista autorizada). Un texto que supera el límite de la red + 500 devuelve solo LONGITUD sin
ejecutar el resto (B-01); los regex de contacto son lineales (prueba con 50 000 caracteres).

### C-01, segunda reauditoría: reglas estructurales de lista blanca (`ai/structural.py`)

Las listas negras de patrones ASCII fallaron dos veces (`70 dcto`, `300:987:6543`,
`web:perchas-tienda.com`, `p e t r o`, `:]`...). Ahora, además de las reglas anteriores, se aplican
cinco reglas que describen lo PERMITIDO, sobre el texto canonicalizado y plegado (y sobre una forma
compactada para lo deletreado):

1. **NUMERO**. Todo dígito debe formar parte de un número que esté en `AuthorizedFacts`: precios,
   cifras de promociones vigentes y de afirmaciones aprobadas, fechas de vigencia (día, mes, año,
   `dd/mm`, `dd/mm/aaaa`) y el teléfono/WhatsApp oficial. Se comparan solo los dígitos
   (`45.000` = `45000`). **Lista de números inocuos: vacía.** Números en letras: se rechazan 2 o más
   seguidos, uno junto a una unidad o símbolo (`por ciento`, `x ciento`, `pesos`, `mil`, `lucas`,
   `off`, `dcto`, `c/u`, `por uno`...), uno detrás de una palabra de precio (`desde`, `solo`,
   `vale`, `cuesta`, `precio`, `paga`) y la mezcla de dígitos y letras (`300 nueve ocho siete`).
2. **URL**. Se retiran los hosts autorizados (y `wa.me`/`api.whatsapp.com` con el número oficial) y se
   rechaza cualquier `etiqueta SEPARADOR tld` con un TLD conocido. Separadores: cualquier racha de 1 a
   3 signos, `_`, `[.]`, `(.)`, `(punto)`, `punto`, `dot`, con o sin espacios. Los TLD que son
   palabras comunes (`me`, `es`, `la`, `tienda`, `shop`, `online`, `info`, `app`...) solo cuentan con
   `.` `,` `;` `_` pegados. También se rechazan `http`, `https`, `ftp` y `www` sueltos.
3. **ESPACIADO**. Toda secuencia de 3 o más letras/dígitos sueltos separados por espacios, puntos,
   guiones o guiones bajos se rechaza siempre, salvo `S.A.S.`, tallas (`S M L XL`) y conectores
   de una letra (`y o a e u`). La lista de bloqueo se busca también en la forma compactada
   (`p e t r o`, `p.e.t.r.o`, `pe-tro`, `a p e t r o` -> BLOQUEO).
4. **AFIRMACION** (promesas). Garantía, devolución (`te devolvemos`, `te regresamos la plata`),
   plazos (`despach*`, `entreg*`, `llega hoy/mañana`, `lo recibes mañana`, `mismo día`), envío y
   domicilio, gratis/regalo/obsequio, descuentos sin cifra (`dcto`, `rebaja`, `oferta`, `mitad`,
   `medio precio`, `2x1`, `paga 2 lleva 3`), superlativos de venta (`más vendidos`) y propiedades de
   la tela (`antifluido`, `impermeable`, `antibacterial`...). Cada patrón solo pasa si el MISMO
   patrón aparece en las condiciones comerciales autorizadas (lista en `PROMISE_PATTERNS`).
5. **EMOJI**. Un token sin ninguna palabra de 2+ letras que contenga un símbolo de cara
   (`: ; = ^ * < > ( ) [ ] { } | / \ ~ _ '`) se rechaza, salvo la puntuación española
   (`...`, `¿¡`, `!!`, `?!`, `-`, `—`); también una cara pegada a una palabra (`camisetas:)`) o
   separada por un espacio (`: )`).

Cambios visibles para el dueño: un horario (`8:00 a 17:00`), un año, una talla numérica o cualquier
otra cifra solo se publica si está en las afirmaciones aprobadas o en una promoción vigente. Las
enumeraciones `a)`, `b)` se rechazan como emoticono (usar `a.` o guiones). Los hashtags con números
también pasan por la regla 1. Los nombres de producto configurados (`AuthorizedFacts.product_names`,
campo nuevo opcional) autorizan SOLO sus propios números ("Polo Ref 105"): `CopyService` añade el del
contexto y `DbFactsProvider` los de la campaña del destino al publicar. Banco de 45 textos legítimos (`tests/ai/test_c01_estructural.py`): las
reglas nuevas no rechazan ninguno; 1 de 45 (2,2 %) lo rechaza una regla anterior (`entreg*` sin su
contexto aprobado), y se mantiene a propósito.

### C-01, reauditoría final: R-05 a R-09

- **R-05, números ligados a su ROL** (`structural.number_uses`, `StructuralFacts.number_ok`). Cada
  número se clasifica por sus fichas vecinas (2 antes y 3 después, sin cruzar `. ! ? ; :`):
  DESCUENTO (`%`, `dcto`, `descuento`, `off`, `rebaja`, `ahorra`, `menos`, `en todo`, `2 x 1`,
  `2 por 1`...), PRECIO (`$`, `pesos`, `cop`, `mil`, `k`, `lucas`, `desde`, `vale`, `cuesta`,
  `solo`, `precio`, `c/u`, `cada`, formato `45.000`), FECHA (`dd/mm`, mes detrás, `hasta el 28`,
  año suelto), HORA (`8:00`), TELEFONO (7 dígitos o más sin pista de precio), COMPOSICION
  (`100 % algodón`) y, si no tiene ninguno, `OTRO:<unidad>` (`30 días` -> `OTRO:dia`). Reglas:
  un descuento solo vale si una promoción VIGENTE tiene esa cifra con el mismo rol, el mismo tipo
  (`% de descuento` no es `dcto` ni `por ciento`) y el mismo alcance (`en bordados
  personalizados` detrás, o sus palabras en la misma frase si la cifra la cierra), sin palabras que
  lo amplíen (`en todo`, `adicional`, `extra`, `acumulable`). Precios, horarios, composición y
  `OTRO` necesitan el par (cifra, rol) en precios, afirmaciones aprobadas o promociones. Las fechas
  solo valen si son de la vigencia (o de una afirmación aprobada, p. ej. `desde 2015`). Un
  teléfono que no sea el oficial siempre se rechaza. Un número con dos roles (ambiguo) solo pasa si
  aparece igual de ambiguo en los datos, así que en la práctica se rechaza. Los números de
  `product_names` se tapan solo DENTRO del nombre exacto (o de su forma de hashtag `#poloref105`),
  y no se tapan si el nombre queda pegado a una pista de precio o descuento (`Camiseta 50 % off`).
  `AuthorizedFacts` no cambia: el rol de cada cifra autorizada sale de su propio texto con el
  mismo clasificador (`Garantía de 30 días` autoriza `30` como `OTRO:dia`, nunca como descuento).
  Limitación: los precios no están ligados a un producto concreto (`authorized_prices` es una
  lista de textos).
- **R-06**. Romanos (`XXV`, `xxv`, `X X V`, `XXVmil`) junto a una pista de cantidad o precio
  (también `a`, `en`, `por`, `quedan`); las tallas `M`, `L`, `XL` solo cuentan junto a una unidad
  (`XL lucas`). `Pío XII` sin contexto pasa. Números en letras pegados (`cincuentamil`,
  `veinticincomil`, `dosmil`, `dosxuno`) y con `x` (`2xuno`, `dos x uno`). `lucas`, `barras`,
  `palos` y `k` junto a cualquier cantidad (dígitos, letras, romanos, `unas`) -> DINERO.
- **R-07**. `check_blocklist` une ventanas de 2 a 4 fichas seguidas de 4 letras o menos (y su
  forma leet) y las compara con la lista de bloqueo: igualdad para todos los términos y subcadena
  para los de 5 letras o más (`pet ro`, `ur ibe`, `du que`, `pe tro`, `a pet ro`). Las ventanas
  formadas solo por palabras comunes (`casi no`, `por no`, `para más`) se omiten.
- **R-08**. Nuevas familias en `PROMISE_PATTERNS`: regalo (`regalamos`, `de regalo`, `te lo
  regalamos`, `de cortesía`, `premio`), flete y envío incluido, `lo mandamos ya`, tiempos
  (`volando`, `en un día`, `en 24 h`, `enseguida`, `express`), propiedades (`resistente al agua`,
  `a prueba de`, `repele`, `no se destiñe`, `no encoge`, `antimanchas`, `de por vida`), riesgo
  (`cero riesgo`, `sin riesgo`, `100 % seguro`, `satisfacción garantizada`) y el alcance de un
  descuento (`descuento ... en todo`, `adicional`). **Es una lista negra**: con ADR-021 (el dueño
  aprueba cada publicación y se revalida al aprobar y al publicar) es defensa en profundidad, no
  el control principal. `regalar` (lo que hace el cliente) sigue permitido.
- **R-09**. Emoticonos `o.O`, `O.o`, `o_O`, `T.T`, `u.u` (letras de ojo con `.` o `_`) y `xD`, `XD`.

Cambios visibles para el dueño: un descuento se escribe como en la promoción
(`20% de descuento en bordados personalizados`; `20% en todo` o `20 dcto` se rechazan); la
cifra de la garantía, de una fecha o de un nombre de producto ya no sirve como precio o descuento;
`regalo`, `de regalo`, `flete`, `express`, `de por vida` solo pasan si están en las condiciones
autorizadas. Banco legítimo: 67 textos, 1 rechazado (1,5 %, el mismo falso positivo anterior).
Todo es lineal: 50 000 caracteres por debajo de 0,2 s (pruebas en `tests/ai`).

### F-05 (auditoría final): C-01 residual, sinónimos y hashtags

- **Hashtags descompuestos** (`validators.decompose_hashtag`): `#llegaManana` -> `llega Manana`,
  `#Petro2026` -> `Petro 2026`, `#DIANBogota` -> `DIAN Bogota`, `#envio_gratis` -> `envio gratis`
  (cortes minúscula/Mayúscula, MAYÚSCULAS/Palabra y letra/cifra). Cada hashtag descompuesto se
  añade, en su propia línea, al texto sobre el que corren TODAS las reglas de contenido (bloqueo,
  DINERO, AFIRMACION y las estructurales); el hashtag original se sigue analizando igual. Los
  nombres de producto valen también en su forma descompuesta (`#poloref105` -> `poloref 105`).
- **Bloqueo por raíces** (`DEFAULT_BLOCK_ROOTS`): al comienzo de una palabra con cualquier
  terminación (`petris`, `petric`, `uribis`, `duquis`, `politic`, `elecci`, `elector`, `vot`,
  `candidat`, `president`, `senador`, `comunist`, `guerriller`, `paz total`, `pacto historico`...),
  también en las formas leet, compactadas, deletreadas y partidas (`pe tris ta`, `p3tr1sta`,
  `v o t a r`). Se eligieron para no tocar palabras del oficio: `electricista`, `lado izquierdo`,
  `alcaldía`, `gobernación`, `devoto` y `campaña` siguen pasando.
- **Números**: decenas compuestas pegadas con `i` o `y` (`treintaicinco`, `cuarentaydos`) cuentan
  como número siempre; nuevas palabras de precio (`sale`, `salen`, `cobramos`, `apenas`) y pista
  con conector (`descuento de treinta`, `valen a cuarenta`).
- **Jerga monetaria**: `lukas`, `luquitas`, `lukitas`, `luks` además de `lucas`, `barras`, `palos`,
  `k` y `mil`. Junto a una cantidad o, aunque no haya cifra, detrás de un verbo de precio (`vale
  lukas`, `sale en k`, `a solo mil`) -> DINERO.
- **Nuevas familias de AFIRMACION** (solo pasan si el mismo patrón está en las condiciones
  autorizadas): tiempos (`en una hora`, `en minutos`, `en horas`, `hoy mismo`, `ya mismo`, `listo
  en`), cambios (`lo cambiamos`, `te lo cambiamos`, `si no te gusta`), durabilidad (`para
  siempre`, `eterno`, `nunca se rompe`, `no se descose`, `hidrófugo`), sorteos y concursos
  (`sorteo`, `rifa`, `concurso`, `gana`, `ganate`, `participa`: en Colombia los regula Coljuegos,
  así que exigen una promoción vigente que los nombre) y regalos (`yapa`, `de yapa`, `ñapa` con
  tilde, `encima te damos`). `ñapa` se busca antes de quitar la tilde porque `napa` es un cuero.
- Cambio visible: `hoy mismo` y `si no te gusta` ya no pasan sin respaldo. Banco legítimo ampliado
  con 10 textos con hashtags normales (`#Bordados #Barranquilla #DotacionesEmpresariales`...): 77
  textos, 1 rechazado (1,3 %, el mismo falso positivo de siempre). Sigue siendo una lista negra:
  con ADR-021 es defensa en profundidad; el control principal es la aprobación del dueño.
- Pruebas de linealidad (P-34): mediana de 3 ejecuciones por debajo del límite o, si la máquina
  está cargada, crecimiento lineal (10 veces más texto no tarda más de 30 veces más, con el mínimo
  de 5 ejecuciones). `tests/ai/test_f05_residual.py` cubre la carga exacta y cada hashtag en
  `validate` y `CopyRevalidator` (FB, IG y WA).

R-02: ante un timeout de lectura, una conexión cortada después de enviar, un 5xx o una cancelación,
la reserva NO se liquida en 0: se liquida con el costo MÁXIMO reservado y ese costo entra en
`ai_usage_daily` (en `commercial_data["trazabilidad"]["costo_no_confirmado_micro_usd"]` queda cuánto
es "no confirmado"). Si la excepción no es de dominio (cancelación), `CostGuard.budget_scope` anota lo
retenido en `ai_usage_daily` con el modelo `no_confirmado`; si ni eso se puede, la reserva queda
retenida hasta reiniciar (fallo seguro). Se liquidan en 0 los 4xx (la API rechaza antes de generar) y
los fallos antes de enviar (`ConnectError`, `ConnectTimeout`, `PoolTimeout`, destino bloqueado). Tras
un timeout de lectura no se reintenta en la misma ronda; los 5xx sí (cada intento reserva y cuenta).

Las cifras, descuentos, garantías, plazos, materiales, teléfonos, URLs, correos y menciones solo se
aceptan si coinciden literalmente con `AuthorizedFacts` (promociones vigentes según el `Clock`,
precios y afirmaciones aprobados, contactos de la configuración). Las afirmaciones se comparan con su
contexto inmediato: "garantía de 30 días" aprobada no autoriza "garantía de por vida".

Límites conservadores por red:

| Red | Caracteres (texto + CTA + hashtags) | Hashtags |
|---|---|---|
| Instagram | 2 000 (real 2 200) | 10 |
| Facebook | 2 000 | 5 |
| TikTok | 2 000 (real 2 200) | 8 |
| WhatsApp (Estado) | 650 (real 700) | 3 |

Símbolos `(c)`, `(r)`, `TM` también se rechazan (son `Extended_Pictographic`). Se permiten `°` y `N°`.

Flujo de `CopyService`: tope de costo -> proveedor -> validador -> hasta 2 regeneraciones solo de las
redes que fallaron -> descarte con motivo. Con 3 resultados rechazados seguidos se crea una
notificación crítica y se llama a `on_pause` (la pausa global). A-02: la sesión se confirma ANTES de llamar a
`on_pause` (que abre su propia conexión `BEGIN IMMEDIATE`); si `on_pause` falla se registra, se crea una
notificación crítica y no se revierte la fila del rechazo. `main.py` activa además la pausa de seguridad
(`app.state.automation_paused`) si la pausa persistente falla.

M-02: `CostGuard.reserve/settle/release_held` y `budget_scope()` (compuerta por `ContextVar`, `ai/budget.py`)
reservan el costo máximo estimado de cada petición (gasto + reservas + estimado <= tope mensual y diario) y lo
ajustan al costo real; la reserva se libera tras registrar y confirmar el gasto. `ai_usage_daily` se acumula con
UPDATE atómico.

Enchufe como `Revalidator` (se ejecuta otra vez sobre el texto final al publicar):

```python
revalidators = [
    PromotionCampaignRevalidator(),
    CopyRevalidator(CopyValidator(clock), DbFactsProvider(base_facts_o_funcion)),
]
```

## Costos

* Tabla (USD por millón de tokens, entrada/salida): Opus 5.5 4/20, Sonnet 5.5 2/10, Haiku 5.5
  0,10/0,50; lectura de caché 0,1x y escritura 1,25x. El costo se guarda en micro-USD enteros.
* Tope mensual = `ia.tope_mensual_usd` (en el contrato del panel: `limite_mensual_cop`, con
  `COP_PER_USD = 4000` fijo). Tope diario = 25 % del mensual. Con tope 0 la IA queda bloqueada.
* Se comprueba ANTES de cada llamada. Al 80 % se avisa (una vez por mes); al 100 % se detiene la
  generación y se crea una notificación. Las publicaciones con texto ya validado siguen.
* `ai_generations` guarda el prompt redactado, los datos comerciales usados, el modelo, tokens,
  costo, la respuesta y el resultado del validador con el motivo. Lo que la tabla no tiene como
  columna (hash y versión del prompt, tokens de caché, llamadas, fallback, `request_id`) va en
  `commercial_data["trazabilidad"]`.

## Controles F5-xx

| Control | Archivo | Prueba |
|---|---|---|
| F5-01 sin herramientas, esquema Pydantic, `stop_reason` != `end_turn` descarta | `ai/claude_provider.py` | `tests/ai/test_claude_provider.py::test_F5_01_*` |
| F5-02 system fijo y versionado, datos delimitados | `ai/prompts.py` | `tests/ai/test_prompts.py::test_F5_02_*` |
| F5-03 validador completo (a-k), sin desactivar, al generar y al publicar | `ai/validators.py`, `ai/emoji.py`, `ai/revalidator.py` | `tests/ai/test_validator.py::test_F5_03_*`, `test_simulated_revalidator.py::test_F5_03_*` |
| F5-04 corpus de 20 inyecciones; 3 rechazos seguidos pausan | `ai/service.py`, `ai/simulated.py` | `tests/ai/test_service_costs.py::test_F5_04_*` |
| F5-05 cifras y contactos solo de datos estructurados | `ai/validators.py` | `tests/ai/test_validator.py::test_F5_05_*` |
| F5-06 lista blanca de tipos, sin tokens/rutas/teléfonos ajenos | `ai/models.py`, `ai/prompts.py` | `tests/ai/test_prompts.py::test_F5_06_*` |
| F5-07 topes diario y mensual, 2 regeneraciones, `max_tokens` fijo, aviso al 80 % | `ai/costs.py`, `ai/service.py` | `tests/ai/test_service_costs.py::test_F5_07_*`, `tests/ai/test_f5_integracion.py::test_F5_07_*` |
| F5-08 `ai_generations` con prompt, datos, modelo, tokens, costo y motivo | `ai/costs.py` | `tests/ai/test_service_costs.py::test_F5_08_*` |
| T-33 salida solo a `api.anthropic.com` | `ai/transport.py` | `tests/ai/test_transport.py` |
| T-44 revalidación al publicar | `ai/revalidator.py` | `tests/ai/test_simulated_revalidator.py::test_T44_*` |

## Registro en `main.py` (lo hace quien integra)

* Router: `app.api.ai_settings.router`, registrado **antes** de `app.api.settings.router`
  (si no, `PUT /api/settings/{clave}` captura `/api/settings/ai`).
* Proveedor: según `modo_real` y la presencia de `anthropic_api_key`, `ClaudeProvider(secret_store,
  lambda: IaConfig.model_validate(settings_service.get("ia")))` o `SimulatedTextProvider()`.
* Servicio: `CopyService(provider, CopyValidator(clock), CostGuard(session, clock, ia_config), session,
  clock, on_pause=<PauseController.pause global>)`.
* Revalidator: añadir `CopyRevalidator` a la lista de `AutomationEngine`.
