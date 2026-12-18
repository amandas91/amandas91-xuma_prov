# xas_sw_cfdi · TU ERP / SW Sapien

## Separación de módulos · 19.0.2.0.0

La administradora instala `xas_sw_cfdi`: inventario, bolsas, pagos, saldos y
credenciales centrales. No depende de TU ERP Base ni de su dashboard.
Cada cliente instala además `xas_sw_cfdi_client`: CSD local, timbrado, compras
y pruebas. Este segundo módulo se instala automáticamente con TU ERP Base.

## Botones de prueba

- Ajustes → Timbres SW: **Validar mi CSD sin emitir** comprueba localmente
  llave, contraseña, RFC y vigencia. No consulta LCO, no envía datos al PAC y no consume saldo.
- **Test de timbrado en demo**, también disponible en Mis timbres y como
  **Probar SW en demo** en facturas de clientes, abre exclusivamente
  `xas-tour-preview` mediante un token de un uso con caducidad de 15 minutos.
- Se prepara una factura ficticia de 1 MXN, CSD público EKU, datos SAT y aviso
  SIN VALIDEZ FISCAL. Confirmar y después pulsar **Timbrar prueba SW**.
  Abrir la demo no timbra, cobra, copia el CSD real ni cambia el ambiente cliente.
- La demo requiere preparación administrativa previa, usuario revisor,
  inventario y saldo sandbox. No se acredita saldo automáticamente al abrir.
- Las llamadas sandbox desde el cliente fuerzan el token y saldo test centrales,
  aun si la configuración central habitual está en producción.
- SW documenta CSD especiales para sandbox. Validar un CSD real localmente no
  significa que SW vaya a aceptarlo en su ambiente de pruebas.
- `tools/test_sw_demo_ui.py` valida preparación idempotente, firma local y
  bloqueo fuera de la demo, con red bloqueada y rollback al finalizar.

Intermediario de timbrado: cuenta SW central, CSD de cada emisor y saldo independiente por **base + RFC + ambiente**. Empresas con el mismo RFC dentro de una base comparten saldo; otra base no lo comparte. No transfiere timbres a subcuentas SW.

## Operación

Checkout Pro también entrega tokens `APP_USR-` para vendedores de prueba.
La integración confirma el ID vendedor y la etiqueta `test_user` mediante
`GET /users/me`; no determina el ambiente únicamente por ese prefijo.

1. Instalar sólo el núcleo en administración y ambos módulos en clientes. Aprovisionamiento y reparación requieren ambos explícitamente. No se permite desinstalarlos por separado mientras TU ERP permanezca instalado. Se entrega con el servicio deshabilitado, ambiente pruebas y cron de pagos inactivo.
2. En administración configurar `xas_sw_cfdi.central_db`, token SW del ambiente y vendedor MP. Reutiliza `xas_tu_erp_administrator.mp_access_token`, `.mp_public_url` y `.mp_webhook_secret`. No guardar secretos en Git.
3. Configurar Webhook de pagos MP en `https://DOMINIO-ADMIN/tu-erp/sw/webhook`. El controlador del despliegue TU ERP se fija en ADMIN_TU_ERP; para otra topología adaptar el enrutamiento antes de publicar.
4. Registrar compras **ya acreditadas por SW** en Compras a SW. No ejecuta compras al proveedor. Consultar saldo SW sólo guarda una fotografía, nunca modifica inventario.
5. Crear bolsas en MXN con cantidad y precio final cobrable. Las tres bolsas iniciales son ejemplos sólo de pruebas; se pueden editar y archivar. Sin caducidad en esta versión. El precio incluye todo el importe que se cobrará; no genera una factura comercial automáticamente ni calcula impuestos de la venta.
6. En cada cliente habilitar el servicio y seleccionar SW Sapien. Mantener el CSD local de cada emisor y el ambiente correcto. No requiere credenciales SW en el cliente. El administrador del PAC debe tener las autorizaciones/manifiestos aplicables.
7. Mis timbres → elegir bolsa → Mercado Pago. Ni la redirección ni un estado enviado por el navegador acreditan saldo: se consulta el pago en MP y se comprueban referencia, vendedor, importe, moneda, ambiente, no reembolso y unicidad. Si falta inventario al aprobar el pago, queda pagado pendiente de inventario; no se pierde.
8. Activar el cron de conciliación únicamente en administración tras las pruebas integrales. Los Webhooks son idempotentes. Reembolsos/contracargos bloquean el saldo para revisión; no devuelven consumos fiscales automáticamente.

