#!/bin/bash
# Aplica una entrega verificada a una base Odoo 17 dedicada en Linux.
set -euo pipefail
umask 077

config=${1:?Falta el archivo local de configuración}
incoming=${2:?Falta la carpeta de módulos verificados}
index=${3:?Falta el índice de la entrega}
# Este archivo pertenece al operador del servidor. El ZIP nunca define comandos.
source "$config"
: "${XAS_DATABASE:?}" "${XAS_SERVICE:?}" "${XAS_ODOO_USER:?}" "${XAS_PYTHON:?}"
: "${XAS_ODOO_BIN:?}" "${XAS_ODOO_CONF:?}" "${XAS_DATA_DIR:?}"
: "${XAS_RELEASES:?}" "${XAS_BACKUPS:?}" "${XAS_HEALTH_URL:?}"
: "${XAS_BACKUP_DSN:?}"

odoo_group=$(id -gn "$XAS_ODOO_USER")
install -d -m 0750 -g "$odoo_group" "$XAS_RELEASES"
install -d -m 0700 "$XAS_BACKUPS"
[ "$(psql --dbname="$XAS_BACKUP_DSN" -Atc 'SELECT current_database()')" = "$XAS_DATABASE" ]
version=$("$XAS_PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["manifest"]["version"])' "$index")
[[ $version =~ ^[0-9]{8}_[0-9]{6}_[0-9]{6}_[0-9a-f]{8}$ ]]
release="$XAS_RELEASES/$version"
current="$XAS_RELEASES/current"
[[ ! -e "$current" || -L "$current" ]]
mkdir "$release"
cp -R "$incoming/." "$release/"
backup=$(mktemp -d "$XAS_BACKUPS/$version.XXXXXX")
[[ ! -L "$current" ]] || readlink "$current" > "$backup/previous-addons.txt"

# Se detiene antes del respaldo para alinear PostgreSQL y los adjuntos de Odoo.
systemctl stop "$XAS_SERVICE"
phase=backup
on_exit() {
    status=$?
    if [ "$status" -ne 0 ]; then
        if [ "$phase" = backup ]; then
            systemctl start "$XAS_SERVICE"
        else
            systemctl stop "$XAS_SERVICE"
            printf 'Actualización incompleta. Odoo queda detenido. Respaldo: %s\n' "$backup" >&2
        fi
    fi
}
trap on_exit EXIT
pg_dump --dbname="$XAS_BACKUP_DSN" --format=custom --file="$backup/database.dump"
pg_restore --list "$backup/database.dump" >/dev/null
if [ -d "$XAS_DATA_DIR/filestore/$XAS_DATABASE" ]; then
    tar -C "$XAS_DATA_DIR/filestore" -czf "$backup/filestore.tgz" -- "$XAS_DATABASE"
    tar -tzf "$backup/filestore.tgz" >/dev/null
fi
cp "$index" "$backup/entrega.json"

# El enlace activo se reemplaza de forma atómica y apunta al paquete completo.
phase=upgrade
chgrp -R "$odoo_group" "$release"
chmod -R g+rX,o-rwx "$release"
ln -s "$release" "$XAS_RELEASES/.current-$version"
mv -T "$XAS_RELEASES/.current-$version" "$current"

# El servicio debe tener current en addons_path. Actualiza los módulos entregados y
# deja que Odoo resuelva su estado y dependencias. Los nuevos se instalan desde Apps.
modules=$("$XAS_PYTHON" -c 'import json,sys; print(",".join(["xas_as_shield_license", *json.load(open(sys.argv[1]))["manifest"]["modules"]]))' "$index")
runuser -u "$XAS_ODOO_USER" -- "$XAS_PYTHON" "$XAS_ODOO_BIN" \
    -c "$XAS_ODOO_CONF" -d "$XAS_DATABASE" -u "$modules" --stop-after-init --no-http
systemctl start "$XAS_SERVICE"
curl --fail --silent --show-error --retry 8 --retry-all-errors --retry-delay 2 --max-time 10 "$XAS_HEALTH_URL" >/dev/null
printf 'Entrega aplicada. Respaldo validado: %s\n' "$backup"
