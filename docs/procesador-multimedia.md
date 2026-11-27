# Procesador multimedia (Fase 4)

Módulo `backend/app/media/`. Prepara COPIAS de las imágenes y videos de Drive para cada
red social. No usa red, no publica nada y nunca modifica el original.

## Piezas

| Archivo | Responsabilidad |
|---|---|
| `inspector.py` | `MediaInspector.inspect(path) -> MediaInfo`: tipo por firma de bytes, límites, códecs (ffprobe JSON). Lanza `MediaRejectedError` con motivo en español. |
| `profiles.py` | `PlatformProfile` + `PROFILES`: límites de cada red como DATOS. `unconfirmed` marca lo que no está confirmado en los informes. |
| `layout.py` | Geometría pura (`plan_layout`): lienzo por RELLENO, sin recorte ni deformación. |
| `adapter.py` | `MediaAdapter.adapt(source, profile) -> AdaptationResult`. Calcula los lienzos; las imágenes las procesa el trabajador aislado y el video FFmpeg. |
| `imaging.py` | `ImageSandbox`: cliente del trabajador aislado de imágenes (carpeta de llamada, Job Object de 1 GB, validación estricta de la respuesta JSON). |
| `image_worker.py` | Trabajador de imágenes (script independiente: solo stdlib + Pillow). TODA la decodificación con Pillow ocurre aquí (P-01). |
| `sandbox.py` | `run_in_job`: subproceso creado suspendido, asignado a un Job Object (memoria, 1 proceso, kill-on-close) y reanudado; timeout que termina el Job. |
| `toolpin.py` | Huella SHA-256 fijada de ffmpeg/ffprobe: archivo de huellas, verificación antes de cada uso, oyentes de alerta y CLI `python -m app.media.toolpin`. |
| `workdir.py` | `WorkDir` (directorio de trabajo confinado, nombres UUID, cuota), `sweep_orphans`, `sanitize_display_name`. |
| `process.py` | `run_process` (FFmpeg/FFprobe en un Job de 2 GB, sin shell, timeout), `MediaTools.locate`/`find`/`executable`, `sha256_file`. |
| `limits.py`, `errors.py`, `results.py` | Constantes y listas blancas, excepciones y tipos de resultado. |

## Uso

```python
tools = MediaTools.locate()                      # rutas y SHA-256 del archivo de huellas (P-02)
with WorkDir.session(tmp_dir) as wd:             # se borra al salir
    adapter = MediaAdapter(wd, tools=tools)
    result = adapter.adapt(path_descargado, "instagram_feed_image", original_name=nombre_drive)
    if result.ok:
        subir(result.output_path)                # copia temporal; result.sha256 para trazabilidad
    else:
        registrar_omitido(result.reason, result.reason_code)   # la Fase 6 omite esa red
sweep_orphans(tmp_dir)                           # al arrancar: borra UUID de más de 24 h
```

`adapt` nunca lanza por problemas del contenido (archivo dañado, demasiado largo, ffmpeg
caído, timeout, error inesperado): devuelve `AdaptStatus.NOT_ADAPTABLE` con `reason`
(español, sin rutas ni trazas) y `reason_code`. Códigos: `formato_no_permitido`,
`demasiado_grande`, `demasiados_pixeles`, `bomba_descompresion`, `imagen_danada`,
`animada`, `codec_no_permitido`, `contenedor_no_permitido`, `demasiado_largo`,
`demasiado_corto`, `demasiado_pequeno`, `no_comprimible`, `tipo_incompatible`,
`tiempo_agotado`, `herramienta_multimedia`, `herramienta_no_verificada`, `memoria_excedida`,
`imagen_no_procesable`, `original_cambio`, `error_inesperado`.

## Perfiles

Proporción = ancho/alto. "No conf." = campo en `unconfirmed` (no aparece en los informes;
se usó un valor conservador). Fuentes: informes de Meta, TikTok y WhatsApp.

