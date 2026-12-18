# Validación privada desde TUERP

Las herramientas están en TUERP. Coloca un checkout de MLA en `.xas_sources/MLA` (ignorado por Git) o configura `XAS_MLA_SOURCE` para las pruebas unitarias. El Docker Compose espera el checkout en `.xas_sources/MLA` y aísla la red del contenedor de prueba.

# Validación reproducible AS Shield / MLA en Linux

Desde la raíz de MLA, con Docker Engine y Compose v2:

```bash
export XAS_SOURCE_SHA="$(git rev-parse HEAD)"
export XAS_EVIDENCE_DIR="$(pwd)/tools/as_shield/validation/evidence/linux-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$XAS_EVIDENCE_DIR"
set -o pipefail
docker compose -p xas-shield-validation -f tools/as_shield/validation/compose.yml up \
  --build --abort-on-container-exit --exit-code-from validation 2>&1 | tee "$XAS_EVIDENCE_DIR/compose.txt"
# Después de revisar el código de salida y la evidencia:
docker compose -p xas-shield-validation -f tools/as_shield/validation/compose.yml down -v
```

Ejecutar desde un checkout limpio permite vincular los resultados a un commit. El
workflow conserva el SHA y publica desde ese mismo commit, aunque development
avance durante la prueba. Las correcciones están publicadas en la rama
`fix/as-shield-linux-validation`; no se ha modificado `development` ni la entrega
protegida de clientes.

## Entorno y alcance

- Linux, CPython 3.11.11 Bookworm, PostgreSQL 16.6 y Odoo Community 17 en el commit
  `96359b03bae9dda0bb3732ed0e2a2d567142649f`. Las imágenes tienen versiones fijas;
  para inmovilizar también reconstrucciones del sistema base se pueden registrar
  sus digests. APT y las dependencias transitivas todavía dependen del repositorio.
- Generación e importación usan el mismo intérprete. AS Shield exige el mismo
  CPython mayor/menor en destino; esta prueba no certifica Python 3.10 o 3.12.
- Se generan los 31 módulos reales. Instalación y actualización funcionales:
  `xas_user_mass_group` y `mx_grupo_mla_company_logo`, sin dependencias Enterprise.
- Clave Ed25519 efímera y servicio de licencias sintético en loopback dentro del
  contenedor. No contacta ADMIN ni usa licencias reales. La compatibilidad del
  servidor ADMIN y del generador manual por navegador requiere otra prueba.
- PostgreSQL solo es accesible en la red Compose, sin puertos publicados; datos
  en tmpfs y nombre de base aleatorio. No conectar este ensayo a producción.
- Se utiliza cryptography del requirements de Odoo (3.4.8 para Python 3.11).
  Forzar `cryptography>=43` junto a esos requirements produce un conflicto de
  resolución y puede romper el pyOpenSSL antiguo. No se actualizan dependencias
  del cliente como parte de este ensayo.

## Escenarios que deben pasar

1. Pruebas unitarias y generación de todos los módulos; dependencia del validador.
2. Base nueva: instalar validador y guardar credenciales sintéticas con commit
   antes de instalar módulos protegidos. El cliente consulta otro cursor SQL.
3. Intento real de instalación offline: `button_immediate_install` debe rechazar
   desde el `pre_init_hook`; no basta con que el proceso termine sin error.
4. Instalación online con firma válida, llamada al método real del logo y al
   wizard; creación de grupo con campo `color_code`.
5. Copia temporal del módulo de grupos con versión `17.0.99.0.1` y cambio XML;
   regenerar el paquete, sustituirlo y ejecutar `-u` en procesos nuevos.
   Comprobar versión, XML actualizado y persistencia del registro anterior.
6. Impedir quitar el validador con dependientes instalados.
7. Uso offline dentro del lease; instalación rechazada aunque exista ese lease.
8. Reloj de prueba posterior al vencimiento, servidor offline: rechazar tanto
   método real como lectura del campo protegido. No se cambia el reloj del host.
9. Renovación online y recuperación del método real.
10. Denegación firmada y firma inválida rechazadas. Las pruebas unitarias cubren
    también vínculo con otra base, nonce, alteración de fechas y retroceso de reloj.

