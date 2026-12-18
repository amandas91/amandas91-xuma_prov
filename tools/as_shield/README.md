# AS Shield - generador privado de ADMIN

Herramienta independiente escrita desde cero con la biblioteca estándar de Python. No contiene código, runtime, claves ni componentes de PyArmor. Permite transformar uno o varios módulos completos y distribuirlos sin sus archivos Python en texto legible.

**Alcance de protección:** empaquetado reversible de bytecode. No equivale a PyArmor, no cifra con una clave secreta y no impide extraer bytecode, constantes o cadenas. Una persona con conocimientos puede desempaquetarlo, inspeccionarlo y tratar de descompilarlo. Resulta útil para ocultar la lectura casual y probar el flujo de distribución; no debe venderse como una protección fuerte de propiedad intelectual.

## Funcionamiento

1. Compila cada Python con CPython, conservando nombres, firmas, docstrings, decoradores y asserts.
2. Serializa el objeto compilado con `marshal`, lo comprime con `zlib` y lo representa en Base85.
3. Genera un `.py` de arranque que comprueba el intérprete y ejecuta el bytecode en el espacio de nombres del módulo.
4. Conserva idénticos el manifiesto, XML, CSV, imágenes, traducciones y demás recursos.
5. Conserva como texto los `.py` declarados en listas de datos/demo del manifiesto; se pueden añadir exclusiones con `--preserve`.
6. Publica la salida local solo cuando todos los archivos se han procesado. Nunca modifica el módulo fuente ni sobrescribe una salida existente.

La herramienta no establece una cuota comercial ni un umbral arbitrario de KB. Sigue limitada por la memoria disponible y por el compilador Python. Genera un inventario con hashes para verificar cada archivo. Los avisos iniciales de licencia/comentarios se conservan; no reemplaza obligaciones de licencia del módulo original.

## Usar sin instalar

Desde la raíz del repositorio TUERP, usando CPython 3.11 para las entregas Odoo 17:

```sh
PYTHONPATH=tools/as_shield/src /Users/giovanyvillarrealsoto/.pyenv/versions/odoo17/bin/python -m as_shield \
  /ruta/privada/modulo_original \
  -o outputs/as_shield_otra_entrega
```

Varias carpetas de módulos pueden pasarse antes de `-o`. Cada módulo se procesa completo, incluidos sus inicializadores y módulos recién incorporados. Los nombres de carpeta no deben repetirse. Para conservar un Python específico en texto, añadir `--preserve 'ruta/archivo.py'`.

También se incluye `pyproject.toml` para instalar la herramienta mediante pip en un entorno propio; la transformación no requiere paquetes externos. El módulo generado solo necesita la biblioteca estándar de CPython, sin instalar AS Shield en el cliente.

## Compatibilidad y límites

- Construir para la misma implementación CPython y versión mayor/menor del servidor. Python 3.11 no equivale a Python 3.12; el arranque rechaza versiones distintas.
- No se garantiza compatibilidad entre todos los parches de CPython; probar el intérprete exacto de destino. No reutilizar bytecode antiguo al actualizar Python sin reconstruir y validar.
- Se preservan nombres técnicos de Odoo, contratos RPC y referencias desde XML; no se renombra indiscriminadamente el ORM.
- La extracción automática de traducciones y herramientas que lean el fuente, como `inspect.getsource`, depuradores, coverage o algunos complementos, pueden verse afectadas. Los archivos PO existentes se copian sin cambios, pero no se ha validado la traducción en ejecución.
- Los archivos mantienen su extensión `.py`, pero su contenido contiene bytecode empaquetado. XML, CSV y JavaScript continúan legibles; no hay ofuscación de JavaScript.
- El empaquetado por sí solo no ofrece protección nativa ni integridad resistente a root. Las entregas con política de licencia incorporan el validador obligatorio, activación por instalación y plazo firmado sin conexión.
- Las entradas y el bytecode deben ser de confianza. Esta herramienta no aísla ni vuelve seguro código malicioso.
- Se rechazan enlaces simbólicos y se omiten cachés Python y directorios Git. Revisar qué recursos incluye cada módulo antes de distribuir.
- La sincronización Git está implementada en `as_shield.sync`; su activación en GitHub requiere fijar repositorios, ramas y credenciales. Véase [AUTOMATION.md](AUTOMATION.md).

## Destino en el mismo repositorio

Se permite mediante `allow_same_repository: true` y una rama destino diferente. Los permisos de acceso siguen siendo de repositorio: otra rama no oculta el original a sus colaboradores. Para MLA, el proceso se ejecuta sólo en TUERP; consulta [AUTOMATION.md](AUTOMATION.md).

