# Guía de mantenimiento

Para la persona que cuida la app, y para usted, el dueño, cuando algo falla. Las secciones 1 a 4 son
más técnicas; de la 5 en adelante está escrito como receta: "si pasa esto, haga esto".

Todos los comandos se escriben en **PowerShell**, dentro de la carpeta del programa:

```powershell
cd C:\Users\ADMIN\Proyectos\perchas-colombia-ai
```

---

## 1. Dónde está cada cosa

| Qué | Dónde |
|---|---|
| Programa (código) | `C:\Users\ADMIN\Proyectos\perchas-colombia-ai\` |
| Datos de la app | `C:\Users\ADMIN\AppData\Local\PerchasColombiaAI\` |
| Base de datos | `...\PerchasColombiaAI\data\perchas.db` |
| Archivo de pausa de emergencia | `...\PerchasColombiaAI\data\PAUSA` (solo existe si se pausó con el script) |
| **Registros (logs)** | `...\PerchasColombiaAI\logs\perchas.log` (rota solo; los viejos quedan al lado) |
| **Respaldos** | `...\PerchasColombiaAI\backups\` |
| Archivos temporales | `...\PerchasColombiaAI\tmp\` (los restos de más de 24 h se limpian al arrancar) |
| Copias adaptadas para publicar | `...\PerchasColombiaAI\adaptadas\` (se conservan unos 7 días) |
| Perfil del navegador del panel | `...\PerchasColombiaAI\navegador\` |
| Entorno del programa | `...\perchas-colombia-ai\backend\.venv\` |
| Claves (Google, Composio, Claude) | **Administrador de credenciales de Windows**, servicio `PerchasColombiaAI`. Nunca en archivos. |

La carpeta de datos solo la pueden leer su usuario y el sistema. No la comparta ni la suba a la
nube.

**Qué NO hacer:** no edite la base de datos a mano con el programa abierto, no copie la carpeta de datos
a otro equipo como "respaldo" (use la pantalla Respaldos) y no pegue claves en archivos.

---

## 2. Actualizar dependencias (piezas de terceros)

Se hace con cuidado y con la persona técnica, no más de una vez al mes. El programa solo acepta versiones
publicadas hace **14 días o más**.

1. Haga un respaldo (pantalla **Respaldos**) y copie el archivo fuera del computador.
2. Cierre Perchas (Ctrl+C en la ventana del lanzador).
3. Para cambiar versiones, se editan los archivos `backend\requirements.in` y
   `backend\requirements-dev.in` y se ejecuta:

   ```powershell
   .\scripts\actualizar-dependencias.ps1
   ```

   Esto regenera `requirements.txt` y `requirements-dev.txt` (con verificación de integridad) y ejecuta
   `pip-audit` para buscar vulnerabilidades conocidas. Revise las diferencias antes de aceptarlas.
4. Reinstale con las nuevas versiones:

   ```powershell
   .\scripts\install.ps1 -Dev
   ```

5. Ejecute la verificación completa (sección 3).
6. Para el panel (parte visual), en la carpeta `frontend` se usan `npm run test`, `npm run lint` y
   `npm run build`. **No actualice nada si la verificación falla.**

---

## 3. Verificar que todo está sano: `scripts\verificar.ps1`

Es la "revisión técnica" del programa. Ejecuta, en orden y sin detenerse en el primer error:

1. Escáner propio de secretos.
2. gitleaks sobre el historial.
3. gitleaks sobre los archivos actuales.
4. ruff (estilo y errores comunes).
5. ruff format (formato).
6. mypy en modo estricto (tipos).
7. bandit (seguridad del código).
8. pip-audit de `requirements.txt`.
9. pip-audit de `requirements-dev.txt`.
10. pytest (todas las pruebas automáticas).

Comando:

```powershell
.\scripts\verificar.ps1
```

Requisitos: haber instalado con `-Dev`, tener **gitleaks** (`winget install Gitleaks.Gitleaks`) y
conexión a Internet (pip-audit consulta una base de vulnerabilidades). Sin gitleaks falla: no se
omite.

Resultado: al final muestra un resumen. `VERIFICACION CORRECTA: todos los pasos en verde` significa que
todo pasó. `VERIFICACION FALLIDA` indica cuántos pasos fallaron; revise arriba cuál. Con `-SinPruebas`
se omite pytest (más rápido, pero **no** es una verificación completa y termina como fallida).

Nota conocida: la prueba de velocidad de los filtros (50 000 caracteres en menos de 0,2 s) puede
fallar a veces si el computador está muy ocupado. Cierre otros programas y repita antes de
alarmarse (pendiente P-34).

**Cuándo ejecutarlo:** después de instalar, después de actualizar piezas y antes de activar el modo real.

---

## 4. Respaldos: rutina recomendada

1. Haga un respaldo en **Respaldos > Crear respaldo ahora** al menos una vez por semana y siempre
   antes de actualizar o de cambiar cosas grandes.
2. Copie el archivo de `...\PerchasColombiaAI\backups\` a un USB u otra unidad.
3. Cada mes, use **Comprobar** con la frase de paso en uno de ellos.
4. Guarde la frase de paso fuera del computador. **Sin ella, el respaldo no sirve.**

El pie del menú muestra "Último respaldo".

---

## 5. Cómo restaurar un respaldo

Úselo si perdió datos o algo se dañó en la instalación actual.

**Importante sobre un computador nuevo.** La pantalla **Respaldos** solo muestra y restaura los
respaldos que la propia app tiene **registrados en su base de datos**. En esta versión no existe un
botón para "importar" un archivo de respaldo que viene de otro computador: en una instalación nueva la
lista aparece vacía. Si necesita pasar los datos a otro equipo, pida ayuda a la persona técnica (ver
`Limitaciones y pendientes.md`). Los pasos de abajo valen cuando el respaldo aparece en la lista.

1. Abra Perchas y vaya a **Respaldos**. Localice el respaldo en la lista.
2. En la fila del respaldo, pulse **Comprobar** (con la frase de paso) y confirme que esté completo.
3. Pulse **Restaurar**. Escriba la frase de paso y la palabra `RESTAURAR`. Pida el código de
   confirmación y léalo en la ventana del lanzador.
4. La app: se pausa, guarda antes una copia de lo actual, valida el archivo, reemplaza los datos y deja
   todo **en pausa**. Lo vencido queda como omitido.
5. Vuelva a conectar lo que no viaja en el respaldo: **Google** (Conexiones), **Composio** (Conexiones) y la
   **clave de Claude** (Administrador de credenciales).
6. Revise las pantallas y, cuando todo esté bien, pulse **Reanudar** (pide código).

Si la restauración falla a la mitad, la app activa la pausa de emergencia y conserva la copia de lo que
tenía antes.

---

## 6. Qué hacer si...

### 6.1. Google pide reconectar ("Vuelva a conectar Google Drive")

Significa que Google retiró o venció el permiso (por ejemplo, cambió la contraseña de la cuenta de
Google, o la app de Google quedó en modo "Pruebas", donde el permiso caduca cada 7 días).

1. **Conexiones > Google Drive y Calendar**, pulse **Volver a conectar con Google**.
2. En la pestaña de Google, elija **la misma cuenta**, pulse **Configuración avanzada > Ir a Perchas
   Colombia AI (no seguro)** y marque **todas** las casillas de permisos.
3. Vuelva al panel y pulse **Actualizar estado**. Debe decir **Conectada**.

Si caduca cada semana, la aplicación de Google Cloud sigue en "Pruebas": pásela a **En producción**
(`docs\integracion-google.md`, paso 5).

Si reconecta con **otra cuenta**, la app lo detecta: le pedirá desconectar primero, o borrará la
configuración atada a la cuenta anterior (carpeta raíz, índice, documento maestro) y usted tendrá que
elegirlos otra vez.

### 6.2. Composio desconectado ("Vuelva a conectar Facebook/Instagram en Composio")

La app **pausó solo esa red** para no insistir.

1. Entre a Composio, proyecto **Perchas**, y vuelva a conectar la cuenta.
2. En el panel, **Conexiones > Composio > Elegir dónde se publica**, elija otra vez la cuenta y
   pulse **Guardar elección**. Compruebe que diga **Funcionando**.
3. Reanude la red desde el panel (**Reanudar**, con código).

Otros avisos de Composio:

- **"Se agotó el saldo o el plan"**: revise su plan en Composio. El plan gratuito tiene 10 000 acciones
  al mes; cuatro publicaciones al día usan menos del 15 %.
- **"Una herramienta quedó obsoleta"**: Composio retiró una función. Avise al soporte técnico.
- Una clave que dejó de servir: cree una nueva en Composio (alcance mínimo), pegue en
  **Conexiones > Composio > Reemplazar la clave de API** y elimine la anterior en Composio.

### 6.3. Se alcanzó el tope de IA

La app avisa al 80 % y al 100 % del tope mensual y, al llegar al 100 %, **deja de generar textos**
(no gasta más). Las publicaciones con texto ya aprobado siguen su curso.

1. Mire **Dashboard > Consumo de IA del mes** y **Configuración > IA**.
2. Decida: o espera al mes siguiente, o sube el **Tope de consumo mensual** en **Configuración > IA**.
3. Revise también el límite de gasto en la consola de Anthropic: es un freno aparte y externo.
4. Si no hay textos nuevos para aprobar, no se publica nada (no es un error).

Hay además un tope diario del 25 % del mensual. Si la clave de Claude falla ("clave no válida" o "saldo
agotado" en la cuenta de Anthropic), revísela en la consola de Anthropic.

### 6.4. Una publicación quedó INCIERTA

Significa que Composio no respondió con claridad (tiempo agotado, error 5xx, respuesta ilegible) y
**la app no sabe si la publicación salió**. Por seguridad **no la reenvía sola**, para evitar una
publicación doble. La app intenta aclararlo mirando los registros de Composio y la propia red, y no
declara "no publicada" hasta pasados 5 minutos.

1. Mire el aviso: "Revise Facebook/Instagram: no se pudo confirmar una publicación".
2. Entre a la red (su página de Facebook o su Instagram) y compruebe **si ya aparece** la publicación.
3. Si **ya apareció**: en **Registro de errores**, pulse **Marcar como revisado**.
4. Si **no apareció**: en **Registro de errores**, pulse **Reintentar** (si el botón está disponible).
5. Si pasa seguido, haga **Pausar todo** y avise a la persona técnica.

Nunca vuelva a aprobar a mano el mismo contenido sin antes comprobar la red.

### 6.5. El computador estuvo apagado (recuperación)

La app se recupera sola al abrirla; usted solo debe saber qué esperar:

1. Al arrancar revisa lo que quedó pendiente. Las publicaciones que ya había **aprobado** y que
   estaban vencidas se manejan así:
   - Si ya se habían publicado, se marcan como publicadas.
   - Si la promoción o campaña ya venció, se **omiten**.
   - Lo atrasado más de **48 horas** se omite.
   - Sale **como máximo una por red**, enseguida; las demás se reparten en las siguientes franjas libres
     (si no hay hueco en 7 días, se omiten).
2. Las que **nunca aprobó** y ya pasaron de hora, se **omiten** (nunca salen por defecto).
3. Cada decisión queda registrada con su motivo en el historial.
4. Revise **Por aprobar** y **Control de automatización > Vencidas por decidir**. (La lista para
   decidir una por una aún no está conectada; ver `Limitaciones y pendientes.md`.)

### 6.6. El reloj del computador cambió

La app depende de la hora. Si detecta un salto del reloj de **más de 6 horas** o un retroceso de
**más de 10 minutos**, se **pausa sola** y avisa. Además, no publica antes de tiempo aunque el reloj
esté atrasado (usa la hora más alta que ha visto).

1. Corrija la hora de Windows: Configuración de Windows > Hora e idioma > Establecer la hora
   automáticamente, y la zona horaria **(UTC-05:00) Bogotá**.
2. Abra Perchas y mire la notificación de la pausa.
3. Cuando la hora esté bien, pulse **Reanudar** (pide código).

Una consecuencia posible: si el reloj se adelantó unas horas y luego se corrigió, la app puede esperar
un rato más antes de publicar en esa red. No es un fallo.

### 6.7. Falla FFmpeg

FFmpeg es el programa que prepara los videos y fotos para cada red. Si falla o no se encuentra, la red
afectada queda **omitida** con el motivo "herramienta multimedia" y no se publica ese contenido.

1. Compruebe que FFmpeg y FFprobe están instalados. La app los busca en: la carpeta indicada por la
   variable de entorno `PERCHAS_FFMPEG_DIR`, el PATH de Windows y la carpeta de enlaces de WinGet.
   (No busca en la carpeta actual, a propósito.)
2. Si no están, instálelos (por ejemplo con WinGet) o ponga la variable `PERCHAS_FFMPEG_DIR` apuntando
   a la carpeta con `ffmpeg.exe` y `ffprobe.exe`.
3. Cierre y abra Perchas de nuevo.
4. Para un archivo concreto que siga fallando: puede estar dañado, ser demasiado largo para esa red o no
   cumplir el formato (la pantalla da el motivo). Pruebe con otro archivo.

`install.ps1` comprueba FFmpeg y FFprobe (P-03), **registra su huella SHA-256** y, si se ejecuta como
administrador, configura el firewall que les bloquea la red (P-02). `.\scripts\install.ps1 -Comprobar`
informa el estado de FFmpeg, de la huella y del firewall sin cambiar nada.

**Cuando WinGet actualice FFmpeg.** La app solo ejecuta el FFmpeg cuya huella está registrada. Tras una
actualización aparece una notificación **crítica** en el panel: «FFmpeg cambió: vuelva a ejecutar
install.ps1 para registrar la nueva versión», y mientras tanto no se adaptan videos ni imágenes. Haga esto:

1. Cierre Perchas y ejecute `.\scripts\install.ps1` (vuelve a registrar la huella del FFmpeg nuevo).
2. Abra PowerShell **como administrador** y ejecute `.\scripts\Configurar-Firewall-FFmpeg.ps1`
   (actualiza las reglas de bloqueo a la nueva ruta). Para solo revisar: añada `-Comprobar`.
3. Abra Perchas de nuevo y compruebe con `.\scripts\install.ps1 -Comprobar`.

### 6.8. Otras situaciones frecuentes

| Situación | Qué hacer |
|---|---|
| El lanzador dice "Otro programa está usando el puerto 8765" | Cierre ese programa o reinicie el computador (en este equipo había dos procesos de prueba colgados, pendiente P-08). |
| El panel pide iniciar sesión | Pulse **Continuar con Google**. Si su correo no está autorizado o Google falla: cierre Perchas (Ctrl+C) y ábrala con `.\scripts\Iniciar-Perchas.ps1 -Emergencia`; para reactivar un administrador use `.\scripts\Crear-Administrador.ps1 -Correo <correo> -Reactivar`. |
| "El backend se detuvo al arrancar" | Mire `logs\perchas.log`. Causas típicas: no se ejecutó el instalador, la carpeta de datos tiene permisos amplios o hay un registro de auditoría alterado. |
| El motor quedó en pausa por "cadena de auditoría rota" | Avise a la persona técnica: es una alerta de que el registro pudo ser alterado. No reanude sin revisarlo. |
| Las publicaciones no salen y todo parece bien | Revise: ¿Automatización activa?, ¿modo real?, ¿aprobó la publicación?, ¿existe el archivo `data\PAUSA`? |
| Existe `data\PAUSA` y no recuerda por qué | Alguien ejecutó `Pausar-Perchas.ps1`. Para reanudar: `.\scripts\Pausar-Perchas.ps1 -Reanudar` y luego **Reanudar** en el panel. |

---

## 7. Cómo revocar accesos

Hágalo si sospecha que una clave se filtró, si cambia de computador o si deja de usar un servicio.
**Siempre revoque en el sitio del servicio, no solo en la app**: borrar la clave en la app solo la
borra de este computador.

### Google

1. En el panel: **Conexiones > Google Drive y Calendar > Desconectar Google** (puede marcar "También
   borrar el ID y el secreto guardados"). Pide código. La app revoca el permiso en Google y borra la llave
   local.
2. Confirme en `myaccount.google.com/permissions` (en la cuenta de Google que usó) que Perchas ya no
   aparece.
3. Si el secreto del cliente se filtró, bórrelo o cree uno nuevo en Google Cloud.

### Composio (Instagram y Facebook)

1. En el panel: **Conexiones > Composio > Desconectar Composio** (pide código). Borra la clave y la
   elección de cuentas **solo en este computador**.
2. **La revocación real se hace en Composio:** entre al proyecto **Perchas**, **elimine la clave de API** y,
   si quiere cortar el acceso a las redes, **desconecte allí** Instagram y Facebook.
3. Para estar seguro, quite también la aplicación desde la configuración de Instagram y de Facebook.
4. Si sospecha que la clave se filtró: primero elimínela en Composio y luego cree una nueva.

### Claude (Anthropic)

1. Entre a la consola de Anthropic y **elimine la clave de API** de Perchas (o cree otra y elimine la vieja).
2. Para quitarla de este computador, borre la entrada `anthropic_api_key` del servicio
   `PerchasColombiaAI` en el **Administrador de credenciales de Windows** (Panel de control > Administrador
   de credenciales > Credenciales de Windows).

### Todo (cambio de computador o venta del equipo)

1. Haga un respaldo y revoque Google, Composio y Claude como arriba.
2. Cierre Perchas y borre `C:\Users\ADMIN\AppData\Local\PerchasColombiaAI\`.
3. En el Administrador de credenciales, borre las entradas del servicio `PerchasColombiaAI`.

---

## 8. Registro de cambios importante para quien mantiene

- Cambios en reglas del filtro (`backend\app\ai\`), límites duros (`backend\app\automation\constants.py`),
  permisos de Google o el flujo de aprobación: pasar siempre por revisión de seguridad y por
  `verificar.ps1` antes de usar la versión nueva.
- Los límites duros (8 al día, 8 por red, 60 minutos de separación) **no se cambian desde el panel**; el
  panel solo permite bajarlos.
- Las migraciones de la base de datos se aplican solas al arrancar y con `install.ps1`.
