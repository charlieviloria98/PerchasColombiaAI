# Cumplimiento con plataformas y proveedores

> **BORRADOR — requiere revisión de un abogado colombiano antes de publicarse.**
> Versión 0.2 — 2026-12-01 (agrega §8 «Fuentes autorizadas»). No se pudo consultar las fuentes oficiales al redactar: **verificar vigencia de todo lo siguiente** en los enlaces oficiales antes de activar el modo real. Las políticas cambian con frecuencia.

## 1. Meta (Instagram y Facebook)
Fuentes para revisar: Condiciones de Uso de Instagram, Normas Comunitarias, Términos de la Plataforma de Meta, Política de Contenido de Marca (Branded Content), Pautas de Publicidad.

- [ ] La cuenta de Instagram es profesional (Business o Creator) y la página de Facebook está vinculada, con el dueño como administrador.
- [ ] Solo se publica contenido propio o con permiso; sin infracción de derechos de autor ni de marca.
- [ ] Música: usar solo biblioteca licenciada para negocios o música con licencia.
- [ ] Contenido de marca/patrocinado: si hay una relación comercial con un tercero (cliente que paga o regala), usar la herramienta de "colaboración pagada" de Meta y la divulgación exigida; cumplir las guías de la SIC sobre influenciadores y publicidad (verificar vigencia).
- [ ] Prohibido: spam, engaño, cuentas o "me gusta" comprados, publicar el mismo contenido en exceso, enlaces engañosos, desnudez, productos restringidos.
- [ ] Publicaciones automatizadas: las herramientas de terceros son admitidas, pero la cuenta debe seguir siendo operada de forma legítima; no crear comportamiento automatizado de interacción (seguir, dar "me gusta", comentar) y no evadir los límites de la plataforma.
- [ ] Límites: Instagram limita publicaciones por API por día (la herramienta consulta la cuota antes de publicar) y la herramienta limita a 8 contenidos/día y 8 por red. Verificar vigencia del límite vigente.
- [ ] Las métricas de Meta se usan solo para los informes del negocio; no se revenden ni se combinan con datos de clientes.
- [ ] Meta puede suspender accesos si una aplicación no se usa por un tiempo (por ejemplo 28 días en los términos de la plataforma). Como el acceso va por Composio, verificar si le aplica.
- [ ] Si más adelante se usa una app propia de Meta (no Composio): URL pública de política de privacidad (esta política publicada), instrucciones de eliminación de datos y revisión de la app.

## 2. TikTok
La herramienta **no publica** en TikTok (modo asistido): prepara el video y el texto, y el dueño sube desde el celular.
- [ ] Cumplir las Normas de la Comunidad y los Términos de Servicio de TikTok.
- [ ] Marcar el contenido comercial con el interruptor de "divulgación de contenido" cuando corresponda.
- [ ] Música: usar la Biblioteca de Música Comercial para cuentas de negocio.
- [ ] Si en el futuro se automatiza con la API (anuncios u otro), revisar los Términos para Desarrolladores y la auditoría de aplicaciones. La publicación no se automatiza. **Desde ADR-025 sí se leen cuentas públicas de TikTok por medio de un tercero (ScrapeCreators): ver §8.**

## 3. WhatsApp / WhatsApp Business
La herramienta **no envía** mensajes ni Estados (modo asistido; el módulo de Cloud API está apagado).
- [ ] Cumplir las Condiciones de WhatsApp Business y la Política de Comerciales.
- [ ] No enviar mensajes masivos o no solicitados (spam); solo a quienes aceptaron recibirlos.
- [ ] Para listas de difusión o mensajes a clientes: contar con autorización de los titulares de los datos (Ley 1581) y ofrecer cómo dejar de recibirlos. Esta es la situación que haría **cambiar la política de privacidad** porque ya habría datos de clientes.
- [ ] Si se activa la Cloud API en el futuro: plantillas aprobadas, consentimiento previo (opt-in), ventana de 24 h y límites de calidad.

## 4. Composio (tercero)
Fuentes: términos de servicio, política de privacidad y centro de confianza (trust.composio.dev).
- [ ] Aceptar y guardar copia de los términos vigentes; verificar jurisdicción, límites de responsabilidad y condiciones del plan.
- [ ] Entender que Composio **guarda el acceso** a Instagram y Facebook, y **registros por hasta 1 año** con el texto de las publicaciones y nombres de archivo; los archivos temporales se borran a las ~24 h.
- [ ] Informó un incidente de seguridad en mayo de 2026: usar el proyecto exclusivo "Perchas" y una clave nueva de alcance mínimo; confirmar que la conexión se hizo después del incidente.
- [ ] Nunca enviar datos de clientes (la herramienta ya filtra los argumentos).
- [ ] La retención cero solo existe en planes de pago y no borra lo ya guardado: decidir si se requiere.
- [ ] Registrar a Composio como encargado/proveedor con transferencia internacional en la política de privacidad (ya incluido) y que el abogado valide el requisito legal.
- [ ] Plan de salida: cómo revocar (eliminar la clave y desconectar las cuentas en Composio y en la configuración de Instagram/Facebook).

