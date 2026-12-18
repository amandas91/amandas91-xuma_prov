# Códigos premium

## Rutas

- Administración TU ERP → Configuración → Códigos premium: crear, archivar y configurar.
- Administración TU ERP → Canjes premium: bases, vigencias y comprobaciones diarias.
- Cliente → avatar → Preferencias → Mi acceso premium; también Configuración → Mi acceso premium.

El catálogo central se implementa en `xas_tu_erp_administrator`. La interfaz cliente y el canje vinculado a la base autenticada están en `xas_tu_erp_base`. No se instala la interfaz de cliente en la base administradora.

## Configuración

El código se genera al crear el registro y puede reemplazarse por uno manual. Se normaliza a mayúsculas; admite letras, números, guion y guion bajo (4–64 caracteres). Configura el plan existente, fechas de canje, días de acceso, penalización diaria y máximo total de bases. Cada base sólo puede canjearlo una vez. Archivar impide nuevos canjes sin retirar beneficios ya otorgados. Las condiciones no pueden cambiar después del primer canje; aumenta el máximo o crea otro código.

El usuario consulta las condiciones antes de aceptar y activar. Si cambiaron, debe volver a consultarlas. El plan no genera un cargo ni autoriza una renovación. Sólo se permite aumentar a un nivel superior (xas_level). El plan inicial no bloquea el canje aunque tenga el indicador de renovación por defecto. Una renovación realmente vinculada a Mercado Pago requiere cancelación previa. Si quedan días de otro plan o promoción, un aviso destacado detalla cuántos y hasta cuándo: no se acumulan, guardan ni recuperan al reemplazar el plan. Se exige una confirmación adicional y se recomienda esperar, considerando la fecha límite del código. La consulta queda vinculada al plan y su vencimiento; si cambian, se deben revisar de nuevo las condiciones. Un canje anterior queda sustituido para detener sus penalizaciones.

## Vigencia y penalización

La duración incluye el día de activación: 90 días otorgan la fecha de activación y los 89 días siguientes. El día de activación no se penaliza. Los días se calculan en `America/Mexico_City`.

La tarea se despierta cada cinco minutos y, a partir de las 23:55 CDMX, revisa días calendario completos **anteriores** al actual. Así también cuentan los accesos entre 23:55 y medianoche. Por ello la penalización de un día se ve en la siguiente revisión nocturna. No se basa en una sesión que permanezca abierta: requiere un inicio de sesión registrado de cualquier usuario.

Por cada día sin acceso se descuentan los días configurados, adicionales al tiempo natural, limitados al saldo vigente. Cero desactiva las penalizaciones. Las revisiones son únicas por canje/día; su ejecución repetida no duplica descuentos ni correos. Si no se puede consultar la base, no se descuenta ni se avanza la fecha comprobada. El historial de accesos de más de 29 días requiere revisión manual para no inferir inactividad sobre registros purgados.

Una compra o modificación posterior del plan sustituye la promoción y detiene sus penalizaciones. Al agotarse aplica el vencimiento normal de TU ERP hacia el plan básico. No se cancelan cargos de Mercado Pago desde este flujo.

## Correos

Se encolan al correo de registro central de la base (`xas_email`), no al usuario que canjea. Activación: plan, días, penalización y vencimiento. Penalización: día sin acceso, descuento, saldo y nuevo vencimiento. El SMTP y el proceso habitual de correo deben estar operativos. El encolado se prueba; la entrega al buzón depende del servidor de correo.

## Verificación

`tools/test_premium_access_orm.py` se ejecuta exclusivamente en una copia QA de administración, con los módulos actualizados y procesos cron/correo detenidos. Cambia la identidad copiada a `xas_premium_qa_client` y el correo a `example.invalid`; termina con rollback. Nunca se ejecuta en producción.
