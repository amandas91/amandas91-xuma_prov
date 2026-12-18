"""Genera el manual editable de operación y configuración sin incluir credenciales."""
from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

OUTPUT = Path('/Users/giovanyvillarrealsoto/odoo19/entregables/2026-10-22/Manual_SW_modulos_separados_2026-10-26.docx')
doc = Document()
section = doc.sections[0]
section.page_width, section.page_height = Inches(8.5), Inches(11)
section.top_margin = section.bottom_margin = Inches(.72)
section.left_margin = section.right_margin = Inches(.78)
section.footer_distance = Inches(.32)
styles = doc.styles
for border in list(styles.element.iter(qn('w:pBdr'))):
    border.getparent().remove(border)
for name in ('Normal', 'Title', 'Subtitle', 'Heading 1', 'Heading 2', 'List Bullet', 'List Number'):
    style = styles[name]
    style.font.name = 'Arial'
    style.font.color.rgb = RGBColor(0, 0, 0)
    style.paragraph_format.space_after = Pt(7)
styles['Normal'].font.size = Pt(11)
styles['Normal'].paragraph_format.line_spacing = 1.12
styles['Title'].font.size = Pt(25)
styles['Title'].paragraph_format.space_after = Pt(12)
styles['Subtitle'].font.size = Pt(12)
styles['Heading 1'].font.size = Pt(18)
styles['Heading 1'].paragraph_format.space_after = Pt(12)
styles['Heading 2'].font.size = Pt(12)
styles['Heading 2'].paragraph_format.space_before = Pt(11)
for name in ('Title', 'Subtitle', 'Heading 1', 'Heading 2'):
    styles[name].paragraph_format.keep_with_next = True
footer = section.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
run = footer.add_run('TU ERP  |  Timbres SW  |  ')
run.font.size = Pt(9)
field = OxmlElement('w:fldSimple')
field.set(qn('w:instr'), 'PAGE')
footer._p.append(field)
doc.core_properties.title = 'Manual de uso y configuración de timbres SW en TU ERP'
doc.core_properties.author = 'Analytica Space'
doc.core_properties.subject = 'Operación de bolsas y configuración del intermediario xas_sw_cfdi'


def p(text, style=None):
    return doc.add_paragraph(text, style)


def page(title):
    doc.add_page_break()
    doc.add_heading(title, 1)


def steps(items):
    for index, text in enumerate(items, 1):
        p('%s. %s' % (index, text))


def bullets(items):
    for text in items:
        p(text, 'List Bullet')


def table(headers, rows, widths):
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for column, width in zip(t.columns, widths):
        column.width = Inches(width)
    for cell, text in zip(t.rows[0].cells, headers):
        cell.text = text
    for values in rows:
        for cell, text in zip(t.add_row().cells, values):
            cell.text = str(text)
    for row_index, row in enumerate(t.rows):
        trpr = row._tr.get_or_add_trPr()
        prevent_split = OxmlElement('w:cantSplit')
        trpr.append(prevent_split)
        if row_index == 0:
            repeat = OxmlElement('w:tblHeader')
            trpr.append(repeat)
        for column, cell in enumerate(row.cells):
            cell.width = Inches(widths[column])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            props = cell._tc.get_or_add_tcPr()
            borders = OxmlElement('w:tcBorders')
            for edge in ('top', 'left', 'bottom', 'right'):
                border = OxmlElement('w:' + edge)
                for key, value in {'val': 'single', 'sz': '5', 'color': 'D9D9D9'}.items():
                    border.set(qn('w:' + key), value)
                borders.append(border)
            props.append(borders)
            margins = OxmlElement('w:tcMar')
            for edge in ('top', 'left', 'bottom', 'right'):
                margin = OxmlElement('w:' + edge)
                margin.set(qn('w:w'), '100')
                margin.set(qn('w:type'), 'dxa')
                margins.append(margin)
            props.append(margins)
            shading = OxmlElement('w:shd')
            shading.set(qn('w:fill'), '20384D' if row_index == 0 else ('F1F5F8' if row_index % 2 else 'FFFFFF'))
            props.append(shading)
            for para in cell.paragraphs:
                para.paragraph_format.space_after = Pt(3)
                para.paragraph_format.line_spacing = 1.05
                if headers[column] in ('Cantidad', 'Bolsa central SW', 'Saldo cliente A'):
                    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                elif headers[column] == 'Precio final MXN':
                    para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                for r in para.runs:
                    r.font.size = Pt(10.5)
                    if row_index == 0:
                        r.bold = True
                        r.font.color.rgb = RGBColor(255, 255, 255)
    p('')
    return t


