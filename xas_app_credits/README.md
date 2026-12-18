# Créditos de aplicaciones TU ERP

## Instalación y catálogo

- Central: instalar `xas_app_credits` y `xas_app_credits_admin` en ADMIN_TU_ERP.
- Clientes: instalar `xas_app_credits` donde existen los componentes SW.
- Las nuevas bases con SW reciben el módulo de créditos automáticamente; el puente de instancias se instala automáticamente cuando también está presente Administración TU ERP.
- Actualizar `xas_sw_cfdi` y `xas_sw_cfdi_client` por los hooks de reserva y la identidad del operador.
- La instalación crea en central una tarifa inicial de **1 crédito por CFDI** y cinco paquetes **sólo de pruebas**: 100/$100, 250/$237.50, 500/$450, 1,000/$850 y 2,500/$2,000 MXN. No publica precios productivos: definir paquetes reales en Administración central / Paquetes de créditos, quitar la marca de pruebas y revisar su precio final antes de vender.
- Los créditos pertenecen a una base y ambiente. No se comparten entre bases ni entre pruebas y producción. Dentro de la base son compartidos entre RFC y aplicaciones. Los timbres siguen vinculados a base + RFC + ambiente.

## Timbrado

Los timbres del paquete tienen prioridad. Cuando no quedan, el uso de créditos requiere autorización explícita del administrador cliente desde **Mis créditos**. La autorización guarda el costo aceptado. Si cambia la tarifa, debe confirmarse de nuevo.

Cada solicitud conserva su fuente de financiación. Una respuesta incierta conserva los créditos reservados; no se interpreta un timeout como rechazo. La conciliación del timbrado consume o devuelve la reserva correspondiente. La liberación de créditos nunca crea un timbre gratuito en el paquete. La emisión exitosa consume la tarifa original y cancelar el CFDI no devuelve ese consumo.

Las transferencias de capacidad SW conservan la intención durable previa al POST. Un fallo de preparación anterior al envío fiscal devuelve créditos; una transferencia remota incierta no se repite automáticamente. Las obligaciones de timbrados financiados con créditos se incluyen en la sincronización de capacidad remota.

## Pagos

Reutiliza la configuración y verificación de vendedor Mercado Pago del servicio SW. El Webhook `/tu-erp/credits/webhook` exige la firma existente y consulta el pago por API. Se cotejan referencia, ID de pago, vendedor, moneda, importe y ambiente antes de acreditar. La redirección del navegador nunca acredita saldo. El cron reconcilia pagos y vuelve a consultar compras aprobadas para detectar devoluciones y disputas; un reembolso bloquea la bolsa para revisión, conservando su historial.

La verificación real con Mercado Pago/SW necesita las credenciales y el ambiente comercial configurados; las pruebas automatizadas usan dobles y prohíben la red externa.

## Integrar otra funcionalidad

1. Registrar una tarifa con identificador estable, por ejemplo `report.export`.
2. Desde código servidor confiable reservar mediante `env['xas.app.credit.use']._reserve(database, environment, action, reference, actor, company)` en la base central. La base y el usuario se obtienen de la sesión, nunca de parámetros del navegador.
3. Si devuelve una reserva **ya consumida**, recuperar el resultado anterior, no repetir la operación externa.
4. Guardar y confirmar la identidad durable y la reserva antes de iniciar una acción externa. Mantener una clave única por intento de negocio; un reintento recupera el resultado del mismo intento.
5. Confirmar el resultado con `use._settle('consume', result_reference)`. Sólo ante fracaso probado, `use._settle('release')`. Una respuesta incierta mantiene la reserva para conciliación.

Crear una tarifa por sí solo no modifica una aplicación: debe integrar estas operaciones y su recuperación idempotente. Los métodos financieros privados no se exponen por RPC.

## Verificación

`tools/test_app_credits_orm.py`: sólo `xas_app_credits_qa`; libro protegido, sobregiros, pagos falsos y duplicados, reembolsos, prioridad de paquetes, consentimiento, timbrado, preparación y timeouts, capacidad y concurrencia entre cursores independientes.

`tools/test_app_credits_client_orm.py`: sólo `xas_app_credits_client_qa` contra central QA; aislamiento, manipulación de tarifa, autorización, historial, ACL y assets.

## Confirmación por operación
El timbrado usa primero los timbres del paquete. Si se requieren créditos, la solicitud devuelve una cotización de diez minutos ligada a base, RFC, ambiente, referencia y tarifa. La factura o complemento solicita confirmación antes del envío. No se utiliza la autorización general histórica. Cada reserva conserva su costo y actor; no hay consumo al consultar o cancelar la confirmación.

Mis créditos presenta paquetes como radios nativos en tarjetas. Los ahorros se calculan respecto al costo por crédito del paquete publicado de menor tamaño, dentro del mismo ambiente. La selección no inicia la compra; requiere continuar con Mercado Pago.

API general de integración: consulte docs/credit_service.md y las Notas de integración de cada tarifa.
