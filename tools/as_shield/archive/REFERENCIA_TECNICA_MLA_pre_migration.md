> HISTÓRICO. No aplicar estas instrucciones; la operación actual está en ../AUTOMATION.md.

# Manual de generación automática de commits ofuscados — MLA

La entrega actual exige licencia y añade `xas_as_shield_license` a todos los módulos. También existe la subida manual de ZIP en ADMIN, con el mismo generador. Consulta primero [la guía sencilla](../../GUIA_LICENCIAS_AS_SHIELD.md). La rama antigua `shielded/development` es histórica.

## 1. Qué hace esta configuración

Repositorio: https://github.com/analytica-space/MLA

| Elemento | Valor configurado |
|---|---|
| Rama de desarrollo que se vigila | `development` |
| Rama generada automáticamente | `shielded/licensed-development` |
| Módulos incluidos | Todos los módulos con `__manifest__.py` en carpetas directamente bajo la raíz |
| Herramienta | AS Shield 0.4.0, sin PyArmor |
| Python de construcción y ejecución esperado | CPython 3.11; construcción fijada a 3.11.0 |
| Ejecución | GitHub Actions, Ubuntu 24.04 |
| Autenticación | `GITHUB_TOKEN` temporal del propio workflow |
| Detección normal | Cada push recibido en `development` |
| Respaldo | Comprobación en los minutos 7, 22, 37 y 52 de cada hora, sujeta a disponibilidad de GitHub |
| Primera entrega | Fotografía completa de la punta actual; no convierte el historial anterior |
| Entregas siguientes | Un commit protegido por cada commit nuevo |

Ejemplo: si haces tres commits y los envías juntos, se generan tres commits en `shielded/licensed-development`. Si agregas un módulo completo en una carpeta nueva bajo la raíz, se incluye automáticamente en su totalidad. Los archivos eliminados desaparecen de la entrega. Cada commit protegido registra el SHA de su commit original.

**Acceso al código:** ambas ramas están en el mismo repositorio por decisión de configuración. Dar acceso al repositorio permite consultar también el código original de `development`; la rama ofuscada no crea permisos separados. Para entregar al cliente únicamente el resultado, exportar esa rama a un ZIP o a otro repositorio al que el cliente tenga acceso exclusivo.

**Protección real:** AS Shield empaqueta bytecode de forma reversible. Dificulta la lectura casual del Python, pero no equivale a cifrado fuerte ni impide extraer o analizar el bytecode. XML, CSV, JavaScript y recursos siguen legibles. Deben respetarse las licencias de los módulos.

## 2. Archivos que deben existir

En `development`:

```text
.as-shield-licensed.json
.github/workflows/shield-sync.yml
tools/as_shield/pyproject.toml
tools/as_shield/src/as_shield/
tools/as_shield/tests/
MANUAL_GITHUB_ACTIONS_OFUSCACION.md
```

En `main`, la rama predeterminada actual de GitHub:

```text
.github/workflows/shield-sync.yml
```

El archivo en `main` habilita el botón manual y el respaldo programado. El workflow hace checkout explícitamente de `development`, por lo que utiliza el código y la configuración de esa rama. No necesita copiar los módulos ni la herramienta a `main`, ni cambiar la rama predeterminada del repositorio.

El workflow de `development` responde al push sobre esa rama. El workflow de `main` permite la programación y la ejecución manual. Ambos comparten un grupo de concurrencia para no publicar simultáneamente.

## 3. Configuración completa de AS Shield

Archivo `.as-shield-licensed.json`:

```json
{
  "source_id": "analytica-space/MLA",
  "source_branch": "development",
  "destination_branch": "shielded/licensed-development",
  "module_roots": ["."],
  "modules": [],
  "preserve": [],
  "bootstrap": "tip",
  "allow_same_repository": true
}
```

- `source_branch`: rama de la que se obtiene el código confirmado.
- `destination_branch`: rama nueva con el resultado. Debe ser diferente de la fuente.
- `module_roots: ["."]`: detecta módulos en la raíz, por ejemplo `xas_stock_extend/__manifest__.py`. También detecta módulos nuevos futuros con esa estructura.
- `modules`: permite añadir módulos en ubicaciones concretas más profundas si fuera necesario.
- `preserve`: permite conservar determinados Python en texto. Manifiestos y Python declarados como datos ya se conservan automáticamente.
- `bootstrap: tip`: en la primera ejecución genera una entrega completa de la punta vigente; después continúa por commits.
- `allow_same_repository: true`: habilita explícitamente el destino dentro del mismo repo. No permite sobrescribir `development`.

No poner credenciales en este JSON. No cambiar la selección, el intérprete o la herramienta sobre una entrega en marcha sin planificar una reconstrucción; el sincronizador detecta cambios incompatibles de configuración y se detiene.

## 4. Permitir GitHub Actions

Con una cuenta administradora del repositorio:

