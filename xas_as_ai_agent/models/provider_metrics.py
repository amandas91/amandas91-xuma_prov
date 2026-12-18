# Coder: Giovany Villarreal (giv@analytica.space)
"""Datos técnicos del proveedor: nunca guardar claves, preguntas ni respuestas."""
import re
import math
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime


def nonnegative(value):
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
        return number if 0 <= number <= 10**15 else None
    except (ValueError, TypeError, OverflowError):
        return None


def consumed_percent(limit, remaining):
    if limit is None or remaining is None or limit <= 0:
        return None
    return round(max(0, min(100, 100 * (limit - remaining) / limit)), 1)


def duration(value):
    """Duraciones de Groq como 2m59.56s; rechaza coincidencias parciales."""
    text = str(value or '').strip()
    if re.fullmatch(r'\d+(?:\.\d+)?', text):
        return min(float(text), 31 * 86400)
    if not re.fullmatch(r'(?:\d+(?:\.\d+)?(?:ms|d|h|m|s))+', text):
        return None
    units = {'d': 86400, 'h': 3600, 'm': 60, 's': 1, 'ms': .001}
    return min(sum(float(n) * units[u] for n, u in re.findall(r'(\d+(?:\.\d+)?)(ms|d|h|m|s)', text)), 31 * 86400)


def snapshot(headers, now, status=200, error=None):
    headers = {str(key).lower(): value for key, value in headers.items()}
    result = {key: nonnegative(headers.get(header)) for key, header in (
        ('requests_limit', 'x-ratelimit-limit-requests'),
        ('requests_remaining', 'x-ratelimit-remaining-requests'),
        ('tokens_limit', 'x-ratelimit-limit-tokens'),
        ('tokens_remaining', 'x-ratelimit-remaining-tokens'))}
    for key, header in (('requests_reset', 'x-ratelimit-reset-requests'),
                        ('tokens_reset', 'x-ratelimit-reset-tokens')):
        seconds = duration(headers.get(header))
        result[key] = (now + timedelta(seconds=math.ceil(seconds))).strftime('%Y-%m-%d %H:%M:%S') if seconds is not None else None
    retry = duration(headers.get('retry-after'))
    if retry is None and headers.get('retry-after'):
        try:
            retry = max(0, (parsedate_to_datetime(headers['retry-after']).astimezone(timezone.utc)
                            .replace(tzinfo=None) - now).total_seconds())
        except (ValueError, TypeError, OverflowError):
            pass
    error = error if isinstance(error, dict) else {}
    # No conservar el mensaje: se usa sólo su duración y un código de error conocido.
    match = re.search(r'(?:try again in|retry in)\s+([\d.dhms]+)', str(error.get('message', ''))[:8000], re.I)
    message_retry = duration(match[1].rstrip('.')) if match else None
    retry = max([n for n in (retry, message_retry) if n is not None], default=None)
    result['organization_blocked'] = error.get('code') in (
        'organization_quota_exceeded', 'billing_hard_limit_reached', 'insufficient_quota',
        'account_quota_exceeded', 'organization_rate_limit_exceeded')
    deadlines = []
    for unit in ('requests', 'tokens'):
        if result[unit + '_remaining'] == 0 and result[unit + '_reset']:
            deadlines.append(datetime.fromisoformat(result[unit + '_reset']))
    if status == 429 or result['organization_blocked']:
        deadlines.append(now + timedelta(seconds=math.ceil(retry) if retry is not None else 60))
    result['blocked_until'] = max(deadlines).strftime('%Y-%m-%d %H:%M:%S') if deadlines else None
    return result