doc.add_heading('Manual de timbres SW en TU ERP', 0)
p('Configuración de administración y bases cliente', 'Subtitle')
p('Analytica Space  |  Odoo 19  |  Administración 19.0.2.0.0 y Cliente 19.0.1.0.0  |  26 de octubre de 2026')
p('Este manual explica cómo administrar las compras a SW, vender bolsas de timbres mediante Mercado Pago y operar el timbrado desde las bases cliente. Está dirigido al administrador de TU ERP, a soporte y a los usuarios responsables de facturación.')
p('La base administradora instala xas_sw_cfdi para gestionar timbres; no necesita TU ERP Base ni dashboard. Las bases cliente instalan además xas_sw_cfdi_client, que integra sus certificados y facturas. Instalar los módulos no autoriza timbrados productivos: primero se configura y prueba cada ambiente.')
doc.add_heading('Reglas del saldo', 2)
bullets(['Cada saldo pertenece a una combinación base y RFC. Otra base o un RFC diferente tienen un saldo independiente.',
    'Dos empresas de la misma base con el mismo RFC comparten el saldo. Cada consumo conserva la empresa y el UUID.',
    'El CFDI usa el RFC y el CSD del cliente. La cuenta SW de Analytica aporta los timbres.',
    'Cancelar un CFDI no devuelve el timbre. Un resultado incierto conserva la reserva hasta conciliar.'])
doc.add_heading('Ejemplo de movimientos', 2)
table(['Operación', 'Bolsa central SW', 'Saldo cliente A'], [
    ('Analytica recibe 100 000 timbres', '100 000', '0'),
    ('Cliente A paga 10 000 timbres', '100 000', '10 000'),
    ('Cliente A timbra un CFDI', '99 999', '9 999'),
    ('Se cancela ese CFDI', '99 999', '9 999')], [3.65, 1.65, 1.55])
p('La venta al cliente es una asignación interna de TU ERP. No transfiere timbres a una subcuenta SW ni reduce el saldo remoto por sí sola.')

page('1 Instalación obligatoria en las bases cliente')
p('Responsable: administrador técnico. El código debe estar disponible en el addons_path de todos los procesos que atienden la base administradora y las bases cliente.')
doc.add_heading('Bases nuevas', 2)
steps(['Publicar xas_sw_cfdi y xas_sw_cfdi_client junto con TU ERP y reiniciar los procesos dentro de la ventana autorizada.',
    'En administración instalar sólo xas_sw_cfdi. En clientes, el aprovisionamiento instala TU ERP Base y ambos componentes SW; el módulo cliente también se instala automáticamente con TU ERP Base.',
    'La reparación de un aprovisionamiento incompleto exige ambos componentes SW.',
    'Verificar en cada cliente los dos componentes instalados. En ADMIN_TU_ERP el módulo cliente, TU ERP Base y dashboard deben permanecer desinstalados.'])
doc.add_heading('Bases existentes', 2)
steps(['Enumerar las bases cliente administradas y obtener respaldo verificable de cada una antes de intervenir.',
    'Actualizar el catálogo e instalar ambos componentes SW en clientes. En administración conservar únicamente el componente central. La instalación automática no modifica por sí sola una base que no se haya actualizado.',
    'Actualizar la administradora y el proceso de aprovisionamiento para que las altas posteriores también lo incluyan.',
    'Confirmar por base el estado Instalado y revisar salud de servicios, permisos y acceso a Mis timbres.'])
p('En las bases cliente se bloquea la desinstalación individual de los componentes SW mientras TU ERP Base permanezca instalado. Esto no impide deshabilitar temporalmente la integración desde Ajustes.')
doc.add_heading('Instalado y habilitado son estados distintos', 2)
p('La integración cliente se entrega deshabilitada y la conciliación programada de pagos permanece inactiva. Instalar no carga credenciales ni timbra. El componente central no depende de TU ERP Base ni del dashboard; administración conserva la interfaz nativa de Odoo.')

