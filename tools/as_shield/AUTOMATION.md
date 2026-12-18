# Automatización privada de MLA

El generador, sus pruebas, la política pública, los informes y el workflow pertenecen a `analytica-space/tuerp`. MLA no necesita herramientas ni workflows de ofuscación.

1. En TUERP abre **Actions > XAS - Private MLA delivery > Run workflow**.
2. Mantén `publish` activado para publicar, o desactívalo para una vista previa.
3. El job lee `MLA/development`, prueba todos los módulos y publica los commits pendientes en `MLA/shielded/licensed-development`.
4. Se repite por horario cada 15 minutos; GitHub puede retrasar ejecuciones programadas. Los commits pendientes se procesan en orden, no se agrupan en un único commit.
5. El checkpoint se guarda exclusivamente en la rama privada `tuerp/xas-mla-sync-state`, archivo `xas_mla_state.json`. La entrega no contiene `.as-shield/state.json` ni `build-report.json`.

## Credenciales separadas

- `XAS_MLA_DEPLOY_KEY`: secreto cifrado de Actions **en TUERP**. Es una llave SSH dedicada cuyo único destino es MLA, con permiso de escritura para publicar la rama de entrega. No se guarda en archivos del repositorio.
- La llave pública SSH se registra como deploy key de MLA; no es la llave de firma de licencias.
- La llave privada Ed25519 de licencias permanece en la base ADMIN, parámetro `xas_as_shield.signing_private_key`. Nunca se versiona, ni siquiera en este repositorio privado.
- Las claves de activación permanecen en los contratos de ADMIN; la identidad privada del cliente permanece fuera de PostgreSQL en su servidor.
- El token nativo de Actions de TUERP sólo guarda el checkpoint en TUERP; no se copia una credencial personal del administrador.

Las pruebas Linux se ejecutan sin acceso de red externo en tiempo de ejecución. No reciben la llave de despliegue ni el token de GitHub. La construcción de la imagen descarga las dependencias oficiales antes de ejecutar código de los addons.

## Recuperación de un checkpoint

La publicación del paquete y la escritura del checkpoint pertenecen a dos repositorios y no forman una transacción atómica. Si el paquete se publicó pero GitHub rechazó guardar el checkpoint, la próxima ejecución se detiene al detectar el desacuerdo. Recupera `checkpoint.json` del artefacto privado de esa ejecución, comprueba que `destination_commit` coincide con la punta de la entrega y guárdalo en la rama privada del estado antes de reintentar. No retrocedas el destino ni inventes un SHA.

La primera ejecución migra el checkpoint antiguo desde la entrega y retira los metadatos del árbol actual. Eso no elimina su historial anterior. La limpieza histórica requiere una operación separada, coordinada y respaldada.