## 5. Anthropic (API de Claude)
Fuentes: Términos Comerciales, Política de Uso Aceptable (Usage Policy), política de privacidad y de retención de datos de la API.
- [ ] El uso debe respetar la Política de Uso Aceptable: no contenido engañoso o fraudulento, no suplantar, no spam ni desinformación.
- [ ] Verificar vigencia de si los datos de la API se usan para entrenar modelos y de los plazos de retención; documentarlo en la política de privacidad.
- [ ] El dueño es responsable de las salidas de la IA y de su revisión; Anthropic no garantiza exactitud.
- [ ] No enviar datos personales de clientes; solo texto del negocio y promedios.
- [ ] La clave de API es del dueño; revisar topes de gasto y no compartirla.

## 6. Google (Drive y Calendar)
- [ ] Cumplir los Términos de los Servicios de API de Google y la Política de datos de usuario (Limited Use) en lo aplicable.
- [ ] Permisos mínimos: `drive.readonly`, `drive.file`, `calendar.app.created`.
- [ ] En modo "Pruebas" la conexión caduca cada 7 días; para uso continuo, pasar a producción (con la advertencia de app no verificada) o usar Workspace. Verificar vigencia.
- [ ] Recomendado: cuenta de Google dedicada a Perchas.

## 7. Antes de activar el modo real
1. [ ] Política de privacidad y términos revisados por un abogado y política publicada en una URL pública [PENDIENTE: URL].
2. [ ] Datos del responsable completos (NIT, dirección, correo) en la política.
3. [ ] Composio: proyecto exclusivo, clave de alcance mínimo, términos leídos, avisos mostrados.
4. [ ] Piloto solo en Facebook; aprobar cada publicación; comprobar la publicación en la red.
5. [ ] Contenido: sin datos de clientes, con permisos de imagen y música, y promociones veraces (Ley 1480).
6. [ ] Respaldo hecho y frase de paso guardada.
7. [ ] Equipo con contraseña de Windows y BitLocker.
8. [ ] Revisión de políticas de Meta, TikTok, WhatsApp, Composio y Anthropic con fecha de la última revisión: [PENDIENTE: fecha].
9. [ ] Decidir si se requiere inscripción en el RNBD o cualquier otra obligación de la SIC.
10. [ ] Antes de registrar la primera fuente autorizada: permisos escritos guardados y riesgos del §8 aceptados por el dueño.

## 8. Fuentes autorizadas (ADR-025): riesgos ante Meta y TikTok
Nota breve; verificar vigencia de cada política. Ninguna de estas medidas garantiza que las redes no actúen.

1. **Lectura automatizada vía un tercero (scraping).** Los términos de Meta (Instagram y Facebook) y de TikTok prohíben recolectar datos o contenido por medios automatizados sin su permiso, también a través de terceros. ScrapeCreators no es una API oficial. El riesgo recae sobre todo en el proveedor, pero Meta o TikTok pueden considerar responsable a quien lo encarga y tomar medidas sobre las cuentas de Perchas (avisos, menor alcance, bloqueo de funciones o cierre). El permiso del familiar **no** sustituye el permiso de la plataforma.
2. **Contenido de terceros sin crédito.** Meta y TikTok premian el contenido original y reducen la distribución del contenido «no original» (reposts sin cambios sustanciales). Contenido repetido puede quitar el acceso a monetización o a recomendaciones. Si el titular u otra persona denuncia la publicación por propiedad intelectual, la red la retira y suma faltas a la cuenta; varias faltas pueden cerrar la cuenta. Tener el permiso escrito permite responder a una reclamación, pero la red decide.
3. **Marca de agua y metadatos.** Los videos de TikTok con su marca de agua publicados en Instagram o Facebook suelen recibir menos alcance; quitar la marca de agua de otro creador puede considerarse una infracción de los términos de TikTok. Revise cada pieza en la vista previa.
4. **Personas e imágenes.** Las normas de ambas redes permiten denunciar el uso de la imagen de una persona sin su consentimiento. El permiso del titular de la cuenta no cubre a otras personas que aparezcan ni a menores.
5. **Derechos de autor (Ley 23 de 1982, verificar vigencia).** En Colombia el derecho moral del autor a ser reconocido (paternidad) es irrenunciable; el autor puede elegir no exigir el crédito, pero puede cambiar de opinión. Publicar sin crédito es la parte más delicada: el permiso escrito debe decirlo de forma expresa y el abogado debe validarlo. La música incluida en videos ajenos no queda cubierta por el permiso del familiar.
6. **Contenido de marca.** Si el titular de la fuente recibe algo a cambio (pago, descuento, producto), puede tratarse de una relación comercial que las redes y la SIC piden divulgar.

Medidas que ya reducen el riesgo: permiso escrito y revocable; casilla v1 con nombre y fecha; aprobación del dueño en cada pieza; texto propio con el guardián anticopia; tope de 2 piezas por día y presupuesto mensual; piloto con pocas cuentas. Recomendado: empezar con 1 o 2 cuentas de familiares, vigilar avisos de las redes y pausar el módulo ante cualquier advertencia.
