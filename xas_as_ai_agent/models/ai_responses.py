# Coder: Giovany Villarreal (giv@analytica.space)
import json
import re
from odoo.exceptions import UserError


class ResponseFormatError(UserError, ValueError):
    pass


class ProviderError(UserError):
    def __init__(self, kind, message, retry_at=None):
        self.kind = kind
        self.retry_at = retry_at
        super().__init__(message)


def parse_list_response(text, key, item_type):
    try:
        payload = json.loads(re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip(), flags=re.IGNORECASE))
        values = payload[key]
        if not isinstance(payload, dict) or not isinstance(values, list):
            raise ValueError()
        if any(type(item) is not item_type for item in values):
            raise ValueError()
        return payload
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ResponseFormatError('La IA devolvió un formato incompleto o inválido.') from error


def failure_message(error):
    if isinstance(error, ResponseFormatError):
        return 'La IA devolvió un formato incompleto o inválido. No se guardó la propuesta; puedes reintentar.'
    if isinstance(error, ProviderError):
        return str(error)
    if isinstance(error, UserError):
        return 'No se pudo completar la consulta de IA. Revisa la configuración del proveedor o reintenta.'
    return 'No se pudo recuperar o procesar la documentación de referencia. Reintenta o completa la propuesta manualmente.'
