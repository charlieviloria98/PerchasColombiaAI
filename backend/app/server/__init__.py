"""Etapa 3: modo servidor (Linux/Docker detrás del proxy HTTPS de la plataforma de hosting).

En el equipo del dueño Perchas sigue en modo ``local`` (127.0.0.1 y Administrador de
credenciales de Windows). En ``servidor`` escucha en la red del contenedor, confía en el proxy
HTTPS, guarda los secretos en un archivo cifrado con una clave maestra que da la plataforma y
construye las URL de vuelta de Google con la URL pública (ADR-028).
"""
