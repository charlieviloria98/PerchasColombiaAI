#!/bin/sh
# Arranque del contenedor (modo servidor, ADR-028).
# Railway y Fly montan el volumen /data como root: aquí (como root) se le da a «perchas» y
# luego se ejecuta TODO sin privilegios (setpriv). Nunca corre la app como root.
set -eu
export PERCHAS_PORT="${PORT:-8080}"
if [ "$(id -u)" = "0" ]; then
    mkdir -p /data
    if [ "$(stat -c %u /data)" != "10001" ]; then
        chown -R perchas:perchas /data
    fi
    chmod 700 /data
    exec setpriv --reuid=perchas --regid=perchas --init-groups --inh-caps=-all "$0" "$@"
fi
cd /app/backend
# FFmpeg viene en la imagen (inmutable): se registra su huella en el volumen en cada arranque.
python -m app.media.toolpin --registrar >/dev/null
exec python -m app.main