# Cuota real y modelos alternativos

Todas las llamadas de chat, investigación, preguntas frecuentes y recorridos
utilizan `_complete_with_limits`. No se modifica la clave ni se habilita
facturación. El modelo principal guardado permanece sin cambios.

## Indicadores

Groq informa `x-ratelimit-limit/remaining/reset-requests` para solicitudes por
día y `x-ratelimit-limit/remaining/reset-tokens` para tokens por minuto.
Se muestran como última lectura fechada, no como saldo en tiempo real. Los
datos ausentes aparecen como «No informado», nunca como cero. Si ya terminó
la ventana de tokens se advierte que la lectura está vencida. Los límites
diarios de tokens no se extrapolan de una ventana por minuto.

El consumo de TU ERP se cuenta desde esta actualización: intentos HTTP,
respuestas recibidas y tokens de entrada/salida reportados por el proveedor.
El día comienza a medianoche de America/Mexico_City. Otros usos de la misma
organización pueden hacer que el saldo de Groq difiera de este registro.
No es un estado de cuenta monetario ni reconstruye consumos anteriores.

Cada intento registra modelo principal, modelo consultado, estado, cuota,
reinicios y tokens en un cursor independiente, incluso si la acción de negocio
se revierte. El historial es de sólo lectura para administradores. No guarda
preguntas, respuestas, mensajes de error del proveedor ni claves. Un hash de
la clave separa las lecturas de credenciales diferentes.

«Actualizar indicadores» lee registros locales sin llamar al proveedor.
«Consultar disponibilidad» envía una prueba breve con aviso de consumo previo;
debe guardarse primero la configuración. No hay sondeos externos automáticos.

## Alternativas

La función está desactivada inicialmente. El administrador debe confirmar
chat/JSON y la cuota gratuita de su cuenta antes de autorizar cada modelo.
No se asignan alternativas automáticamente por aparecer en el catálogo.
Se intenta el principal y como máximo dos alternativas activas, por orden.
Sólo se cambia ante HTTP 429 específico del modelo. No se rotan claves,
cuentas u organizaciones. Errores de permisos, parámetros, conexión y códigos
de cuota global detienen la solicitud. Si el límite es compartido, las
alternativas también pueden agotarse: no se garantiza continuidad.

HTTP 413 se registra como solicitud demasiado extensa, no como desconexión.
Los extractos de referencias se limitan con un presupuesto conservador en bytes,
reservando espacio de salida; no se presenta como conteo exacto de tokens.
Se conserva la pregunta, las instrucciones y los identificadores del JSON.
Ante 413 se permite un único reintento reducido en el mismo modelo, por consulta;
no se cambia de modelo ni se altera la aprobación de las fuentes. Si no es posible
reducir evidencia sin tocar instrucciones, se explica el problema sin reintentar.
El chat muestra Reintentar y Solicitar ayuda ante errores, no la pregunta de resolución.

Los recorridos suspendidos por HTTP 429 quedan en Esperando cuota de IA, con fecha
del proveedor y mensaje en CDMX. El cron de recorridos revisa cada minuto los
pendientes vencidos; no promete ejecución exacta al segundo. Conserva la propuesta
inicial para reintentar sólo su corrección, o la respuesta parcial si falló el formato.
Comprueba la firma de pregunta/solución antes de reutilizar el avance y valida otra
vez los pasos antes de encolarlos al navegador. Cada registro tiene bloqueo de
transacción para evitar ejecuciones concurrentes. Después de seis esperas por
cuota requiere reintento manual. Nunca aprueba ni publica automáticamente.

La IA propone control_id de un catálogo cerrado de navegación, Nuevo y campos;
el servidor resuelve los selectores y modelos. No se ofrecen botones de guardar,
confirmación o pago. Los formatos anteriores sólo se aceptan si sus selectores
pertenecen al mismo catálogo y pasan todas las validaciones existentes.
Una corrección recibe tanto el motivo concreto como los pasos anteriores.
Los fallos definitivos devuelven una notificación y se guardan como failed,
limpiando retry_at y sustituyendo el aviso obsoleto de cuota por la causa real.

## Revisión humana por paso

La propuesta se conserva en `xas.ai.tour.proposal.step`, separada del recorrido
publicado. El listado nativo muestra verde para evidencia visible, rojo para el
paso fallido y gris para pasos sin comprobar. Conserva la evidencia anterior de
pasos sin cambios y nunca inventa que un paso posterior fue comprobado.
La marca humana es independiente: asigna usuario y fecha desde el servidor.
Editar el paso retira su validación, marca la evidencia como pendiente e invalida
la aprobación del recorrido. Modificar la solución retira las validaciones humanas.
El botón Comprobar propuesta revisada en demo no llama a la IA; valida los pasos
y los encola al navegador. Aprobar exige todas las marcas humanas, coincidencia
con el borrador nativo y las condiciones previas de seguridad/aprobación.
Los resultados automáticos y las firmas no se pueden escribir por RPC público.
Para RFC de res.partner se utiliza vat; company_registry es registro mercantil.

Se respeta Retry-After, el reinicio de saldos agotados y las duraciones de
reintento del error, sin conservar su texto. Un 429 sin duración usa una espera
conservadora de 60 segundos. Los modelos en espera no reciben otra prueba.
Al terminar la espera se vuelve a intentar el principal en la siguiente consulta.
El servicio de recorridos comprueba las señales de caché del framework antes
de cada trabajo para aplicar cambios de configuración guardados en Ajustes.

Fuentes oficiales:
- https://console.groq.com/docs/rate-limits
- https://console.groq.com/docs/models

Pruebas: `test_provider_metrics.py` no necesita servidor.
`test_provider_limits.py` requiere un clon `xas_knowledge_test_*`; simula HTTP
y comprueba persistencia tras rollback, privacidad y límites de reintentos.