## Timbrado y fallos

El documento firma el XML con su CSD local; sólo envía XML firmado al intermediario. La cuenta central reserva un timbre local y uno de inventario bajo bloqueo. Guarda y confirma la solicitud en un cursor central independiente **antes** de llamar a SW. Al recibir XML con RFC, sello y UUID coincidentes, confirma un solo consumo y conserva el XML para recuperar el resultado tras un rollback del cliente. Usa `stamp`, no `issue`, y no envía la llave privada al PAC.

La identidad del documento usa factura/pago de origen o tipo+serie+folio para independientes. Cambios fiscales de una solicitud previa bloquean el reenvío. Timeout, error remoto o caída del proceso dejan reserva pendiente; nunca reintenta automáticamente un timbrado incierto. En conciliación se puede introducir un UUID obtenido de SW: se recupera el XML y se compara RFC/sello antes de confirmar el consumo. **No hay botón de liberar una reserva sin evidencia de que SW no timbró**. Los rechazos definitivos que no produjeron CFDI necesitan conciliación operativa; no están automatizados en esta primera versión.

El origen debe existir en una transacción ya guardada antes de enviar a SW. En particular, una factura recién creada por POS no se timbra dentro de la misma transacción de creación: se guarda primero y se timbra después. Así no queda un CFDI externo huérfano si Odoo revierte la creación local.

Cancelar usa la cuenta que emitió originalmente el documento y sólo UUID perteneciente a esa base/RFC. No devuelve timbres. Los CFDI emitidos previamente fuera de este intermediario no se importan ni cancelan automáticamente por esta vía.

## Cuentas hijas reales desde la versión 19.0.2.2.0

El token administrador debe tener acceso a la API de distribuidor de SW en cada ambiente. Un token que sólo consulta su propio saldo no basta. Desde 19.0.2.2.3, el correo se toma del registro central en Administración TU ERP → Cuentas e instancias (`xas_email`), no del correo editable de la empresa. Ese correo recibe las notificaciones y se utiliza para generar el usuario con un alias estable de 24 caracteres calculado con SHA256 de base, RFC y ambiente. El proveedor del correo debe aceptar alias `+`; no se presupone su entrega. Las cuentas ya creadas conservan su usuario, incluso si cambia el correo de registro; no se reasignan automáticamente.

La cuenta hija se registra automáticamente al finalizar el asistente de CSD en una base con el intermediario habilitado y registrada como instancia activa en administración. Las bases nuevas sin RFC válido todavía no pueden registrarse en SW. Para bases ya configuradas, abrir Mis timbres o solicitar un timbrado completa el alta pendiente. Las cuentas nuevas se crean con cero timbres y sin saldo ilimitado. El nombre proviene de la empresa autorizada y el correo de notificaciones, del registro central de la base; la llave privada del CSD permanece en su base.

La identidad y contraseña aleatoria se confirman en la base central antes del POST de alta. Un reintento consulta el mismo correo y RFC para recuperar la cuenta creada, sin generar otra identidad ni cambiar contraseñas de cuentas existentes. Contraseña y token se almacenan cifrados y no se devuelven al cliente. El parámetro `xas_sw_cfdi.child_encryption_key` debe preservarse junto con los respaldos de administración; cambiarlo impide descifrar las cuentas registradas. Los tokens de hija se reutilizan hasta su próxima expiración y nunca se sustituye un error por el token padre.