1. Abrir https://github.com/analytica-space/MLA/settings/actions.
2. En **Actions permissions**, permitir las acciones oficiales usadas por el workflow. Si hay una política de organización más restrictiva, habilitar `actions/checkout` y `actions/setup-python` mediante esa política.
3. En **Workflow permissions**, permitir lectura y escritura si la política del repositorio u organización lo requiere.
4. Guardar los cambios.

El workflow declara `permissions: contents: write`. Esa capacidad se necesita para crear y avanzar `shielded/licensed-development`. No solicita aprobación de pull requests ni permisos sobre otros repositorios.

La revisión inicial encontró Actions habilitado y permisos de workflow de escritura. No es necesario crear secretos, claves SSH, PAT, variables especiales ni instalar paquetes externos para este flujo dentro del mismo repo. `GITHUB_TOKEN` se entrega automáticamente a cada ejecución y no debe copiarse al código ni al manual.

Si existen reglas de protección o rulesets, comprobar que permitan al actor de Actions crear y actualizar `shielded/licensed-development`. Mantener protegida `development`; no desactivar reglas generales para resolver un error de publicación. Si la organización exige cambios mediante PR, adaptar la instalación a esa política.

## 5. Instalar o reinstalar desde cero

Si los archivos ya están instalados, pasar a la sección 6.

1. Incorporar la herramienta, pruebas, `.as-shield-licensed.json`, workflow y este manual a `development`.
2. Revisar el diff y hacer commit y push a `development`.
3. Incorporar **solo** `.github/workflows/shield-sync.yml` a `main`, con el mismo contenido. Esto habilita respaldo y botón manual; no requiere fusionar ramas completas.
4. No crear `shielded/licensed-development` partiendo de `development`. El workflow la crea con un commit raíz propio. Si ya existe una rama con ese nombre que no fue generada por AS Shield, el proceso se detendrá para no sobrescribirla.
5. Revisar la primera ejecución en la pestaña **Actions**.

Los SHAs de las acciones oficiales están fijados en el YAML para evitar cambios de versión implícitos. Actualizarlos de forma revisada cuando sea necesario.

## 6. Primera ejecución y verificación

1. Abrir https://github.com/analytica-space/MLA/actions.
2. Seleccionar **Generate shielded development**.
3. Abrir la ejecución disparada por el push de instalación; alternativamente, pulsar **Run workflow** cuando el archivo ya exista en `main`.
4. Para ejecución manual, elegir `main` en el selector del workflow; los módulos se seguirán leyendo de `development`.
5. Mantener activada la opción **Publicar commits en shielded/licensed-development** para crear/actualizar el destino.
6. Esperar a que terminen los pasos:
   - Checkout de `development` con historial completo.
   - Preparación de CPython 3.11.0.
   - Pruebas del generador y de sincronización Git.
   - Generación y publicación de commits.
   - Resumen de resultado.
7. Revisar que **Publicados** sea `True` y que no haya errores.
8. Abrir https://github.com/analytica-space/MLA/tree/shielded/licensed-development.
9. Verificar que estén los módulos esperados, los manifiestos legibles y los Python transformados.
10. En los commits del destino, verificar `Source-Commit` contra la versión fuente.

Un resumen `up-to-date`, cero commits y `Publicados: False` es normal cuando la rama ya estaba sincronizada: no significa error.

El resumen indica `Validación: compile-only`: se comprueba compilación y construcción, además de las pruebas de la herramienta, pero **no se instala cada módulo en Odoo por cada commit**. Antes de desplegar al cliente, validar en su versión exacta de Odoo/Python y una base temporal. La validación funcional de todos los módulos MLA queda fuera de la mera generación.

## 7. Uso diario: ya no requiere pasos manuales

Trabajar y hacer commits normalmente en `development`. Cuando esos commits lleguen a GitHub mediante push, el workflow los procesará. También cubre merges, commits hechos desde la interfaz web y pushes desde IDE o terminal.

Los commits que solo existen en una computadora no son visibles para GitHub hasta su push. Los commits hechos por otro workflow con `GITHUB_TOKEN` no disparan necesariamente otro workflow de push; la comprobación programada recupera esos cambios. Para procesarlos inmediatamente, ejecutar manualmente el workflow después del push o integrar una llamada explícita desde el proceso productor.

La comprobación programada no garantiza un plazo exacto: GitHub puede retrasarla. No hace commits nuevos cuando no hay cambios pendientes. Si GitHub desactiva Actions o el workflow, hay que reactivarlo; el cursor permite recuperar commits pendientes que permanezcan en el historial fuente.

No editar ni fusionar manualmente `shielded/licensed-development`, ni fusionarla de regreso a `development`. Esa rama la administra el generador.

## 8. Probar cambios sin publicar

Desde **Actions → Generate shielded development → Run workflow**:

1. Elegir `main` como rama del workflow.
2. Desmarcar **Publicar commits en shielded/licensed-development**.
3. Ejecutar y revisar el resumen.

Se generan commits en el espacio temporal del runner, pero no se envían a GitHub. El resumen mostrará `Publicados: False`. Los archivos temporales no se conservan como un artefacto descargable; para inspeccionar el diff completo usar una previsualización local.