page('2 Configuración de la cuenta central SW')
p('Responsable: administrador de ADMIN_TU_ERP. Las bases cliente no deben recibir el token central de SW.')
steps(['Entrar a Ajustes y abrir Timbres SW. Guardar la Base administradora de timbres como ADMIN_TU_ERP en la topología actual.',
    'Elegir Pruebas en Ambiente SW. Cargar el token administrador SW de pruebas en su campo; reservar el campo productivo para una activación posterior autorizada.',
    'Guardar la configuración antes de consultar el saldo o realizar compras de prueba.'])
table(['Campo', 'Configuración'], [
    ('Base administradora de timbres', 'ADMIN_TU_ERP en todas las bases de este despliegue.'),
    ('Ambiente SW', 'Pruebas inicialmente. Mantiene separados inventario, saldos y solicitudes.'),
    ('Token administrador SW de pruebas', 'Token de la cuenta SW de Analytica en el portal de pruebas.'),
    ('Token administrador SW productivo', 'Token productivo. No utilizar durante la validación inicial.'),
    ('Consultar saldo SW', 'Guarda una lectura del saldo remoto y su fecha. No acredita inventario local.')], [2.55, 4.30])
doc.add_heading('Comprobaciones de la cuenta', 2)
bullets(['Confirmar con SW que las credenciales corresponden a la cuenta central contratada y al ambiente seleccionado.',
    'Obtener el token por los medios autorizados de SW. Las cuentas de pruebas y producción son independientes.',
    'Mantener las autorizaciones y manifiestos de los emisores que corresponda gestionar con SW.',
    'No copiar el token a conversaciones, manuales, registros de errores ni archivos del repositorio.'])
p('La aplicación envía XML ya firmado con el CSD del emisor mediante stamp. No envía la llave privada del cliente a la cuenta administradora de TU ERP ni al PAC en ese flujo.')
p('La consulta de saldo SW es una fotografía. Los consumos efectuados por otras aplicaciones de la misma cuenta pueden producir diferencias; deben conciliarse antes de vender inventario que no esté disponible.')

page('3 Configuración de Mercado Pago')
p('Responsable: administrador de ADMIN_TU_ERP. Las compras de bolsas utilizan exclusivamente Mercado Pago, sin acreditación manual por transferencia.')
steps(['En Ajustes de Administración TU ERP completar las credenciales de Mercado Pago y guardar.',
    'En Ajustes de Timbres SW capturar el ID vendedor Mercado Pago. Debe coincidir con collector_id de la cuenta que recibirá los pagos.',
    'Para pruebas usar el ambiente SW Pruebas y las credenciales del vendedor de prueba de Mercado Pago. Checkout Pro también utiliza APP_USR: el módulo verifica identidad y ambiente del vendedor mediante la API, sin decidirlo sólo por el prefijo.'])
table(['Campo', 'Uso en las bolsas'], [
    ('Access Token', 'Autentica las consultas y la creación del checkout en Mercado Pago.'),
    ('URL pública HTTPS', 'Origen público de administración para notificaciones y retorno del comprador.'),
    ('Firma secreta de Webhooks', 'Permite comprobar que la notificación fue firmada por Mercado Pago.'),
    ('ID vendedor Mercado Pago', 'Comprueba que el pago pertenece al vendedor configurado.')], [2.55, 4.30])
doc.add_heading('Notificaciones de pago', 2)
p('Configurar en Mercado Pago la notificación de pagos para esta dirección del despliegue actual:')
p('https://tuerp.analyticaspace.online/tu-erp/sw/webhook')
p('El controlador consulta ADMIN_TU_ERP de forma fija. Si cambia el nombre de esa base o la topología, soporte debe adaptar el enrutamiento; cambiar sólo un parámetro no adapta el Webhook.')
p('La notificación debe conservar data.id, x-signature y x-request-id. El servidor verifica la firma y consulta el pago en la API; no confía en el estado mostrado por el navegador.')
doc.add_heading('Conciliación programada', 2)
p('Después de comprobar el Webhook en sandbox, activar únicamente en administración la acción planificada TU ERP SW: conciliar compras de bolsas. Se ejecuta cada diez minutos y procesa un lote acotado. En clientes debe permanecer inactiva.')
p('El indicador general Usar Checkout de prueba del módulo administrador no sustituye Ambiente SW para este flujo: las bolsas determinan el modo esperado a partir del ambiente central SW.')

