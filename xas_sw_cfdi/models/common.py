"""Validaciones compartidas sin secretos ni dependencias de Odoo."""
import hashlib
import hmac
import re
import json
from functools import lru_cache
from pathlib import Path
from decimal import Decimal
from decimal import InvalidOperation
from urllib.parse import urlsplit


@lru_cache(maxsize=1)
def error_catalog():
    """Versioned official rules, loaded locally once per worker."""
    return json.loads((Path(__file__).resolve().parents[1] / 'data/error_catalog.json').read_text(encoding='utf-8'))['errors']


def _safe_detail(value):
    """Only diagnostic text: never copy a response, XML or credential wholesale."""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ''
    text = str(value)[:12000]
    text = re.sub(r'-----BEGIN[\s\S]*', '[certificado o llave omitidos]', text)
    text = re.sub(r'<[\s\S]*', '[XML omitido]', text)
    text = re.sub(r'(?i)\bbearer\s+\S+', '[credencial omitida]', text)
    text = re.sub(r'(?i)(?:authorization|bearer|password|contrase[ñn]a|token|secret|api[_-]?key|certificado|sello|private[_-]?key)[\"\x27]?\s*[:=]\s*(?:"[^"\n]*"|\x27[^\x27\n]*\x27|\S+)', '[credencial omitida]', text)
    text = re.sub(r'(?i)\b(?:secret|token|password)[-_][\w.-]+', '[credencial omitida]', text)
    text = re.sub(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', '[token omitido]', text)
    text = re.sub(r'[A-Za-z0-9+/=_-]{80,}', '[contenido codificado omitido]', text)
    text = re.sub(r'https?://\S+', '[URL del servicio omitida]', text)
    text = re.sub(r'[\x00-\x1f\x7f]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()[:2200]


def _diagnostic_parts(body):
    if not isinstance(body, dict):
        return []
    parts = []

    def collect(value, depth=0):
        if depth > 3 or len(parts) >= 24:
            return
        if isinstance(value, dict):
            for key, item in list(value.items())[:8]:
                if not re.search(r'(?i)token|secret|password|authorization|xml|certific|sello|key|contrase', str(key)):
                    collect(item, depth + 1)
        elif isinstance(value, list):
            for item in value[:8]:
                collect(item, depth + 1)
        else:
            text = _safe_detail(value)
            if text:
                parts.append(text)

    for key in ('message', 'messageDetail', 'MessageDetail', 'detail', 'code', 'errorCode'):
        collect(body.get(key))
    return list(dict.fromkeys(parts))


def _correction(code, entry):
    specific = {
        'CFDI40145': 'Abre el contacto del cliente y corrige el nombre fiscal del receptor y su RFC conforme a la constancia fiscal, sin régimen de capital. Guarda los cambios en el contacto.',
        'CFDI40161': 'En la pestaña CFDI de la factura revisa Uso de CFDI. En el contacto revisa RFC, tipo de persona y régimen fiscal. Elige una combinación válida del catálogo c_UsoCFDI para la operación.',
        'CFDI40179': 'En las líneas de factura revisa el impuesto trasladado, TipoFactor y TasaOCuota. La tasa debe corresponder al impuesto y al catálogo c_TasaOCuota. Corrige su configuración fiscal y recalcula los importes.',
        '401': 'Revisa la fecha y hora local de emisión según el código postal del lugar de expedición y el reloj del servidor. Genera el XML con la fecha vigente y vuelve a firmarlo; no edites un XML ya firmado.',
        '307': 'Recupera el UUID y XML del timbrado anterior y vincúlalos a la factura. No emitas otra factura ni liberes la reserva hasta conciliar el resultado.',
        'CFDI3307': 'Consulta el envío previo con la misma referencia y recupera su UUID/XML. Si el contenido cambió, concilia primero el envío anterior antes de crear otra solicitud.',
        '303': 'Reabre el asistente de timbrado y revisa el RFC de la empresa y el RFC del CSD cargado. Deben pertenecer al mismo emisor.',
        '304': 'Carga un CSD vigente y activo del emisor en el asistente de timbrado; revisa su estatus ante el SAT.',
        '305': 'Revisa la vigencia del CSD y la fecha de emisión. Carga el certificado vigente del emisor si corresponde.',
        '306': 'Carga un Certificado de Sello Digital (CSD) y su llave correspondiente, en lugar de la e.firma.',
        '308': 'Verifica que el CSD fue emitido por el SAT y carga el certificado y llave correctos del emisor.',
        '402': 'Revisa con administración la habilitación del RFC emisor en la lista LCO y la validez de sus obligaciones ante el SAT.',
        '301': 'Revisa el campo o nodo indicado en el detalle. Corrige los datos de origen; si el XML sigue incumpliendo el esquema, envía el código y detalle a soporte.',
        'CACFDI33': 'Revisa el UUID, RFC emisor, motivo y UUID sustituto cuando aplique. Administración debe revisar el CSD y el detalle de la solicitud de cancelación.',
        'CASD': 'Consulta el estado del UUID y el acuse con administración antes de volver a solicitar la cancelación.',
    }
    if code in specific:
        return specific[code]
    if (code.startswith('AU') and code != 'AU2001') or code == 'S2102':
        return 'Solicita a administración revisar la cuenta activa, el ambiente y las credenciales centrales de timbrado. Los clientes no deben capturar tokens del proveedor.'
    if code in ('AU2001', 'S2000'):
        return 'Revisa Mis timbres y la acreditación de la compra. Administración debe comprobar también el saldo y asignación de la cuenta de timbrado en el mismo ambiente y RFC.'
    if code in ('S2101', 'S1000'):
        return 'Solicita a administración comprobar que la cuenta y su distribuidor están activos y que el saldo puede consultarse en este ambiente.'
    if code.startswith('CR1'):
        return 'Revisa los datos de cancelación indicados en el motivo: UUID, RFC emisor, fecha, motivo y certificado. Corrige sólo el dato señalado y consulta el estado del UUID antes de reintentar.'
    if code.endswith('999') or code in ('CO1000',):
        return 'Conserva el código y detalle y solicita revisión a soporte. Consulta el resultado del envío antes de reintentar; este código no identifica por sí solo el dato que debe corregirse.'
    field = entry.get('field')
    location = ('el campo ' + field) if field else 'los datos del complemento'
    return 'Revisa %s. Aplica esta validación: %s Guarda los datos de origen y genera nuevamente el XML cuando el intento anterior tenga un resultado confirmado.' % (location, entry['rule'])


def safe_pac_error(error):
    """Explain official codes and retain sanitized messageDetail; no release decisions."""
    response = getattr(error, 'response', None)
    if response is not None:
        status = getattr(response, 'status_code', None)
        try:
            body = response.json()
        except (ValueError, TypeError):
            body = {}
        parts = _diagnostic_parts(body)
        catalog = error_catalog()
        codes = []
        for part in parts:
            # Numeric PAC codes only at the start, never HTTP statuses or values in a detail.
            found = re.findall(r'\b[A-Z]{1,14}\d{1,6}\b|\bCASD\b', part.upper())
            numeric = re.match(r'^(\d{3})(?:\s*[-:]|$)', part)
            if numeric and (numeric.group(1) != '401' or (status == 400 and 'fecha' in part.lower())):
                found.insert(0, numeric.group(1))
            for code in found:
                if code not in codes and (code in catalog or re.fullmatch(r'(?:CFDI|CRP|CP|NOM|CCE|AU|CR|CO|CC|S)\d{1,6}', code)):
                    codes.append(code)
        codes = codes[:8]
        labels = ['FECHA401' if code == '401' else code for code in codes]
        prefix = 'Respuesta SW HTTP %s%s.' % (status if isinstance(status, int) else 'desconocido', ' · ' + ', '.join(labels) if labels else '')
        messages = [prefix]
        for code in codes:
            entry = catalog.get(code)
            if entry:
                messages.append('%s — Qué ocurrió: %s\nCómo corregirlo: %s' % (code, entry['message'], _correction(code, entry)))
        if not any(code in catalog for code in codes):
            if status in (401, 403):
                guidance = 'Administración debe revisar autorización, cuenta y ambiente del servicio central de timbrado.'
            elif status == 429:
                guidance = 'Espera el plazo indicado por el servicio y consulta el resultado del envío antes de reintentar.'
            else:
                guidance = 'Revisa el detalle del servicio y los datos actuales de la factura. Si no indica un campo, entrega este mensaje a soporte para conciliar el envío antes de reintentar.'
            messages.append('Cómo corregirlo: ' + guidance)
        if parts:
            messages.append('Detalle del servicio: ' + ' | '.join(parts)[:6000])
        else:
            messages.append('El servicio no devolvió detalle legible. Administración debe consultar el resultado del envío antes de reintentar.')
        return '\n\n'.join(messages)
    name = type(error).__name__
    if name in ('Timeout', 'TimeoutError', 'ConnectTimeout', 'ReadTimeout', 'ConnectionError'):
        return 'No se recibió confirmación de SW por un problema de conexión. Consulta el resultado del envío antes de reintentar; no se confirma un rechazo ni se libera la reserva por este mensaje.'
    return 'No se pudo procesar la respuesta de SW. Solicita a soporte revisar el resultado del envío antes de reintentar.'


def normalize_rfc(value):
    value = (value or '').strip().upper()
    if not re.fullmatch(r'[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}', value):
        raise ValueError('Indica un RFC mexicano válido, sin prefijo de país.')
    if value in ('XAXX010101000', 'XEXX010101000'):
        raise ValueError('El emisor necesita su propio RFC; no se permite el RFC genérico.')
    return value


def payment_matches(payment, reference, amount, sandbox, collector, verified_test_seller=False):
    try:
        return (payment.get('status') == 'approved'
            and payment.get('external_reference') == reference
            and payment.get('currency_id') == 'MXN'
            and Decimal(str(payment.get('transaction_amount', 0))) == Decimal(str(amount)).quantize(Decimal('.01'))
            and (payment.get('live_mode') is (not sandbox)
                or (sandbox and verified_test_seller and payment.get('live_mode') is True))
            and str(payment.get('collector_id', '')) == str(collector)
            and Decimal(str(payment.get('transaction_amount_refunded', 0))) == 0)
    except (InvalidOperation, TypeError, ValueError):
        return False


def valid_signature(secret, data_id, request_id, signature):
    parts = dict(part.strip().split('=', 1) for part in signature.split(',') if '=' in part)
    if not all((secret, data_id, request_id, parts.get('ts'), parts.get('v1'))):
        return False
    manifest = 'id:%s;request-id:%s;ts:%s;' % (str(data_id).lower(), request_id, parts['ts'])
    expected = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts['v1'])


def checkout_url(value, sandbox=False):
    parsed = urlsplit(value or '')
    hosts = {'sandbox.mercadopago.com.mx'} if sandbox else {'www.mercadopago.com.mx', 'mercadopago.com.mx'}
    if parsed.scheme != 'https' or parsed.hostname not in hosts or parsed.username or parsed.password:
        raise ValueError('Mercado Pago no devolvió una dirección de pago permitida.')
    return value


def preference_checkout_url(preference, token, sandbox=False):
    """Select the route after the caller verifies the seller's environment.

    APP_USR test sellers use Checkout Pro's regular init_point, just like
    real sellers. Only legacy TEST credentials use sandbox_init_point.
    This affects navigation only; the order retains its test environment.
    """
    legacy_sandbox = sandbox and token.startswith('TEST-')
    return checkout_url(
        preference.get('sandbox_init_point' if legacy_sandbox else 'init_point'),
        legacy_sandbox,
    )


def confirmed_receiver_rejection(error):
    """Sólo rechazo explícito conocido; nunca timeout, duplicado ni un 400 genérico."""
    response = getattr(error, 'response', None)
    if response is None or getattr(response, 'status_code', None) != 400:
        return False
    try:
        body = response.json()
        return (isinstance(body, dict) and body.get('status') == 'error'
            and (re.search(r'\b(?:CFDI40145|CFDI40161|CFDI40179)\b', ' '.join(str(body.get(key, '')) for key in ('message', 'messageDetail', 'MessageDetail', 'detail', 'code'))) is not None or str(body.get('message','')).startswith('401 - El rango de la fecha de generación'))
            and not body.get('data'))
    except (ValueError, TypeError):
        return False