Ejemplo local, con un checkout que contenga el historial completo de `development` y CPython 3.11:

```sh
PYTHONPATH=tools/as_shield/src python3 -m as_shield.sync \
  --source-repo . \
  --config .as-shield-licensed.json \
  --destination https://github.com/analytica-space/MLA.git \
  --output /tmp/mla-shield-preview-nueva
```

La carpeta de salida debe ser nueva. Sin `--publish` no publica. Para consultar un repo privado localmente se necesitan las credenciales habituales de Git; no se copia el token de Actions.

## 9. Agregar módulos nuevos

Crear una carpeta técnica válida en la raíz, por ejemplo:

```text
xas_nuevo_modulo/
  __init__.py
  __manifest__.py
  models/
  views/
  security/
```

Confirmarla con Git y hacer push a `development`. No es necesario añadirla a una lista: `module_roots: ["."]` detecta el manifiesto y procesa el módulo completo. Un módulo ubicado en `otra_carpeta/xas_nuevo_modulo` necesitaría añadir esa carpeta como raíz o el módulo como ruta explícita, con una migración revisada de la configuración.

Se rechazan symlinks y submódulos dentro de las carpetas seleccionadas. Los recursos no Python se copian; revisar que un módulo no incluya backups, claves o archivos que no deban distribuirse.

## 10. Resolver errores

| Síntoma | Causa probable | Acción |
|---|---|---|
| No aparece el botón Run workflow | Falta el YAML en `main` | Incorporar el mismo archivo workflow a `main` |
| No se ejecuta al hacer push | La rama no es `development`, Actions desactivado o push de otro bot con GITHUB_TOKEN | Verificar rama, permisos y ejecución de respaldo/manual |
| Error 403 o push rechazado | Permisos o reglas de rama | Revisar `contents: write` y reglas aplicables a `shielded/licensed-development` |
| Error de sintaxis Python | Un commit fuente no compila | Revisar el archivo/commit indicado; el lote no se publica parcialmente |
| Cambió la configuración, herramienta o Python | La huella difiere de la entrega anterior | Planificar migración o una rama protegida nueva; no borrar estado a ciegas |
| Rama destino existe sin estado AS Shield | Fue creada manualmente desde otro historial | Elegir un nombre nuevo o revisar la rama existente antes de cualquier sustitución |
| Cambios manuales detectados en destino | Alguien añadió commits al espejo | Detener ediciones manuales y revisar la divergencia |
| Historial fuente reescrito | Force-push/rebase de commits ya entregados | Revisar una migración; la herramienta no borra historia del cliente |
| `stale-or-rewound-source` | La fuente está detrás del punto ya entregado | Revisar si hubo rewind o una lectura antigua; no se publica hacia atrás |
| Push concurrente rechazado | Otra ejecución avanzó el destino | Reintentar tras finalizar la otra; el cursor evita duplicados |
| Error de versión al arrancar el módulo | Python del cliente diferente | Reconstruir y probar con el CPython apropiado; no editar el guard para ocultarlo |

Para ver el error: **Actions → ejecución → job shield → paso rojo**. Para reintentar tras revisar la causa, usar **Re-run failed jobs** o **Re-run all jobs**. El job lee la punta actual de `development` y se pone al día desde el último commit publicado.

Si un commit intermedio es inválido, un arreglo en un commit posterior no vuelve válida aquella versión: el requisito de un resultado por cada commit hace que la cola permanezca detenida. Hace falta decidir una corrección/migración explícita; el generador no omite esa versión silenciosamente.

## 11. Pausar y reanudar

Para pausar: **Actions → Generate shielded development → menú de tres puntos → Disable workflow**. La rama generada permanece como estaba.

Para reanudar: habilitar el workflow y ejecutar **Run workflow**. Se procesan los commits pendientes desde la última publicación, siempre que no se haya reescrito el historial. Confirmar en el resumen que publicó correctamente.

## 12. Entregar el resultado

En la rama `shielded/licensed-development`, usar **Code → Download ZIP** para una entrega puntual, o desplegar específicamente esa rama en un entorno de prueba del cliente. El paquete conserva sus manifiestos y recursos y no necesita instalar AS Shield ni PyArmor para ejecutarse; sí requiere el CPython compatible.

No entregar credenciales del repositorio como mecanismo para mostrar exclusivamente la rama protegida: los permisos son de repositorio, no de rama.

## 13. Referencias

- Eventos y programación: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
- Eventos hechos con GITHUB_TOKEN: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow
- Herramienta incluida: `tools/as_shield/`
- Configuración activa: `.as-shield-licensed.json`
- Workflow: `.github/workflows/shield-sync.yml`

## Ensayo reproducible en Linux

El procedimiento y sus límites están en [validation/README.md](validation/README.md).
Genera todos los módulos reales y prueba instalación limpia, actualización y
licenciamiento de una muestra Community aislada. El workflow exige este ensayo
antes de publicar y conserva evidencia como artefacto. Consultar `result.json`:
preparar el ensayo o aprobar pruebas locales no significa que Linux haya pasado.