page('4 Inventario central y catálogo de bolsas')
doc.add_heading('Registrar una compra recibida de SW', 2)
steps(['Adquirir los timbres por el procedimiento comercial de SW y confirmar que la cuenta central ya los recibió.',
    'Abrir Timbres SW · Administración, Administración central, Compras a SW. Crear una compra con referencia SW, ambiente, cantidad recibida, costo y moneda.',
    'Guardar y pulsar Registrar timbres recibidos. Confirmar únicamente si SW ya acreditó esa compra.',
    'Revisar Inventario central. La referencia no puede repetirse en el mismo ambiente; una compra registrada no se modifica ni elimina.'])
p('Registrar la compra actualiza el inventario local, no compra timbres al proveedor ni modifica su saldo remoto. No hay una carga inicial gratuita de inventario.')
doc.add_heading('Crear y modificar bolsas', 2)
p('Abrir Administración central, Bolsas de timbres. Capturar nombre, cantidad positiva, precio final en MXN y disponibilidad. Se pueden agregar y editar bolsas; para retirarlas del catálogo se archivan, conservando las compras históricas.')
table(['Ejemplo inicial', 'Cantidad', 'Precio final MXN'], [
    ('Inicio', '100', '$1 000.00'), ('Negocio', '1 000', '$7 500.00'),
    ('Volumen', '10 000', '$50 000.00')], [3.15, 1.45, 2.25])
p('Son precios de demostración configurables, no una cotización. Las bolsas iniciales tienen Ejemplo: sólo pruebas y no se ofrecen en producción hasta que administración prepare el catálogo comercial.')
doc.add_heading('Reglas comerciales', 2)
bullets(['El precio es el total que se enviará a Mercado Pago. Definirlo con el tratamiento fiscal que corresponda.',
    'La versión actual no genera automáticamente la factura de venta de la bolsa ni calcula sus impuestos.',
    'No hay caducidad configurada para las bolsas en esta versión. Las compras conservan la cantidad y el precio pactados aunque el plan cambie después.',
    'Si el inventario libre no alcanza, no se ofrece una nueva compra. Un pago aprobado que se quede sin inventario disponible permanece pendiente de acreditación.'])

page('5 Configuración de la base cliente y del emisor')
p('Responsables: administrador de la base cliente y encargado de facturación. La instancia debe estar registrada y activa en Administración TU ERP.')
steps(['Comprobar que xas_sw_cfdi y xas_sw_cfdi_client estén instalados. En Ajustes, Timbres SW, revisar Base administradora y activar Habilitar en esta base sólo cuando administración confirme que el servicio está preparado.',
    'Seleccionar la empresa correcta. Capturar su RFC sin prefijo de país y mantenerlo consistente con el RFC del emisor CFDI. No se admite un RFC genérico como emisor.',
    'Abrir el asistente existente Configurar timbrado CFDI. Con el intermediario habilitado se selecciona SW Sapien y no se solicitan credenciales del PAC al cliente.',
    'Elegir el ambiente del servicio de la empresa. Las solicitudes sandbox utilizan el token y saldo de pruebas, aunque administración opere habitualmente en producción. Las solicitudes productivas requieren habilitación y token productivo.'])
doc.add_heading('Completar el asistente de cinco pasos', 2)
bullets(['Preparación: reunir los datos fiscales y el CSD de la empresa.',
    'Servicio: comprobar SW Sapien y el ambiente de pruebas o producción autorizado.',
    'Datos fiscales: capturar razón social, RFC, código postal y régimen fiscal.',
    'CSD: cargar los archivos .cer y .key e introducir la contraseña de la llave privada.',
    'Revisión: verificar los datos y pulsar Validar y activar. La carga del CSD no equivale a comprobar un timbrado real con SW.'])
