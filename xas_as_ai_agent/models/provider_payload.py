# Coder: Giovany Villarreal (giv@analytica.space)
"""Presupuestos de evidencia; conserva instrucciones, pregunta e identificadores."""
import json


def byte_prefix(value, budget):
    return value.encode('utf-8')[:max(0, budget)].decode('utf-8', errors='ignore')


def compact_evidence(prompt, question, budget):
    """Recorta sólo extractos conocidos, nunca JSON a medias ni instrucciones.

    El presupuesto en bytes es conservador, no una medición de tokens del modelo.
    """
    size = lambda a, b: len(a.encode('utf-8')) + len(b.encode('utf-8'))
    if size(prompt, question) <= budget:
        return prompt, question
    marker = '\nREFERENCIAS:\n'
    if marker in prompt:
        instructions, evidence = prompt.split(marker, 1)
        available = budget - size(instructions + marker, question) - 80
        if available < 256:
            return None
        return instructions + marker + byte_prefix(evidence, available) + '\n[Extracto reducido; no inventes los pasos omitidos.]', question
    try:
        data = json.loads(question)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    key = next((key for key in ('references', 'evidence') if isinstance(data.get(key), list)), None)
    if not key or not data[key] or not all(isinstance(item, dict) and isinstance(item.get('content'), str) for item in data[key]):
        return None
    original = [item['content'] for item in data[key]]
    for item in data[key]:
        item['content'] = ''
    serialize = lambda: json.dumps(data, ensure_ascii=False)
    available = budget - size(prompt, serialize()) - 128
    if available < 256:
        return None
    allowance = available // len(original)
    for item, content in zip(data[key], original):
        item['content'] = byte_prefix(content, allowance)
    # JSON puede expandir comillas y saltos de línea: comprueba el tamaño final.
    while size(prompt, serialize()) > budget and allowance > 0:
        allowance //= 2
        for item, content in zip(data[key], original):
            item['content'] = byte_prefix(content, allowance)
    return (prompt, serialize()) if allowance else None