Antes de timbrar se comprueba saldo local, bloqueo y saldo remoto de la hija. Si hace falta, se transfiere un timbre desde el distribuidor con referencia única. La intención del abono se guarda antes de enviar. Ante un timeout, no se repite el abono si no hay evidencia de saldo remoto: administración debe revisar SW y, sólo si no se realizó, confirmar el reintento desde Cuentas hijas SW. Esta transferencia no acredita compras nuevas ni altera el saldo comercial local. El consumo local se confirma únicamente con el XML timbrado verificado.

Los documentos nuevos guardan la cuenta hija utilizada; cancelación y recuperación usan esa cuenta y su ambiente original. Los registros históricos sin cuenta hija conservan su relación con la cuenta padre y no se reasignan automáticamente.

Prueba ORM reproducible: `tests/child_accounts_orm.py` se ejecuta como entrada de `odoo-bin shell` sobre una base dedicada cuyo nombre comience con `CODEX_TEST_SW_CHILD`. El script reinicia únicamente las tablas de pruebas de esa base y simula toda la API SW. Comprueba alta, respuesta perdida, aislamiento de ambientes, cifrado, caché, abono sin duplicar, timbrado con token hijo, consumo único y compatibilidad histórica. No sustituye la prueba real de sandbox con permisos de distribuidor.

Referencias oficiales:
- https://developers.sw.com.mx/knowledge-base/api-usuarios-v2/
- https://developers.sw.com.mx/knowledge-base/api-balance-gestion-de-timbres/
- https://developers.sw.com.mx/knowledge-base/autenticacion-v2/

## Seguridad y límites

- Métodos entre bases privados y ejecutados en el mismo servidor PostgreSQL/Odoo; no hay endpoint público para elegir base, RFC o saldo. Verifica instancia activa registrada en administración.
- Modelos de saldo/solicitud/compra MP/libro rechazan CRUD directo, incluso mediante RPC. Los movimientos se generan exclusivamente por operaciones privadas.
- Inventario serializado por ambiente, claves únicas para pago/solicitud/movimiento/UUID, reservas persistentes, separación pruebas/producción.
- Credenciales protegidas por grupos administrativos nativos de Odoo; no se replica el token ni el CSD privado a otras bases. Los administradores de servidor/base siguen siendo actores de confianza.
- Bloqueo comercial por reembolso requiere procedimiento administrativo de resolución antes de habilitar nuevamente; esta versión no lo resuelve automáticamente.
- Sólo el complemento cliente depende de `xas_tu_erp_base`. La migración desde la versión monolítica transfiere los identificadores de vistas y campos antes de retirar la interfaz cliente de administración; requiere respaldo y prueba en clon.
- No sustituye la contratación SW, la firma de manifiestos, la configuración de Mercado Pago, ni la validación fiscal con el contador.

## Pruebas

`python3 xas_sw_cfdi/tests/test_common_standalone.py` comprueba RFC, pagos, firmas y destinos de checkout sin Odoo.

`tools/test_sw_cfdi_isolated.py` se ejecuta con Odoo shell sólo en bases `xas_sw_test_*`. Usa PAC y MP simulados, confirma commits reales únicamente en la base desechable y bloquea solicitudes externas en el timbrado simulado. No usar en producción.

Antes de habilitar comercialmente: instalación en clon central y cliente, concurrencia, rollback de documento, compra sandbox completa, reembolso, reconciliación real SW, CSD de pruebas, timbrado y cancelación de prueba, y revisión de permisos. No se consideran verificadas las operaciones externas sólo por aprobar pruebas simuladas.

### Verificación realizada · 22 de octubre de 2026

- Instalación completa en una base Odoo 19 vacía con las dependencias de TU ERP; actualización del módulo también comprobada. No se copiaron bases de clientes.
- Instalación automática comprobada instalando únicamente xas_tu_erp_base en otra base vacía; también se comprobaron los bloqueos de desinstalación normal e inmediata de SW mientras TU ERP sigue instalado.
- Cuatro pruebas locales de RFC, importes, firma HMAC y destinos HTTPS del checkout.
- Regresión con PostgreSQL y commits reales en base desechable: compra SW registrada una sola vez; separación base/RFC; pago incorrecto sin crédito; pago repetido sin doble crédito; un consumo por UUID; confirmación repetida idempotente; cancelación sin devolución; dos llamadas concurrentes con un solo envío; timeout sin reenvío; recuperación del XML tras timeout; bloqueo por reembolso; consulta desde el cliente y saldo compartido por dos empresas del mismo RFC.
- PAC y Mercado Pago simulados, con red externa bloqueada. No se usaron las credenciales compartidas, no se instalaron cambios en bases productivas y la base de pruebas se eliminó al finalizar.
- Pendiente antes de producción: prueba extremo a extremo con SW y Mercado Pago sandbox, certificados válidos, Webhook público y revisión de migración de CFDI emitidos previamente con otro servicio.

