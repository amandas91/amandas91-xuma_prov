# -*- coding: utf-8 -*-

from html import escape
import json


def migrate(cr, version):
    """Convierte las características históricas por línea en listas HTML."""
    cr.execute("""
        SELECT id, xas_features
          FROM xas_tuerp_subscription_plan
         WHERE xas_features IS NOT NULL
           AND xas_features != '{}'::jsonb
    """)
    for plan_id, features in cr.fetchall():
        translations = features if isinstance(features, dict) else json.loads(features or '{}')
        changed = False
        for language, content in translations.items():
            value = (content or '').strip()
            if not value or value.startswith('<'):
                continue
            items = [line.strip() for line in value.splitlines() if line.strip()]
            if items:
                translations[language] = '<ul>%s</ul>' % ''.join(
                    '<li>%s</li>' % escape(item) for item in items
                )
                changed = True
        if not changed:
            continue
        cr.execute(
            'UPDATE xas_tuerp_subscription_plan SET xas_features = %s::jsonb WHERE id = %s',
            (json.dumps(translations), plan_id),
        )