| Perfil | Formato | Tamaño máx. | Proporción | Ancho / lados | Duración | FPS |
|---|---|---|---|---|---|---|
| `instagram_feed_image` | JPEG sRGB | 8 MB | 4:5 a 1.91:1 | 320-1440 px | - | - |
| `instagram_reel` | MP4 H.264/AAC, moov al inicio | 300 MB | 0.01 a 10 | ancho <= 1920 | 3 s a 15 min | 23-60 |
| `facebook_photo` | JPEG sRGB | 4 MB | 4:5 a 1.91:1 (no conf.) | 320 (no conf.) a 2048 (no conf.) | - | - |
| `facebook_video` | MP4 H.264/AAC | 100 MB (no conf.) | 9:16 a 16:9 (no conf.) | ancho <= 1920 | 3 a 90 s (máx. no conf.) | 23-60 |
| `tiktok_video` (borrador) | MP4 H.264/AAC | 4 GB | 9:16 a 16:9 (no conf.) | lado corto >= 360, lado largo <= 4096, ancho <= 1920 (no conf.) | 3 s (mín. no conf.) a 3 min | 23-60 |
| `whatsapp_status_image` | JPEG sRGB | 5 MB (no conf.) | 9:16 exacto | ancho 360 (no conf.) a 1080 | - | - |
| `whatsapp_status_video` | MP4 H.264/AAC | 16 MB (no conf.) | 9:16 exacto | ancho <= 720 (no conf.) | 1 a 30 s (no conf.) | <= 30 (no conf.) |

Valores confirmados: IG feed (JPEG, 8 MB, 4:5-1.91:1, 320-1440), reel (300 MB, 0.01-10,
ancho 1920, 23-60 fps, 3 s-15 min, 25 Mbps, AAC 128 kbps), Facebook foto 4 MB, reel de
Página 3-90 s, TikTok (23-60 fps, lados 360-4096, 4 GB, 3 min que todos pueden publicar),
WhatsApp 9:16 (1080x1920). El Estado de WhatsApp no tiene API: se publica a mano, así
que sus límites de tamaño y duración no están en el informe.

## Aislamiento de Pillow (P-01, F4-03)

El proceso del backend (sesión, clave de la IA, base de datos) **no decodifica imágenes**. Cada
inspección o adaptación de imagen:

1. Crea una carpeta de llamada `<directorio de trabajo>/<uuid4>/` (o una temporal propia si el
   inspector no tiene directorio de trabajo) y copia ahí el archivo (`entrada`) y la petición
   (`peticion.json`). El trabajador no recibe rutas: los nombres son fijos.
2. Lanza `image_worker.py` con el intérprete **base** de Python: `python.exe -I -S -B
   image_worker.py <site-packages> <carpeta>`. `-I` y `-S` impiden cargar código del directorio
   actual, de variables `PYTHON*` o de archivos `.pth`; Pillow se toma del `site-packages` del
   venv, añadido al final de `sys.path`. No se usa `-m app.media...` ni el `python.exe` del venv:
   con `-I` el paquete `app` no es importable (así el trabajador no carga nada del backend) y el
   `python.exe` del venv es un lanzador que crea un segundo proceso, cosa que el Job prohíbe.
3. `sandbox.run_in_job` crea el proceso con `CREATE_SUSPENDED | CREATE_NO_WINDOW |
   BELOW_NORMAL_PRIORITY_CLASS`, lo asigna a un Job Object nuevo, comprueba con `IsProcessInJob`
   que quedó dentro y solo entonces reanuda su hilo. Si algo falla, se mata sin haber ejecutado
   nada. Límites del Job: `JOB_OBJECT_LIMIT_PROCESS_MEMORY` (1 GB, `MediaLimits.image_memory_bytes`),
   `ACTIVE_PROCESS = 1`, `KILL_ON_JOB_CLOSE`, `DIE_ON_UNHANDLED_EXCEPTION`, prioridad baja y
   restricciones de interfaz. Tiempo máximo: 30 s (`MediaLimits.image_timeout_s`); al vencer,
   `TerminateJobObject`. Entorno mínimo (`SYSTEMROOT`, `WINDIR`, `PATH=System32`, `TEMP`) y solo
   se heredan los handles de stdout/stderr.
4. Dentro del trabajador se aplican los mismos controles de antes: `Image.MAX_IMAGE_PIXELS`,
   aviso de bomba como error, `formats=["JPEG","PNG","WEBP"]`, `LOAD_TRUNCATED_IMAGES=False`,
   rechazo de animadas, `im.load()` completo; orientación EXIF, ICC a sRGB (LittleCMS), relleno y
   JPEG sin metadatos.
5. Protocolo JSON versión 1, validado en los dos extremos: la petición con claves exactas,
   enteros estrictos (no `bool`, no `float`) y rangos (lienzo <= 100 Mpx, <= 8 intentos); la
   respuesta (<= 16 KB, ASCII) con claves exactas, códigos y operaciones de listas blancas e
   intento/calidad dentro de lo pedido. Los mensajes al usuario los redacta el backend a partir
   del código; el texto del trabajador nunca se muestra.
6. Si el trabajador se queda sin memoria (`memoria_excedida`), muere sin responder
   (`imagen_no_procesable`), tarda demasiado (`tiempo_agotado`) o responde algo inválido
   (`herramienta_multimedia`), el archivo queda **no adaptable** y el backend sigue.