Para bases cliente existentes, distribuir primero el código y actualizar el catálogo y el conjunto de módulos en una ventana con respaldos. Confirmar expresamente `xas_sw_cfdi` instalado en cada base; `auto_install` no modifica bases que no se hayan actualizado. La instalación obligatoria no activa las credenciales ni cambia el ambiente productivo.

Documentación consultada:
- https://developers.sw.com.mx/knowledge-base/funcionamiento-cuentas-hijo-administrador-de-timbres/
- https://developers.sw.com.mx/knowledge-base/api-balance-gestion-de-timbres/
- https://www.mercadopago.com.mx/developers/es/docs/checkout-pro-preferences/additional-content/notifications/webhooks

## Reabrir el asistente y cambiar de RFC

En una base cliente, un administrador puede entrar a Preferencias → Configuración de timbrado → Abrir asistente de timbrado. Se cargan los datos y CSD del RFC actual de la empresa, sin tomar certificados de otro emisor histórico. Al finalizar, el asistente valida el certificado y actualiza los valores; comprueba la identidad base + RFC + ambiente, recupera la cuenta existente o crea una nueva y muestra los timbres disponibles, reservados y consumidos. Cambiar de RFC no transfiere ni elimina saldo de otros RFC. El saldo existente se conserva y vuelve a recuperarse al configurar nuevamente el RFC correspondiente.

### Entrega de bolsas a SW
Al acreditar un pago verificado, la orden queda pendiente de entrega. Después del commit se abona la cantidad completa a la cuenta hija de su base, RFC y ambiente. El cron recupera pendientes cada minuto. La entrega no vuelve a acreditar el saldo local.

Una interrupción después de guardar la intención de envío queda como «Requiere conciliación: no reenviar». Se debe revisar la referencia en SW antes de cualquier ajuste; no se repite automáticamente ni se fondea otro timbre mientras exista incertidumbre.

Las compras históricas no se entregan masivamente al actualizar. Conservan su esquema anterior de fondeo bajo demanda; cualquier migración requiere revisar cada compra para evitar abonos duplicados.

### Resolver reservas por rechazo
Administración central → Timbrados y reservas → Resolver reserva. Si SW sí generó un UUID, selecciona recuperar y verificar; sólo un XML coincidente confirma consumo. Si existe un rechazo explícito sin timbrado, selecciona confirmar rechazo y liberar, captura evidencia y confirma la revisión humana. Un timeout o la ausencia en una búsqueda no bastan.
La liberación devuelve sólo la reserva local, conserva el intento, error, evidencia, usuario, fecha y movimiento; no transfiere saldo remoto ni reenvía XML. Corrige los datos fiscales antes del nuevo intento. Los documentos timbrados y envíos todavía en curso no se pueden liberar por este mecanismo.

### Reintentar desde Generar CFDI
El botón revisa el intento vigente antes de comparar contenido. Si ya está timbrado y el contenido coincide, devuelve UUID y XML existentes; si cambió, informa el UUID sin emitir otro. Un rechazo explícito HTTP 400 CFDI40145 permite liberar la reserva automáticamente, conservando evidencia. Si el contenido cambió se permite el nuevo envío; si no cambió se solicita corregirlo sin repetirlo. Los timeouts, envíos en curso y demás respuestas inciertas no se cancelan por suposición: requieren conciliación. No se cancela fiscalmente ningún CFDI ni se corrigen datos fiscales automáticamente.

