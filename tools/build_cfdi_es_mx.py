"""Construye catálogos es_MX para los dos módulos CFDI usados por TU ERP.

Conserva el catálogo de origen de OCA y reutiliza traducciones oficiales de
Odoo para campos genéricos. Los términos fiscales propios se revisan aquí.
"""

import ast
import json
from pathlib import Path

from babel.messages import pofile


ROOT = Path(__file__).resolve().parents[1]
ODOO = ROOT.parent
MODULES = ('l10n_mx_cfdi', 'l10n_mx_cfdi_account')

FISCAL = {
    'A certificate is already published with this serie and number.': 'Ya existe un certificado publicado con esta serie y número.',
    'CFDI %(name)s: cancellation status %(status)s (document state: %(state)s).': 'CFDI %(name)s: estado de cancelación %(status)s (estado del documento: %(state)s).',
    'CFDI Automatico': 'CFDI automático',
    'CFDI Documents': 'Documentos CFDI',
    'CFDI Habilitado': 'CFDI habilitado',
    'CFDI Issuers': 'Emisores de CFDI',
    'CFDI Posted': 'CFDI contabilizado',
    'CFDI Series': 'Series de CFDI',
    'CFDI Service Settings': 'Configuración del servicio de CFDI',
    'CFDI Service Top Up': 'Recarga del servicio de CFDI',
    'CFDI Status': 'Estado del CFDI',
    'CFDI Usage': 'Uso de CFDI',
    'CFDI cancellation': 'Cancelación de CFDI',
    'CFDI data in attachments': 'Datos del CFDI en archivos adjuntos',
    'CFDI document': 'Documento CFDI',
    'CFDI published': 'CFDI publicado',
    'CSD RFC %(csd_rfc)s does not match issuer RFC %(issuer_rfc)s.': 'El RFC %(csd_rfc)s del CSD no coincide con el RFC %(issuer_rfc)s del emisor.',
    'Cancellation acknowledgment (acuse) was stored.': 'Se guardó el acuse de cancelación.',
    'Cancellation request proof must be retrieved from the stored acknowledgment on the document.': 'El comprobante de la solicitud de cancelación debe obtenerse del acuse guardado en el documento.',
    'Cannot cancel CFDI without the stamped XML stored on the document.': 'No se puede cancelar el CFDI sin el XML timbrado guardado en el documento.',
    'Cannot cancel CFDI: stamped XML is invalid or missing UUID.': 'No se puede cancelar el CFDI: el XML timbrado no es válido o no tiene UUID.',
    'Cannot find the partner who emitted the certificate. RFC: %s': 'No se encontró al emisor del comprobante. RFC: %s',
    'Cannot find the receptor of the certificate. RFC: %s': 'No se encontró al receptor del comprobante. RFC: %s',
    'Cannot generate the CFDI:\n': 'No se puede generar el CFDI:\n',
    'Cannot generate a credit note CFDI without related income CFDIs. Reconcile the credit note with the original invoice, or set Relation Type and Related CFDIs on the CFDI tab.': 'No se puede generar el CFDI de una nota de crédito sin relacionar CFDI de ingreso. Concilia la nota de crédito con la factura original o indica el tipo de relación y los CFDI relacionados en la pestaña CFDI.',
    'Cannot initialize the PAC client: %s': 'No se pudo inicializar la conexión con el PAC: %s',
    'Cannot recover CFDI PDF: %s': 'No se pudo recuperar el PDF del CFDI: %s',
    'Cannot recover CFDI XML: %s': 'No se pudo recuperar el XML del CFDI: %s',
    'Cannot register the certificate.': 'No se pudo registrar el certificado.',
    'Cannot upload the CSD to Facturama: %s': 'No se pudo cargar el CSD en Facturama: %s',
    'Cert Data Json': 'Datos JSON del certificado',
    'Certificate Cancel': 'Cancelar certificado',
    'Certificate File': 'Archivo del certificado',
    'Cfdi Discount': 'Descuento del CFDI',
    'Cfdi Price Unit': 'Precio unitario del CFDI',
    'Cfdi Subtotal': 'Subtotal del CFDI',
    'Create CFDI on post': 'Crear CFDI al contabilizar',
    'Describe a relation between two CFDIs': 'Describe la relación entre dos CFDI.',
    'Digital certificate not configured.': 'No se ha configurado el certificado digital.',
    'Document is not published.': 'El documento no está publicado.',
    'Emitter RFC not defined..': 'No se ha definido el RFC del emisor.',
    'Enable Auto CFDI': 'Activar CFDI automático',
    'Enable CFDI': 'Activar CFDI',
    'Enable CFDI for this company.': 'Activa CFDI para esta compañía.',
    'Enable to automatically sign CFDI when validating invoices.': 'Actívalo para timbrar automáticamente el CFDI al validar facturas.',
    'Enable to automatically create CFDI invoices when validating an invoice.': 'Actívalo para crear automáticamente el CFDI al validar una factura.',
    'Error when cancelling the CFDI: %s': 'Error al cancelar el CFDI: %s',
    'Error when cancelling the certificate: %s': 'Error al cancelar el certificado: %s',
    'Error when creating the CFDI: %s': 'Error al crear el CFDI: %s',
    'Error when publishing the certificate: %s': 'Error al publicar el certificado: %s',
    'Facturama could not map this CFDI complement (Carta Porte 3.1 and Comercio Exterior via FacturamaWeb are supported; other complements may not be). Details: %s': 'Facturama no pudo procesar este complemento CFDI (se admiten Carta Porte 3.1 y Comercio Exterior mediante FacturamaWeb; otros complementos podrían no admitirse). Detalles: %s',
    'Files In Cache': 'Archivos en caché',
    'Fiscal Name': 'Nombre fiscal',
    'Invalid CFDI payload for cancellation.': 'Los datos del CFDI para la cancelación no son válidos.',
    'Invalid cancellation reason: %s': 'Motivo de cancelación no válido: %s',
    'Invalid digital certificate: %s': 'Certificado digital no válido: %s',
    'Invoicing service not defined.': 'No se ha definido el servicio de facturación.',
    'Issuer is required to cancel with this PAC.': 'Se requiere un emisor para cancelar con este PAC.',
    'Issuer is required to stamp a CFDI.': 'Se requiere un emisor para timbrar un CFDI.',
    'Issuers': 'Emisores',
    'Legacy without XML': 'Documento anterior sin XML',
    'No cancellation acknowledgment is stored for this document. Re-canceling with a PAC that returns an acuse is required.': 'Este documento no tiene un acuse de cancelación guardado. Es necesario volver a solicitar la cancelación con un PAC que entregue un acuse.',
    'PAC Client ID': 'Identificador de cliente del PAC',
    'PAC Contract': 'Contrato del PAC',
    'PAC Country': 'País del PAC',
    'PAC Provider': 'Proveedor PAC',
    'PAC RFC': 'RFC del PAC',
    'PAC Requestor': 'Solicitante del PAC',
    'PAC Settings': 'Configuración del PAC',
    'PAC Token': 'Token del PAC',
    'PAC did not return a PDF document.': 'El PAC no devolvió un documento PDF.',
    'PAC message: %s': 'Mensaje del PAC: %s',
    'PAC provider is not configured.': 'No se ha configurado el proveedor PAC.',
    'Published CFDI without stored stamped XML (typically Facturama-era). Cancel/download via satcfdi is not available for these documents.': 'CFDI publicado sin XML timbrado guardado (generalmente de una configuración anterior de Facturama). Estos documentos no pueden cancelarse ni descargarse mediante satcfdi.',
    'Related CFDIs': 'CFDI relacionados',
    'Related CFDIs must be published and have a UUID: %s': 'Los CFDI relacionados deben estar publicados y tener UUID: %s',
    'Relation Type': 'Tipo de relación',
    'Sandbox Mode': 'Modo de pruebas',
    'Simulated cancellation (PAC not called).': 'Cancelación simulada (no se contactó al PAC).',
    'Stamps available': 'Timbres disponibles',
    'Supports Cancel': 'Permite cancelar',
    'Supports Issue': 'Permite emitir',
    'The PAC could not cancel CFDI %(cfdi)s: it is still active (often because related documents block cancellation). PAC message: %(message)s': 'El PAC no pudo cancelar el CFDI %(cfdi)s: sigue activo (posiblemente por documentos relacionados). Mensaje del PAC: %(message)s',
    'The PAC did not return a cancellation acknowledgment (acuse).': 'El PAC no devolvió el acuse de cancelación.',
    'The certificate is not cancelled.': 'El certificado no está cancelado.',
    'The certificate is not in draft.': 'El certificado no está en borrador.',
    'The configured PAC does not support CFDI cancellation.': 'El PAC configurado no permite cancelar CFDI.',
    'The selected PAC (%s) does not support cancellation.': 'El PAC seleccionado (%s) no permite cancelar.',
    'The selected PAC does not provide PDF recovery.': 'El PAC seleccionado no permite recuperar el PDF.',
    'The selected PAC does not provide XML recovery.': 'El PAC seleccionado no permite recuperar el XML.',
    'The selected PAC does not support this operation: %s': 'El PAC seleccionado no permite esta operación: %s',
    'This CFDI has no stored stamped XML (legacy Facturama document). Cancel it manually at the SAT / previous PAC or attach the CFDI XML before retrying.': 'Este CFDI no tiene un XML timbrado guardado (documento anterior de Facturama). Cancélalo manualmente ante el SAT o el PAC anterior, o adjunta el XML antes de reintentar.',
    'This CFDI has no stored stamped XML. Cancel and\n                                PAC recovery are unavailable until the XML is\n                                attached.': 'Este CFDI no tiene un XML timbrado guardado. La cancelación y la recuperación mediante el PAC no estarán disponibles hasta que se adjunte el XML.',
    "You can use '/' to indicate that the customer has no Tax ID.": "Puedes usar '/' para indicar que el cliente no tiene RFC.",
    'satcfdi PAC code used when the CFDI was stamped.': 'Código del PAC de satcfdi utilizado al timbrar el CFDI.',
    '- The product code has not been defined for the product %s\n': '- No se ha definido la clave de producto para %s\n',
    '- The unit of measure has not been defined for the product %s\n': '- No se ha definido la clave de unidad de medida para %s\n',
    'A view representing the addenda': 'Vista que representa la addenda',
    'Addenda Documentation': 'Documentación de addenda',
    'Confirm the credit note before generating its CFDI.': 'Confirma la nota de crédito antes de generar su CFDI.',
    'Create ZIP file containing selected invoices CFDI': 'Crear un archivo ZIP con los CFDI de las facturas seleccionadas',
    'Create a generic CFDI invoice': 'Crear una factura CFDI genérica',
    'If True, the view is an addenda for the Mexican EDI invoicing.': 'Si se activa, esta vista representa una addenda para la facturación electrónica mexicana.',
    'How should be done the addenda for this customer (try to put human readable information here to help the invoice people to fill properly the fields in the invoice)': 'Indica cómo debe elaborarse la addenda de este cliente, con instrucciones claras para que el personal de facturación complete sus campos.',
    'Invoice %s already has a published CFDI.': 'La factura %s ya tiene un CFDI publicado.',
    'Invoice %s is not posted.': 'La factura %s no está contabilizada.',
    'Invoice name does not contain a numeric postfix.': 'El nombre de la factura no contiene un número al final.',
    'Is an addenda?': '¿Es una addenda?',
    'L10N Mx Edi Addenda Is Readonly': 'La addenda EDI mexicana es de solo lectura',
    'MX parameters': 'Parámetros de México',
    'No XML attachment found for this invoice.': 'No se encontró un XML adjunto para esta factura.',
    'No published CFDI was cancelled.': 'No se canceló ningún CFDI publicado.',
    'Existing CFDIs to relate when issuing this invoice CFDI (e.g. substitution after cancellation).': 'CFDI existentes que se relacionarán al emitir esta factura (por ejemplo, al sustituir un CFDI cancelado).',
    'Payment form (Forma de pago) is required to generate a payment CFDI (complemento de pago).': 'Se requiere la forma de pago para generar el CFDI de pago (complemento de pago).',
    'Periodicity': 'Periodicidad',
    'Requires Replacement': 'Requiere sustitución',
    'SAT catalog c_TipoRelacion for CfdiRelacionados.': 'Catálogo c_TipoRelacion del SAT para CFDI relacionados.',
    'Simulate Operation': 'Simular operación',
    'Simulate the cancel operation without sending the request to the SAT': 'Simula la cancelación sin enviar la solicitud al SAT.',
    'Single Cancel': 'Cancelación individual',
    'The CFDI has been published.': 'El CFDI se publicó.',
    'The payment already has a related CFDI.': 'El pago ya tiene un CFDI relacionado.',
    'The payment is not fully reconciled.': 'El pago no está conciliado por completo.',
    'The tax code for tax %s is not defined.': 'No se ha definido la clave del impuesto %s.',
    'Unable to determine the origin document name.': 'No se pudo determinar el nombre del documento de origen.',
    'You can only create customer payments.': 'Sólo se pueden crear pagos de clientes.',
    'You cannot register a partial payment against an invoice with a CFDI and PUE as the payment method.': 'No se puede registrar un pago parcial de una factura con CFDI y método de pago PUE.',
    'Check this box if this contact is an Employee.': 'Marca esta casilla si el contacto es un empleado.',
    'You cannot generate a CFDI for a credit note with a pending amount.': 'No se puede generar un CFDI para una nota de crédito con un importe pendiente.',
    'You must add at least one related CFDI when a relation type is set.': 'Debes agregar al menos un CFDI relacionado cuando se indique un tipo de relación.',
    'You must set a relation type when related CFDIs are selected.': 'Debes indicar un tipo de relación cuando se seleccionen CFDI relacionados.',
    'Zip File': 'Archivo ZIP',
}


