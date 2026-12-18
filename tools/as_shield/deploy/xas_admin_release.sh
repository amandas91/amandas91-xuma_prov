#!/bin/bash
set -euo pipefail
xas_repo=/opt/odoo/odoo19/tuerp
xas_expected=${1:?Supply exact reviewed release commit}
xas_backup=/var/backups/xas-shield-release-$(date -u +%Y%m%d-%H%M%S)
xas_dbs=$(sudo -u postgres psql -d postgres -Atc "select datname from pg_database where not datistemplate and datallowconn")
xas_targets=()
while IFS= read -r xas_db; do
 if [ "$(sudo -u postgres psql -d "$xas_db" -Atc "select to_regclass('public.ir_module_module') is not null")" = t ]; then
  if [ "$(sudo -u postgres psql -d "$xas_db" -Atc "select count(*) from ir_module_module where name='xas_as_shield_license_server' and state='installed'")" = 1 ]; then
   xas_targets+=("$xas_db")
  fi
 fi
done <<< "$xas_dbs"
[ "${#xas_targets[@]}" -gt 0 ]
xas_generator_rel=xas_as_shield_license_server/xas_generator
sudo -u odoo19 git -C "$xas_repo" diff --quiet -- . ":(exclude)$xas_generator_rel"
sudo -u odoo19 git -C "$xas_repo" diff --cached --quiet
xas_before=$(sudo -u odoo19 git -C "$xas_repo" rev-parse HEAD)
sudo -u odoo19 git -C "$xas_repo" cat-file -e "$xas_expected^{commit}"
sudo -u odoo19 git -C "$xas_repo" merge-base --is-ancestor "$xas_before" "$xas_expected"
sudo install -d -o postgres -g postgres -m 700 "$xas_backup"
xas_data_dir=$(sudo -u odoo19 env PYTHONPATH=/opt/odoo/odoo19 /opt/odoo/odoo19/odoo19-venv/bin/python3 -c "from odoo.tools import config; config.parse_config(['-c','/etc/odoo19.conf']); print(config['data_dir'])")
for xas_db in "${xas_targets[@]}"; do
 sudo -u postgres pg_dump -Fc -d "$xas_db" -f "$xas_backup/$xas_db.dump"
 sudo -u postgres pg_restore -l "$xas_backup/$xas_db.dump" >/dev/null
 if sudo test -d "$xas_data_dir/filestore/$xas_db"; then
  sudo tar -czf "$xas_backup/$xas_db-filestore.tgz" -C "$xas_data_dir/filestore" "$xas_db"
  sudo tar -tzf "$xas_backup/$xas_db-filestore.tgz" >/dev/null
  sudo chmod 600 "$xas_backup/$xas_db-filestore.tgz"
 fi
 printf 'BACKUP_OK %s\n' "$xas_db"
done
sudo sh -c 'printf "%s\n" "$1" > "$2"' sh "$xas_before" "$xas_backup/before-commit.txt"
# Conserva el generador activo junto al respaldo de las bases.
xas_addon="$xas_repo/xas_as_shield_license_server"
if sudo test -d "$xas_addon/xas_generator"; then
 sudo tar -czf "$xas_backup/generator.tgz" -C "$xas_addon" xas_generator
 sudo tar -tzf "$xas_backup/generator.tgz" >/dev/null
 sudo chmod 600 "$xas_backup/generator.tgz"
fi
sudo systemctl stop odoo19.service odoo19-public-admin.service odoo19-public-client.service
trap 'sudo systemctl start odoo19.service odoo19-public-admin.service odoo19-public-client.service' EXIT
# Conserva las diferencias de los despliegues que regeneraban esta carpeta.
if sudo -u odoo19 git -C "$xas_repo" status --porcelain -- "$xas_generator_rel" | grep -q .; then
 sudo -u odoo19 git -C "$xas_repo" stash push --include-untracked -m "AS Shield generator before $xas_expected" -- "$xas_generator_rel"
fi
sudo -u odoo19 git -C "$xas_repo" merge --ff-only "$xas_expected"
test -f "$xas_addon/xas_generator/as_shield/encryption.py"
for xas_db in "${xas_targets[@]}"; do
 sudo -u odoo19 /opt/odoo/odoo19/odoo19-venv/bin/python3 /opt/odoo/odoo19/odoo-bin -c /etc/odoo19.conf -d "$xas_db" -u xas_as_shield_license_server --no-http --workers=0 --stop-after-init --max-cron-threads=0 --logfile=/tmp/xas-release-upgrade.log
 sudo -u postgres psql -d "$xas_db" -Atc "select current_database(),name,latest_version,state from ir_module_module where name='xas_as_shield_license_server'"
done
sudo systemctl start odoo19.service odoo19-public-admin.service odoo19-public-client.service
trap - EXIT
systemctl is-active odoo19.service odoo19-public-admin.service odoo19-public-client.service
curl --retry 5 --retry-delay 2 --retry-all-errors --max-time 15 -fsS https://tuerp.analyticaspace.online/xas-as-shield/v1/public-key
printf '\nRELEASE_OK commit=%s backup=%s targets=%s\n' "$xas_expected" "$xas_backup" "${xas_targets[*]}"
