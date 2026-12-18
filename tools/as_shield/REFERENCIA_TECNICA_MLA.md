# Referencia técnica de MLA desde ADMIN

El código de generación vive en `analytica-space/tuerp/tools/as_shield`. El addon `xas_as_shield_license_server` y su generador vendorizado pertenecen a este mismo repositorio.

- Operación automática y recuperación: [AUTOMATION.md](AUTOMATION.md).
- Política: `tools/as_shield/configs/mla.json`.
- Workflow: `.github/workflows/xas-mla-delivery.yml` en TUERP.
- Origen: `analytica-space/MLA`, rama `development`.
- Entrega: `analytica-space/MLA`, rama `shielded/licensed-development`.
- Checkpoint: `analytica-space/tuerp`, rama privada `xas-mla-sync-state`.

Para probar localmente, fija `PYTHONPATH=tools/as_shield/src` y `XAS_MLA_SOURCE` al checkout de MLA. `python -m as_shield.sync` acepta `--config tools/as_shield/configs/mla.json` y `--xas-private-state /ruta/privada/checkpoint.json`. El wrapper `xas_automation.py` guarda el checkpoint mediante el token nativo de Actions en TUERP.

No colocar herramientas, políticas, guías ni workflows de ofuscación en MLA. Las llaves privadas no se versionan. El runtime de verificación y su clave pública sí son componentes necesarios de las entregas del cliente.