## Endurecimiento de FFmpeg/FFprobe (auditoría M-03, P-02)

* **Job Object de 2 GB** (`run_process` -> `run_in_job`): mismo arranque suspendido, 1 proceso,
  `KILL_ON_JOB_CLOSE`, `CREATE_NO_WINDOW`, prioridad baja, entorno mínimo y timeout
  `min(3 x duración + 60 s, 20 min)` (sondeo: 30 s) que termina el Job entero.
* **Huella SHA-256 fijada.** `MediaTools.locate()` usa SOLO las rutas y huellas del archivo de
  huellas de la instalación y verifica los dos binarios; `MediaTools.executable()` vuelve a
  comprobar antes de CADA ejecución (tamaño, fecha de modificación e identificador del archivo
  frente a la última verificación completa; si cambió algo, recalcula el SHA-256). Sin huella o
  con huella distinta no se ejecuta: `MediaIntegrityError` (`herramienta_no_verificada`), línea
  `integridad_ffmpeg` en el log `app.media.integrity` y aviso a los oyentes registrados con
  `add_integrity_listener` (para que el integrador lo convierta en notificación del panel).
* **Sin red.** `-protocol_whitelist file` en ffprobe y ffmpeg (opción de entrada, antes de `-i`)
  y entrada y salida escritas como `file:<ruta absoluta>`: solo se abren con el protocolo `file`.
  Segunda barrera: reglas de Windows Defender Firewall que bloquean entrada y salida de
  `ffmpeg.exe` y `ffprobe.exe` (`scripts\Configurar-Firewall-FFmpeg.ps1`).
* `-codec_whitelist aac,h264,hevc,mp3,vp9` (antes de `-i`) en ffprobe y ffmpeg, más
  `-probesize`/`-analyzeduration` acotados en ffprobe: un códec fuera de la lista no se abre.
* El inspector revisa TODAS las pistas: exactamente una de video (sin carátula `attached_pic`) y
  como mucho una de audio, todas con códec permitido (`pistas_extra` / `codec_no_permitido`). Datos y
  subtítulos se descartan al convertir (`-dn -sn`) y ffmpeg mapea solo `0:v:0` y `0:a:0?`.
* `MediaTools.find` (solo para registrar la huella) no usa `shutil.which` (en Windows mira primero
  el directorio actual): busca por ruta absoluta en `PERCHAS_FFMPEG_DIR`, el PATH absoluto y la
  carpeta de enlaces de WinGet, excluyendo el directorio actual, y resuelve el enlace de WinGet.
* `adapt` valida la ruta (enlace, raíces permitidas, tipo) antes de calcular el hash (B-05).

### Procedimiento de instalación (huella y firewall)

1. Tras instalar o actualizar FFmpeg, registrar la huella (desde `backend`, sin administrador):

   ```powershell
   .venv\Scripts\python.exe -m app.media.toolpin --registrar   # escribe <datos>\config\ffmpeg-sha256.json
   .venv\Scripts\python.exe -m app.media.toolpin --comprobar   # solo comprueba; 0 = correcto
   ```

   `<datos>` es `PERCHAS_DATA_DIR` o `%LOCALAPPDATA%\PerchasColombiaAI` (ACL solo del usuario y
   SYSTEM, la pone `install.ps1`). Acepta `--dir-ffmpeg <carpeta>` y `--archivo <ruta>`. El
   archivo guarda la ruta REAL (el destino del enlace de WinGet) y el SHA-256 de cada binario.
   Si WinGet actualiza FFmpeg, la huella deja de coincidir y los videos quedan "no adaptables"
   con `herramienta_no_verificada` hasta volver a registrarla (comprobando antes el origen).