## Entregas por proyecto mediante SFTP

**Administrador.** En el servidor de TU ERP, crea un depósito fuera de cualquier ruta pública de Odoo. Configura su ruta absoluta en el parámetro `xas_as_shield.release_root` de `ADMIN_TU_ERP`. El usuario de Odoo necesita escritura en el depósito. El usuario SFTP de lectura necesita acceso al proyecto asignado y a sus ancestros, por ejemplo mediante grupo compartido o ACL. Aprovisiona su llave SSH y la clave de host por un canal de administración. Si se configura un directorio raíz restringido en OpenSSH, usa en el cliente la ruta visible dentro de él.

En **Licencias AS Shield → Ofuscar módulos**, elige el proyecto, genera el ZIP y pulsa **Publicar entrega**. Se escriben el ZIP, un índice firmado para esa versión y `latest.json` al final. Las entregas son completas por proyecto, con los módulos que el cliente debe conservar. El primer ZIP y su índice quedan disponibles como entrega inicial. Las fechas del nombre están en UTC.

**Cliente.** Instala el actualizador con CPython 3.11 y el extra `encryption`. La clave pública de ADMIN se obtiene de la configuración de confianza del cliente, por ejemplo del `xas_catalog.json` del validador ya distribuido. El JSON local, propiedad del operador, tiene esta forma:

```json
{
  "project": "shield_qa",
  "sftp": "shield-qa@entregas.ejemplo.com",
  "remote_root": "/entregas",
  "public_key": "CLAVE_PUBLICA_ED25519_DE_ADMIN",
  "state_dir": "/var/lib/as-shield/shield_qa",
  "installed_modules": ["xas_shield_demo"],
  "apply_command": "/opt/as-shield/xas_client_apply.sh /etc/as-shield/odoo-client.conf"
}
```

Primero ejecuta `as-shield-update /etc/as-shield/client.json` para verificar la entrega. `--aplicar` ejecuta el procedimiento local. Para una base Linux dedicada, el procedimiento incluido recibe la configuración local como primer argumento. Define `XAS_DATABASE`, `XAS_SERVICE`, `XAS_ODOO_USER`, `XAS_PYTHON`, `XAS_ODOO_BIN`, `XAS_ODOO_CONF`, `XAS_DATA_DIR`, `XAS_RELEASES`, `XAS_BACKUPS`, `XAS_BACKUP_DSN` y `XAS_HEALTH_URL`. Usa un servicio PostgreSQL o un mecanismo de autenticación local para el respaldo y configura una URL de salud de esa base. Incluye `XAS_RELEASES/current` en `addons_path`; al incorporar una instalación existente, crea ese enlace al paquete vigente y elimina rutas duplicadas de esos mismos módulos. El procedimiento actualiza los módulos ya instalados. Los módulos nuevos se activan desde **Apps**.

Tras comprobar una actualización manual en QA, se pueden instalar las unidades de `deploy/` y activar el temporizador. El ejemplo consulta diariamente a las 03:00, hora del servidor. Si la base comparte el servicio o los archivos de addons con otras bases, elige un procedimiento local que respalde, actualice y verifique todas las bases afectadas antes de habilitar el temporizador.

Si falla la actualización después de activar la nueva carpeta, Odoo queda detenido y `pending.json` evita reintentos ciegos. Antes de quitar ese indicador, el operador debe comprobar el estado y decidir si termina la actualización o recupera conjuntamente código, PostgreSQL y adjuntos.

**Día cero en QA.** Ejecuta `as-shield-update /etc/as-shield/client.json --version VERSION_INICIAL --guardar-zip /ruta/qa/inicial.zip` para recuperar el ZIP histórico verificado. Usa una copia QA aislada y el respaldo de base y adjuntos compatible con esa entrega. La suspensión comercial se realiza mediante la licencia en AS Shield.

**Seguimiento en ADMIN.** En **Licencias AS Shield → Licencias → [licencia] → Clientes SFTP**, registra la instalación y su proyecto, la cuenta SFTP, la huella de la llave pública y el estado de acceso comprobado. La descarga y la solicitud de empaquetado se registran en la ficha. Estos campos operativos requieren evidencia aportada por el administrador mientras se integra el aprovisionamiento SSH y la telemetría del cliente.

**Inventario.** En **Licencias AS Shield → Historial de entregas SFTP**, consulta los ZIP encontrados en las carpetas de proyectos del depósito. **Actualizar inventario** vuelve a leer el disco. El indicador de firma se refiere al índice asociado y al tamaño declarado. La verificación del SHA-256 del ZIP se realiza en el actualizador al descargar.
