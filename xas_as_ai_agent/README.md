# Agente IA TU ERP

Instalar en ADMIN_TU_ERP y en las bases cliente. Depende sólo de mail/web para
no instalar los módulos operativos del cliente en la base administradora.
La integración visual requiere xas_tu_erp_base actualizado en los clientes.

En la base administradora: Ajustes > Agente IA, clave de una cuenta gratuita de
Groq y modelo permitido por esa cuenta. Nunca se incluye la clave en el navegador.
La disponibilidad y cuotas gratuitas las determina el proveedor; el módulo no
habilita facturación ni garantiza servicio ilimitado.

En Soporte IA > Referencias del agente, registrar extractos revisados y enlaces
HTTPS de documentación de referencia, foros u otras fuentes, en ese orden de
prioridad. El enlace no se descarga ni verifica su contenido automáticamente;
el consultor debe revisar que corresponda al extracto. El agente utiliza estos
extractos, no busca en Internet en tiempo real ni aprende de datos del cliente.
No presenta respuestas generadas sin referencias. No necesita entrenamiento.

Asignar el grupo Soporte TU ERP a quienes atienden nivel 2 y nivel 3.
Los tickets se crean en xas.tuerp.support.request, dentro de Soportes de la
instancia. El técnico toma el ticket y usa Enviar mensaje en su chatter;
Registrar una nota y los eventos técnicos permanecen internos. El cliente
consulta y responde desde Ayuda > Mis tickets. La identidad se obtiene de la
sesión y nunca de parámetros enviados por el navegador.

La ayuda comienza con la IA y pregunta si resolvió la duda: Sí, No o Necesito
más orientación. Si no, ofrece el ticket humano. El consultor responde mediante
el chatter y puede pulsar Solicitar acceso al cliente.
Nivel 3 exige esta solicitud, orientación previa, plan pagado vigente y
consentimiento explícito del solicitante. La autorización transforma el mismo
ticket, sin crear otro; el técnico es el asignado. El plazo empieza al entrar
efectivamente en la base cliente, usando las reglas existentes.
Utiliza el acceso temporal existente y su temporizador, sin autorizar al crear
un ticket. No reemplaza ni migra autorizaciones anteriores a esta instalación.
Prioridad: gratuito 0, pagado según nivel comercial existente, sin SLA.

La migración de administración conserva los tickets anteriores y traslada sus
mensajes al chatter una sola vez. La limpieza posterior verifica ese traslado
antes de eliminar los modelos anteriores, sus tablas, menús, vistas y acciones.

Pruebas aisladas: tools/test_native_support.py (chatter, aislamiento, prioridad,
consentimiento y temporizador), tools/test_ai_agent_client.py
(comunicación entre bases y compilación de assets). No ejecutar en producción.
La clave real y las condiciones comerciales definitivas requieren configuración.