def borrowed_translations():
    translations = {}
    # Dar prioridad al catálogo mexicano y después al español latinoamericano.
    for language in ('es_MX', 'es_419', 'es'):
        for root in (ODOO / 'odoo' / 'addons', ODOO / 'addons', ODOO / 'enterprise'):
            for path in root.rglob(f'i18n/{language}.po'):
                with path.open('rb') as source:
                    catalog = pofile.read_po(source, abort_invalid=False)
                for message in catalog:
                    if isinstance(message.id, str) and message.id and message.string:
                        translations.setdefault(message.id, message.string)
    return translations


def main():
    borrowed = borrowed_translations()
    for module in MODULES:
        source = ODOO / 'l10n-mexico' / module / 'i18n' / f'{module}.pot'
        target = ROOT / 'tools' / 'vendor_i18n' / module / 'es_MX.po'
        blocks = source.read_text(encoding='utf-8').split('\n\n')
        translated = 0
        for index, block in enumerate(blocks):
            lines = block.splitlines()
            for position, line in enumerate(lines):
                if not line.startswith('msgid '):
                    continue
                parts = [ast.literal_eval(line[6:])]
                next_position = position + 1
                while next_position < len(lines) and lines[next_position].startswith('"'):
                    parts.append(ast.literal_eval(lines[next_position]))
                    next_position += 1
                message_id = ''.join(parts)
                if not message_id:
                    block = block.replace(
                        '"Content-Type: text/plain; charset=UTF-8\\n"',
                        '"Language: es_MX\\n"\n'
                        '"PO-Revision-Date: 2026-09-28 19:00-0600\\n"\n'
                        '"Content-Type: text/plain; charset=UTF-8\\n"',
                    )
                    block = block.replace(
                        '"Plural-Forms: \\n"',
                        '"Plural-Forms: nplurals=2; plural=n != 1;\\n"',
                    )
                    break
                value = FISCAL.get(message_id) or borrowed.get(message_id) or message_id
                if 'aria-label="Alert"' in value:
                    value = value.replace('aria-label="Alert"', 'aria-label="Alerta"').replace('title="Alert"', 'title="Alerta"')
                assert 'msgstr ""' in block, message_id
                block = block.replace('msgstr ""', 'msgstr ' + json.dumps(value, ensure_ascii=False), 1)
                translated += 1
                break
            blocks[index] = block
        target.write_text('\n\n'.join(blocks), encoding='utf-8')
        print(f'{module}: {translated} traducciones; referencias Odoo preservadas')


if __name__ == '__main__':
    main()