Cada shell exige una marca final explícita; ni exit 0 ni un mensaje de carga de
Odoo cuentan por sí solos como aprobación. Un fallo detiene el ensayo con código
no cero y `result.json` registra `failed`. Si falla construir la imagen, la evidencia
es `compose.txt`; no habrá resultados funcionales.

## Evidencia

`result.json` resume pasos, versiones, plataforma, peticiones y SHA-256 del paquete;
`build-report.json` y `update-build-report.json` contienen hashes de fuentes y
salidas; cada escenario conserva su salida en `.txt`. La clave privada no se
escribe. GitHub Actions conserva el artefacto `as-shield-linux-validation` durante
30 días y exige éxito antes del job de publicación. Los resultados Linux nuevos
se ignoran en Git; conservar el artefacto o copiarlos al expediente de entrega.

`evidence/2026-11-12-local/` documenta únicamente pruebas ejecutadas en macOS:
39 pruebas aprobadas, generación de 31 módulos y regresión real del controlador.
La integración Linux se ejecutó después en GitHub Actions, porque el enlace de
Docker de este equipo apunta a una aplicación ausente. No interpretar las pruebas
locales como validación funcional de los 31 módulos.

### Resultado Linux: aprobado el 12 de noviembre de 2026

[Ejecución 43301680301](https://github.com/analytica-space/MLA/actions/runs/43301680301),
commit de código `f1a1000b265ed9fffd445fcc9fe04267bc7fdd44`:

- 39 pruebas unitarias, generación de 31 módulos reales y 17 pasos Linux aprobados.
- Instalación limpia y actualización funcional de los dos módulos de muestra.
- Persistencia, bloqueo offline de instalación, lease offline válido, vencimiento,
  renovación parcial, vínculo con la base, permisos por módulo, denegación y firma.
- Sincronización Git: 3 commits generados, `published=false`.

El [resumen persistente](evidence/2026-11-12-linux-summary.json) registra también
los dos fallos anteriores, versiones, hashes de evidencia y referencia del
artefacto de GitHub. Los logs originales descargados permanecen localmente en
`evidence/linux-43300217558/`, `evidence/linux-43300853044/` y
`evidence/linux-43301680301/`; Git los ignora. El artefacto remoto tiene retención
de 30 días. Los cambios posteriores al commit ensayado solo añaden documentación
y este resumen, sin modificar la implementación.

## Fallos identificados y correcciones

- `xas_sign_extend/controllers/controllers.py` hereda de `Controller` importado
  directamente. Antes se detectaba solo `http.Controller`: su ruta de subida
  carecía de guardia. Se reconocen ahora imports directos, alias y subclases;
  la regresión usa el archivo real y conserva decorador y docstring.
  `controller-regression.json`: antes 0 guardias, después 1.
- El workflow publicaba después de pruebas sintéticas de Python/Git, sin instalar
  Odoo. Se agrega requisito Linux con módulos reales y evidencia incluso al fallar.
- Separar validación/publicación sin fijar el origen permite publicar un commit
  distinto al ensayado. El SHA validado se transmite al job de publicación y fija
  su rama local de origen.

El primer ensayo Linux detectó además `AttributeError: res.company.logo_128`
en `mx_grupo_mla_company_logo`. Se corrigió el módulo real para usar `logo_web`
(con fallback a `logo`), disponibles en Odoo 17, y se incrementó su versión.
El escenario comprueba que el método devuelve la imagen real de la compañía.
No se desplegó a clientes.
La prueba de actualización cambia únicamente una copia temporal del módulo real.
La cobertura de controladores se verifica por AST, sin ejecutar una petición HTTP
real de subida ni instalar el conjunto Enterprise de `xas_sign_extend`.

El segundo ensayo (`43300853044`) alcanzó actualización, persistencia y
vencimiento, pero detectó que «Validar ahora» usaba el primer módulo empaquetado
como prueba, aunque la licencia cubriera solo otros módulos. El cliente ahora
renueva sobre el último módulo usado en la base; conserva la comprobación de
permisos por módulo. El ensayo mantiene los 31 módulos en el ZIP y licencia solo
los dos instalados para reproducir esta regresión. También comprueba el rechazo
al cambiar el UUID de la base y al retirar los permisos del módulo real.
