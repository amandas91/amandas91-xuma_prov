# Recorridos de ayuda TU ERP

Los recorridos utilizan `web_tour.tour` y sus pasos nativos. Se guardan en administración,
vinculados a `xas.ai.source`; no duplican tickets ni conceden acceso técnico a la base.

## Preparación y aprobación

- Al quedar lista una propuesta de solución, una tarea programada prepara un borrador
  de recorrido (máximo uno cada cinco minutos, solamente en la base administradora).
- También puede prepararse desde **Base de conocimiento → Recorrido guiado →
  Proponer recorrido con IA** usando el proveedor ya configurado.
- **Revisar pasos** abre el editor nativo. Comprueba y corrige cada selector, instrucción,
  interacción y su orden en una copia de cliente con la misma versión y módulos.
- Aprueba primero la solución. Marca **Comprobé los pasos en una base de prueba** y
  pulsa **Aprobar recorrido**. Aprobar la respuesta no aprueba el recorrido.
- El cliente verá **Iniciar recorrido guiado** en el chat al recibir esa respuesta.
  Las interacciones se esperan en modo manual, nunca se ejecutan por él.

Los selectores generados son sugerencias, no evidencia de que un control exista.
No publiques un recorrido sin probarlo con los permisos habituales del cliente.
El inicio es `/tu_erp`; no se permiten URLs externas ni comandos JavaScript en pasos.
No se ofrecen recorridos de otra versión de documentación ni soluciones archivadas,
rechazadas o pendientes. Editar la solución o los pasos retira la aprobación del recorrido.
Se vuelve a verificar la aprobación al iniciar y al cargarlo en la base de cliente.

## Pruebas

`tools/test_guided_tour.py` debe ejecutarse con `odoo-bin shell` únicamente en una copia
cuyo nombre comience por `xas_knowledge_test_`. Utiliza respuestas de IA simuladas y
revierte sus registros. Comprueba borradores, revisión independiente, retiro al editar,
interacciones limitadas y rechazo de nombres de recorrido retirados o modificados.
Estas pruebas no reemplazan la revisión visual de selectores de cada recorrido real.

## Ambiente aislado de revisión

En Ajustes → Agente IA → Pruebas de recorridos se configura una base reservada
`xas-tour-preview` y su URL HTTPS. Debe estar marcada internamente como sandbox,
sin tareas programadas activas y con el usuario interno `xas-tour-reviewer`.
El servidor rechaza nombres de bases productivas y destinos externos.

Los botones nativos de Integración/Prueba se reemplazan, sólo para borradores de ayuda,
por **Probar manualmente en base aislada**. Se copia únicamente la definición del
recorrido al sandbox y se entrega un acceso de un solo uso con sesión de 15 minutos.
La prueba no da acceso a bases de clientes, no aprueba el recorrido y no ejecuta pasos
automáticamente. Los recorridos ajenos al asistente mantienen su comportamiento nativo.

La IA recibe un catálogo técnico de menús y campos visibles del sandbox. Para los pasos
de un formulario debe indicar el modelo técnico en la columna **Modelo del formulario**.
Antes de probar y aprobar se comprueba que sus menús existan y que sus campos estén en
la vista y no estén ocultos permanentemente. La existencia y visibilidad dinámica de
todos los selectores debe revisarse igualmente en pantalla con permisos apropiados.
El sandbox vacío valida las funciones instaladas, no configuraciones particulares ni
personalizaciones de cada cliente; revisar esas diferencias sigue siendo responsabilidad
del aprobador. No se publican automáticamente los borradores existentes.

El enlace de prueba guarda el nombre del recorrido en la sesión autorizada del sandbox.
Cuando la pantalla emite `WEB_CLIENT_READY`, el asistente inicia explícitamente la guía
en modo manual. No depende de que el modo desarrollador o el parámetro nativo `tour`
permanezcan en la URL durante la navegación de TU ERP.

La barra fija muestra la instrucción y el progreso incluso cuando el selector no existe.
Anterior/Siguiente sólo cambian la instrucción; no hacen clic, no rellenan campos y no
deshacen operaciones previas. Reiniciar vuelve al primer paso y Salir limpia la guía y
su petición en sesión. Los selectores fallidos se muestran únicamente al revisor del
sandbox; el cliente recibe una explicación sencilla, sin detalles técnicos.