2. Reglas de firewall (PowerShell **como administrador**; idempotente):

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\Configurar-Firewall-FFmpeg.ps1
   powershell -ExecutionPolicy Bypass -File scripts\Configurar-Firewall-FFmpeg.ps1 -Comprobar  # sin cambios
   ```

   Crea `PerchasColombiaAI-ffmpeg-Outbound/Inbound` y `PerchasColombiaAI-ffprobe-Outbound/Inbound`
   (grupo "Perchas Colombia AI - FFmpeg") para las rutas del archivo de huellas (o
   `-RutaFFmpeg`/`-RutaFFprobe`). Sin administrador explica cómo ejecutarlo y sale con código 2.
   Tras registrar una huella con otra ruta hay que volver a ejecutarlo.

## Decisiones

1. **Solo relleno, nunca recorte.** Si la proporción cae fuera del rango, el lienzo se
   AMPLÍA hasta la proporción permitida más cercana y el original completo se coloca
   centrado (`content_box`). El relleno es desenfoque del propio contenido (por defecto) o
   color neutro (`PadStyle`). Solo el fondo desenfocado se recorta (no es contenido).
   Perfiles de proporción exacta (9:16) usan lienzos `9k x 16k` enteros.
2. **No se amplía por gusto.** Solo se escala hacia abajo (topes de ancho/lado) o hacia
   arriba hasta el mínimo del perfil, con un máximo de 2x; más que eso es
   `demasiado_pequeno` (se vería borroso).
3. **Nunca se recorta en el tiempo.** Un video más largo que el perfil es "no adaptable".
4. **Compresión con piso de calidad.** Imagen: calidad 90, 85, 80, 75, 70 (mínimo
   configurable) y luego reducción de resolución (0.85, 0.7, 0.55) mientras se cumplan los
   mínimos del perfil. Video: CRF 23 y, si pesa de más, tasa de bits calculada para el
   tamaño (audio reducido hasta 48 kbps si hace falta) y reducciones 1.0/0.75/0.5. Si no
   cabe, `no_comprimible`.
5. **Video:** se reempaqueta sin recodificar (`-c copy`) solo si ya es H.264/yuv420p/AAC,
   sin rotación, dentro de proporción, resolución, fps y tasa; en cualquier otro caso se
   recodifica a H.264 (libx264, yuv420p) + AAC 48 kHz en MP4 con `+faststart`.
6. **Sin metadatos:** Pillow no copia EXIF/XMP (la orientación EXIF se aplica antes) y se
   incrusta solo el perfil sRGB; FFmpeg usa `-map_metadata -1 -map_chapters -1` y
   `bitexact`.
7. **Color:** ICC convertido a sRGB con ImageCms (perceptual); CMYK sin perfil se
   convierte a RGB; la transparencia se aplana sobre blanco.
8. **Pillow en un subproceso aislado** (Job Object de 1 GB), nunca en el proceso del backend
   (P-01). Ver "Aislamiento de Pillow".

## Controles F4-xx

| Control | Implementación | Prueba |
|---|---|---|
| F4-01 UUID + confinamiento | `workdir.py` (`new_path`, `resolve_inside`, `sanitize_display_name`); el nombre de Drive solo se devuelve saneado en `source_name` | `test_workdir.py::test_F4_01_*` (15 nombres maliciosos) |
| F4-02 límites | `limits.py` (`MediaLimits`), `inspector.py`, `WorkDir.check_capacity` (cuota 5 GB, libre >= 2 GB), `sweep_orphans` | `test_inspector.py::test_F4_02_*`, `test_workdir.py::test_F4_02_*`, `test_sweep_*` |
| F4-03 Pillow | `image_worker.py` (límites de Pillow), `imaging.ImageSandbox`, `sandbox.run_in_job` (Job de 1 GB) | `test_inspector.py::test_F4_03_*`, `test_adapter_images.py::test_F4_03_*`, `test_aislamiento.py::test_P01_*` |
| F4-04 FFmpeg/FFprobe | `inspector._probe`, `adapter._ffmpeg`, `process.run_process` (Job de 2 GB), `MediaTools.executable` + `toolpin` (SHA-256), `scripts\Configurar-Firewall-FFmpeg.ps1` | `test_inspector.py::test_F4_04_*`, `test_video.py::test_F4_04_*`, `test_aislamiento.py::test_P02_*` |
| F4-05 sin metadatos | `adapter._adapt_image`, `adapter._ffmpeg` | `test_adapter_images.py::test_F4_05_*`, `test_video.py::test_F4_05_*`, `test_reempaqueta_*` |
| F4-06 fallo aislado | `MediaAdapter.adapt` devuelve `NOT_ADAPTABLE` | `test_video.py::test_F4_06_*`, `test_adapter_images.py::test_F4_06_*` |

## Pendiente (no cubierto por este módulo)

- **Notificación en el panel** de un fallo de integridad de FFmpeg: el módulo registra en el log
  y avisa a los oyentes (`add_integrity_listener`); falta que el integrador conecte un oyente al
  servicio de notificaciones.
- **Límites antes y durante la descarga** (`size` de Drive, corte por bytes): los aplica el
  integrador de Drive (Fase 3); aquí se revalidan sobre el archivo local.
- Perfiles de Stories de Instagram, reel de Facebook y fotos de TikTok no incluidos.
- Fuera de Windows (solo desarrollo) no hay Job Object: los subprocesos solo tienen timeout.