p('Para este flujo se utiliza el Certificado de Sello Digital, no se sustituye por la e.firma. El certificado debe pertenecer al RFC del emisor y cumplir las validaciones existentes del módulo de CFDI.')
doc.add_heading('Varias empresas y varios RFC', 2)
p('Registrar otra empresa con el mismo RFC dentro de esta base no crea otra bolsa: usa el saldo compartido de base y RFC. Un RFC diferente tiene saldo independiente. El mismo RFC en otra base también tiene saldo independiente.')
p('No cargar el token administrador SW en las bases cliente. Cada emisor conserva su propio CSD y los comprobantes siguen emitidos a su nombre, no con el RFC de Analytica.')

page('6 Comprar una bolsa y timbrar')
doc.add_heading('Compra desde la base cliente', 2)
steps(['Abrir Timbres TU ERP, Mis timbres; también está disponible Mis timbres TU ERP dentro de Facturación.',
    'Seleccionar la empresa y revisar el RFC, el ambiente y los timbres disponibles, reservados y consumidos.',
    'Elegir una bolsa y pulsar Comprar con Mercado Pago. Se abre el checkout de Mercado Pago en otra pestaña.',
    'Completar el pago. Regresar a TU ERP y abrir nuevamente Mis timbres para consultar el saldo actualizado.'])
p('Cerrar el checkout o ver una pantalla de éxito no acredita por sí mismo los timbres. El servidor sólo acredita un pago aprobado que coincida en referencia, vendedor, moneda, importe y ambiente, y que no presente devolución.')
doc.add_heading('Timbrado de la factura', 2)
steps(['Guardar primero la factura o el documento de origen. En POS se debe terminar de guardar la factura antes de solicitar el timbrado.',
    'Completar las validaciones fiscales habituales y usar la acción existente Generar CFDI.',
    'El módulo firma con el CSD local y reserva un timbre. Si SW devuelve un XML verificable, confirma el UUID y el consumo de un timbre en ambos controles.',
    'Revisar el CFDI generado y consultar Mis timbres o el historial central. No emitir otro documento para resolver un mensaje incierto de conexión.'])
doc.add_heading('Reintentos y cancelación', 2)
p('Si la respuesta se perdió pero el timbrado quedó confirmado, un reintento del mismo documento puede recuperar el resultado almacenado sin volver a cobrar. Si hay una solicitud pendiente o cambió el contenido fiscal, el envío se bloquea hasta revisar la operación.')
p('Cancelar utiliza la funcionalidad existente y sólo opera por esta vía sobre UUID registrados para la base y RFC. La cancelación no devuelve el timbre. Los CFDI timbrados previamente fuera del intermediario necesitan revisión antes de migrar su gestión.')

page('7 Estados de pagos y timbrados')
p('Administración consulta Compras de clientes para revisar los pagos y Timbrados y reservas para revisar las solicitudes a SW. Los movimientos no se editan directamente.')
table(['Estado del pago', 'Qué significa y qué hacer'], [
    ('Pendiente de pago', 'No hay acreditación verificada. Consultar pago en MP si el cliente reporta haber pagado.'),
    ('Pagado: falta inventario', 'MP confirmó el pago, pero aún no se han acreditado los timbres. Revisar inventario y bloqueo del saldo.'),
    ('Timbres acreditados', 'La cantidad de la compra fue abonada una sola vez.'),
    ('Reembolso o disputa: revisar', 'Se detectó devolución o contracargo de un pago previamente acreditado o pendiente de inventario. El saldo queda bloqueado.')], [2.40, 4.45])
table(['Estado del timbrado', 'Qué significa y qué hacer'], [
    ('Enviado: pendiente de confirmación', 'La reserva es durable y la operación se envió o está por enviarse. No forzar un nuevo envío.'),
    ('Requiere conciliación SW', 'No se obtuvo un resultado verificable. Buscar la operación en SW y conservar la reserva.'),
    ('Timbrado', 'El XML y el UUID quedaron confirmados; se registró un solo consumo.')], [2.40, 4.45])