La liberación automática también cubre CFDI40161 (uso CFDI incompatible con régimen o tipo de receptor). No elige usos ni cambia regímenes automáticamente; los demás errores conservan el diagnóstico visible y la reserva hasta conciliación.

También se resuelve automáticamente el rechazo explícito CFDI40179 (tasa/cuota de traslado fuera del catálogo). Se libera la reserva y se permite el contenido corregido; no se cambia el impuesto del contribuyente ni se reenvían resultados inciertos.

## Disponibilidad central sincronizada con SW (19.0.2.4.0)

La cuenta central de SW es la autoridad para nuevas bolsas. Ya no es necesario
registrar manualmente una compra para habilitar la venta: se consulta SW al abrir
Mis timbres, antes de generar el checkout y acreditar un pago, y al abrir o recargar
el tablero. Un cron actualiza los ambientes configurados cada minuto; no hay push
ni garantía de actualización continua de una pantalla que permanece abierta.

La capacidad de venta es `max(0, saldo central SW - derechos locales pendientes
de respaldo remoto)`. Se consulta primero el saldo de las hijas y después el de
la central. Los timbres que ya están en las hijas no se restan otra vez del saldo
central. Una entrega incierta se aparta conservadoramente hasta conciliarla.
Si SW falla o no devuelve identidad, ambiente y contadores válidos, no se autoriza
la compra con un saldo anterior. Una modificación externa posterior a la consulta
puede cambiar la disponibilidad; la entrega vuelve a verificarla antes de abonar.

La sincronización guarda fecha, saldo remoto, compromisos y capacidad vendible.
`Conciliación de capacidad SW` ajusta el respaldo técnico del libro sin inventar
compras, costos ni referencias de adquisición, y sin cambiar saldos de clientes,
reservas ni consumos. Compras a SW conserva su función documental; registrar una
compra después de sincronizar no duplica la capacidad. Pruebas y producción se
consultan con su token y stock separados.

Fuente: [API Balance V2 de SW](https://developers.sw.com.mx/knowledge-base/api-balance-v2-stamp-management/).

### Acreditación y reposición

Mis timbres consulta el estado cada 60 segundos y mantiene el seguimiento al cerrar
su ventana mientras siga abierta la sesión de TU ERP. Muestra pagos pendientes,
compras acreditadas aún sin habilitar y los contadores actualizados; avisa si aumenta
el saldo disponible. No confirma pagos a partir del retorno del navegador, no vuelve
a cobrar y no reenvía abonos inciertos. La demora puede superar un minuto.

En administración: **Ajustes → Timbres SW → Cuenta central SW → Reposición de
inventario** permite configurar umbrales independientes para pruebas y producción.
Cero significa sin umbral configurado. No se impone una cantidad comercial ni se
compran timbres automáticamente. **Timbres SW → Inventario central** muestra el
umbral y el estado «Reponer timbres» cuando la capacidad para nuevas bolsas es menor
o igual al umbral; el tablero también muestra el aviso. El cron consulta SW cada
minuto; revisa siempre la fecha de la última consulta.

Antes de abrir Mercado Pago se comprueba la capacidad remota menos los derechos
pendientes de respaldo. Si la bolsa la supera, se indica contactar a ventas y no se
inicia el cobro. Si el saldo cambia después del checkout, el pago conserva su estado
pendiente de inventario hasta poder acreditar: no se descarta el pago ni se fabrica saldo.

El retorno de Mercado Pago muestra una pantalla de sincronización. Consulta cada
5 segundos únicamente el estado de la referencia opaca de compra (sin exponer
saldo, RFC ni datos de pago). Sólo da éxito cuando la compra está acreditada y la
entrega remota está confirmada. Intenta cerrar la pestaña y notifica a la ventana
cliente, que vuelve a consultar su saldo autenticado. Si el navegador impide el
cierre o pierde el opener, se muestra un enlace de regreso y continúa el refresco
de Mis timbres cada minuto. Tras diez minutos deja de consultar desde el retorno;
la conciliación del servidor continúa. No reenvía abonos ni acredita usando la URL.
