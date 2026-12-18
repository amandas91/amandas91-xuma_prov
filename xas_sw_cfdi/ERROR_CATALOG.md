# Diagnósticos de timbrado

El mensaje del intento muestra el código, **Qué ocurrió**, **Cómo corregirlo**
y **Detalle del servicio**. Este último conserva el texto útil de `messageDetail`
(también `MessageDetail` y `detail`) después de quitar credenciales, XML y bloques
codificados. La explicación también queda en el detalle de **Timbrados y reservas**
y reaparece cuando se consulta un intento pendiente. No depende de Internet.

La instantánea del 30/10/2026 contiene **707 códigos distintos** de las matrices
publicadas por SAT y del catálogo SW. Incluye CFDI 4.0, Carta Porte 3.1, pagos 2.0,
nómina 1.2, comercio exterior 2.0, plataformas, hidrocarburos, consorcios,
combustibles, INE, planes de retiro y errores internos de SW. No implica que
todos esos complementos estén habilitados para emitir en TU ERP.

## Fuentes y actualización

- [Catálogo oficial SW y enlaces a matrices SAT](https://developers.sw.com.mx/knowledge-base/listado-de-codigos-de-errores/).
- [Matriz CFDI 4.0, revisión 25/03/2026](http://omawww.sat.gob.mx/tramitesyservicios/Paginas/documentos/MatrizDeErrores_CFDI_v40_20260325.xls).

`data/error_catalog.json` conserva para cada fuente su URL de descarga, página
de referencia, SHA-256 y número de filas extraídas. Cada código conserva mensaje,
validación y campo oficiales; las instrucciones de uso en Odoo son orientación
redactada por TU ERP. Si un código tiene variantes por proceso, se conservan como
variantes en el catálogo. La vista general usa la definición de CFDI cuando coincide
con una de retenciones. Los estados de folios de cancelación devueltos como éxito
no son excepciones de timbrado ni equivalen a confirmación de cancelación.

Para actualizar: descargar las matrices publicadas, preparar un manifiesto con
`name`, `url`, `source`, `path` y `sha256`; ejecutar
`python tools/build_sw_error_catalog.py /ruta/sources.json` con xlrd/openpyxl.
Revisar el diff y ejecutar `python xas_sw_cfdi/tests/test_common_standalone.py`.
El generador verifica los hashes y no necesita credenciales.

## Corrección y reservas

1. Corregir los campos de origen indicados y guardar el contacto/factura.
2. Volver a generar el CFDI usa los datos actuales cuando el intento anterior
   permite un nuevo envío. No se modifica un XML ya firmado o timbrado.
3. Un error desconocido conserva su código/detalle seguro e instrucciones para
   soporte. No se inventa su significado.
4. El catálogo **no decide liberar reservas**. La lista de rechazos explícitos
   previamente autorizados sigue siendo CFDI40145, CFDI40161, CFDI40179 y el
   rechazo de fecha 401, con HTTP 400, `status=error` y sin resultado en `data`.
   Timeouts, duplicados y otros resultados inciertos requieren conciliación.

Los intentos históricos que sólo guardaron un HTTP genérico no pueden recuperar
un `messageDetail` que nunca se almacenó; no se reenvían sólo para obtenerlo.
No se efectúa un timbrado ni se consumen timbres al interpretar un error.