doc.add_heading('Interpretar el saldo', 2)
p('Disponibles son los timbres que el cliente puede reservar. Reservados son operaciones todavía no confirmadas. Consumidos son timbrados confirmados. No se debe sumar una reserva a los disponibles para permitir otra venta o timbrado.')
p('En Movimientos se consulta la fecha, el saldo base y RFC, el tipo de movimiento, la cantidad, los saldos posteriores, la empresa, la referencia y el UUID cuando existe. Es el registro de trazabilidad para atender aclaraciones.')

page('8 Conciliación y atención de incidencias')
doc.add_heading('El cliente pagó y no ve timbres', 2)
steps(['Buscar su compra en Administración central, Compras de clientes, utilizando la referencia y el pago MP.',
    'Pulsar Consultar pago en MP. No acreditar por capturas de pantalla ni cambiando el saldo manualmente.',
    'Si aparece falta de inventario, registrar únicamente timbres realmente recibidos de SW y volver a conciliar. Si el saldo está bloqueado, escalar la revisión comercial.',
    'Comprobar Webhook y conciliación programada si el problema afecta a varias compras.'])
doc.add_heading('Se perdió la respuesta de SW', 2)
steps(['Buscar la solicitud en Timbrados y reservas. Identificar base, RFC, documento de origen y empresa.',
    'Consultar la operación en el portal SW del mismo ambiente. Obtener el UUID si el comprobante sí fue timbrado.',
    'Abrir Conciliar solicitud SW, seleccionar la solicitud pendiente e introducir el UUID confirmado.',
    'Pulsar Recuperar y verificar en SW. El módulo compara el RFC y el sello antes de confirmar el consumo y almacenar el XML.'])
p('Si SW no tiene un CFDI o el UUID no puede verificarse, la reserva se conserva. Esta versión no tiene una liberación manual sin evidencia ni automatiza la resolución de rechazos definitivos que no produjeron CFDI; soporte debe conciliar el caso con SW.')
doc.add_heading('Otras incidencias', 2)
bullets(['Ambiente diferente: corregir la selección del servicio cliente o la configuración central autorizada antes de intentar otra vez.',
    'RFC o CSD incorrecto: corregir el emisor y su certificado. No usar el RFC de Analytica en el comprobante del cliente.',
    'Devolución o contracargo: el saldo se bloquea para revisión comercial. Esta versión no incluye un botón de resolución o desbloqueo automático.',
    'Contenido fiscal cambiado: no crear otra solicitud a ciegas; primero comprobar si existe un UUID para la operación original.'])

page('9 Habilitación productiva y control diario')
p('Responsables: administración técnica, operación y facturación. La instalación obligatoria debe completarse en todas las bases cliente antes de ofrecer el servicio.')
doc.add_heading('Lista previa a producción', 2)
bullets(['Respaldar las bases afectadas y validar que el módulo esté instalado en cada una. Reiniciar los servicios necesarios después de distribuir el código.',
    'Probar en sandbox una compra completa, el Webhook, la acreditación, un timbrado con CSD válido, la cancelación y la conciliación tras un fallo de conexión.',
    'Configurar el token SW productivo y Mercado Pago de producción. Comprobar vendedor y ambiente antes de habilitar cada servicio cliente.',
    'Preparar bolsas comerciales activas, revisar precios finales y desmarcar el indicador de ejemplo donde corresponda.',
    'Registrar inventario productivo realmente recibido y comprobar los permisos de administradores y usuarios de facturación.',
    'Activar el proceso programado sólo en administración. Documentar cómo atender solicitudes inciertas y pagos en revisión.'])
doc.add_heading('Revisión diaria', 2)
steps(['Comparar inventario local con la última lectura SW y revisar consumos ajenos a TU ERP en la misma cuenta.',
    'Atender compras pagadas sin acreditar y saldos bloqueados antes de ofrecer nuevas bolsas al cliente afectado.',
    'Revisar solicitudes pendientes o inciertas, referencias de compra y UUID. No eliminar registros para ocultar diferencias.',
    'Conservar respaldos y evidencias de conciliación sin incluir contraseñas, tokens o llaves privadas en reportes.'])
