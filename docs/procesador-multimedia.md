# Procesador multimedia (Fase 4)

Módulo `backend/app/media/`. Prepara COPIAS de las imágenes y videos de Drive para cada
red social. No usa red, no publica nada y nunca modifica el original.

## Piezas

| Archivo | Responsabilidad |
|---|---|
| `inspector.py` | `MediaInspector.inspect(path) -> MediaInfo`: tipo por firma de bytes, límites, códecs (ffprobe JSON). Lanza `MediaRejectedError` con motivo en español. |
| `profiles.py` | `PlatformProfile` + `PROFILES`: límites de cada red como DATOS. `unconfirmed` marca lo que no está confirmado en los informes. |
| `layout.py` | Geometría pura (`plan_layout`): lienzo por RELLENO, sin recorte ni deformación. |
| `adapter.py` | `MediaAdapter.adapt(source, profile) -> AdaptationResult`. Imágenes con Pillow, video con FFmpeg. |
| `workdir.py` | `WorkDir` (directorio de trabajo confinado, nombres UUID, cuota), `sweep_orphans`, `sanitize_display_name`. |
| `process.py` | `run_process` (subproceso sin shell, timeout, mata el árbol), `MediaTools.locate`, `sha256_file`. |
| `limits.py`, `errors.py`, `results.py` | Constantes y listas blancas, excepciones y tipos de resultado. |

## Uso

```python
tools = MediaTools.locate()                      # ffmpeg/ffprobe (PATH o PERCHAS_FFMPEG_DIR)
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
`tiempo_agotado`, `herramienta_multimedia`, `original_cambio`, `error_inesperado`.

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

## Endurecimiento de FFmpeg/FFprobe (auditoría M-03, P-02)

* `-codec_whitelist aac,h264,hevc,mp3,vp9` (antes de `-i`) en ffprobe y ffmpeg, más
  `-probesize`/`-analyzeduration` acotados en ffprobe: un códec fuera de la lista no se abre.
* El inspector revisa TODAS las pistas: exactamente una de video (sin carátula `attached_pic`) y
  como mucho una de audio, todas con códec permitido (`pistas_extra` / `codec_no_permitido`). Datos y
  subtítulos se descartan al convertir (`-dn -sn`) y ffmpeg mapea solo `0:v:0` y `0:a:0?`.
* `MediaTools.locate` ya no usa `shutil.which` (en Windows mira primero el directorio actual): busca
  por ruta absoluta en `PERCHAS_FFMPEG_DIR`, el PATH absoluto y la carpeta de enlaces de WinGet,
  excluyendo el directorio actual. El SHA-256 fijo sigue pendiente (Fase 10).
* `adapt` valida la ruta (enlace, raíces permitidas, tipo) antes de calcular el hash (B-05).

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
8. **Pillow en proceso, no en subproceso.** Ver "Pendiente" abajo.

## Controles F4-xx

| Control | Implementación | Prueba |
|---|---|---|
| F4-01 UUID + confinamiento | `workdir.py` (`new_path`, `resolve_inside`, `sanitize_display_name`); el nombre de Drive solo se devuelve saneado en `source_name` | `test_workdir.py::test_F4_01_*` (15 nombres maliciosos) |
| F4-02 límites | `limits.py` (`MediaLimits`), `inspector.py`, `WorkDir.check_capacity` (cuota 5 GB, libre >= 2 GB), `sweep_orphans` | `test_inspector.py::test_F4_02_*`, `test_workdir.py::test_F4_02_*`, `test_sweep_*` |
| F4-03 Pillow | `inspector.configure_pillow`, `PILLOW_FORMATS`, aviso de bomba tratado como error | `test_inspector.py::test_F4_03_*`, `test_adapter_images.py::test_F4_03_*` |
| F4-04 FFmpeg/FFprobe | `inspector._probe`, `adapter._ffmpeg`, `process.run_process`, `MediaTools.locate(expected_sha256=...)` | `test_inspector.py::test_F4_04_*`, `test_video.py::test_F4_04_*` |
| F4-05 sin metadatos | `adapter._adapt_image`, `adapter._ffmpeg` | `test_adapter_images.py::test_F4_05_*`, `test_video.py::test_F4_05_*`, `test_reempaqueta_*` |
| F4-06 fallo aislado | `MediaAdapter.adapt` devuelve `NOT_ADAPTABLE` | `test_video.py::test_F4_06_*`, `test_adapter_images.py::test_F4_06_*` |

## Pendiente (no cubierto por este módulo)

- **Subproceso y Job Object para Pillow (F4-03) y límite de memoria de FFmpeg (F4-04,
  2 GB):** hoy Pillow decodifica en el proceso del backend (tope de 40 Mpx, formatos en
  lista blanca, aviso de bomba como error, `LOAD_TRUNCATED_IMAGES=False`) y FFmpeg corre con
  prioridad BELOW_NORMAL pero sin Job Object. Requiere un trabajador aparte y `ctypes`/pywin32.
- **Regla de firewall de salida** para `ffmpeg.exe`/`ffprobe.exe` (instalador, Fase 10).
- **Hash fijo de los ejecutables:** `MediaTools.locate(expected_sha256=...)` lo verifica; la
  configuración del hash esperado la aporta `core/config`.
- **Límites antes y durante la descarga** (`size` de Drive, corte por bytes): los aplica el
  integrador de Drive (Fase 3); aquí se revalidan sobre el archivo local.
- Perfiles de Stories de Instagram, reel de Facebook y fotos de TikTok no incluidos.