doc.add_heading('Alcance de las pruebas realizadas', 2)
p('Se comprobaron saldos separados, idempotencia, concurrencia y recuperación con simulaciones. Además se emitió correctamente un CFDI real en SW sandbox con el CSD público EKU9003173C9. La separación de módulos y la desinstalación de TU ERP Base se probaron en una copia de administración, conservando las huellas de los datos centrales y credenciales. Sigue pendiente la prueba integral de Mercado Pago sandbox.')
p('La emisión de la factura comercial por vender una bolsa, el desbloqueo por disputa y la migración de CFDI de otros servicios no se automatizan en esta versión.')

page('10 Parámetros técnicos de referencia')
p('Estos nombres permiten a soporte identificar la configuración. Usar los formularios de Ajustes cuando estén disponibles; no editar directamente saldos, solicitudes ni el libro de movimientos.')
table(['Parámetro', 'Ubicación y valor esperado'], [
    ('xas_sw_cfdi.enabled', 'Bases cliente. True habilita su integración de timbrado; False conserva los módulos sin activarlos.'),
    ('xas_sw_cfdi.central_db', 'Todas las bases. ADMIN_TU_ERP en el despliegue actual.'),
    ('xas_sw_cfdi.environment', 'Administración. test o production.'),
    ('xas_sw_cfdi.test.token', 'Administración. Token central SW de pruebas.'),
    ('xas_sw_cfdi.production.token', 'Administración. Token central SW productivo.'),
    ('xas_sw_cfdi.mp_collector', 'Administración. ID de la cuenta vendedora de Mercado Pago.'),
    ('xas_tu_erp_administrator.mp_access_token', 'Administración. Credencial del ambiente de Mercado Pago.'),
    ('xas_tu_erp_administrator.mp_public_url', 'Administración. Origen público HTTPS, sin consulta ni fragmento.'),
    ('xas_tu_erp_administrator.mp_webhook_secret', 'Administración. Firma secreta entregada por Mercado Pago.')], [3.65, 3.20])
doc.add_heading('Referencias para soporte', 2)
p('Código y procedimientos del módulo: xas_sw_cfdi/README.md. Pruebas aisladas: tools/test_sw_cfdi_isolated.py. Aprovisionamiento: login-app/app.py y reparación de instancias en xas_tu_erp_administrator.')
p('Documentación SW sobre cuenta administradora y cuentas hijo:')
p('https://developers.sw.com.mx/knowledge-base/funcionamiento-cuentas-hijo-administrador-de-timbres/')
p('Documentación SW sobre lectura del saldo:')
p('https://developers.sw.com.mx/knowledge-base/api-balance-gestion-de-timbres/')
p('Al abrir un caso de soporte, aportar base, RFC, ambiente, referencia de compra o documento, UUID si existe y hora del incidente. Nunca adjuntar tokens ni contraseñas del CSD.')

page('11 Pruebas sin validez fiscal')
p('Administración y clientes disponen de Test de timbrado en demo en Ajustes, Timbres SW. En clientes también está en Mis timbres y en las facturas. El acceso abre sólo la base aislada xas-tour-preview con una sesión temporal; no copia datos ni certificados privados del cliente.')
steps(['Pulsar Test de timbrado en demo. Se prepara una factura ficticia de 1 MXN con RFC, datos SAT y CSD públicos de pruebas de SW.',
    'Revisar el aviso SIN VALIDEZ FISCAL y los datos de la factura. Confirmarla si está en borrador.',
    'Pulsar Timbrar prueba SW y aceptar la confirmación. Esta acción consume un timbre sandbox; abrir o confirmar la factura no consume timbres.',
    'Revisar UUID, XML y movimientos en el saldo de pruebas. Si la factura ya fue timbrada, abrir otra prueba genera una nueva factura ficticia.'])
p('Validar mi CSD sin emitir comprueba localmente llave, contraseña, RFC y vigencia del certificado propio, sin emitir ni consumir saldo. No consulta LCO ni garantiza aceptación por SW. La demostración de emisión usa certificados públicos de pruebas; no se promete que un CSD productivo funcione en sandbox.')
p('Al corte de la prueba inicial se asignaron 3 timbres sandbox a la demo y se consumió 1. El saldo cambia con cada prueba posterior. El inventario productivo y los CFDI reales de clientes no se modifican por este recorrido.')

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
doc.save(OUTPUT)
print(OUTPUT)
