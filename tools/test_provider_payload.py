"""Presupuesto de evidencia sin llamadas al proveedor."""
import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('payload', Path(__file__).resolve().parents[1] /
    'xas_as_ai_agent/models/provider_payload.py')
payload = importlib.util.module_from_spec(spec)
spec.loader.exec_module(payload)


class PayloadTest(unittest.TestCase):
    def test_json_budget_preserves_question_and_ids(self):
        question = json.dumps({'question': '¿Cómo registrar?', 'references': [
            {'id': n, 'title': 'Manual', 'content': 'á "texto"\n' * 2000} for n in range(8)]}, ensure_ascii=False)
        prompt, compacted = payload.compact_evidence('Instrucción íntegra', question, 6000)
        self.assertEqual(prompt, 'Instrucción íntegra')
        self.assertLessEqual(len(prompt.encode()) + len(compacted.encode()), 6000)
        data = json.loads(compacted)
        self.assertEqual(data['question'], '¿Cómo registrar?')
        self.assertEqual([item['id'] for item in data['references']], list(range(8)))

    def test_system_evidence_only(self):
        prompt = 'Reglas\nREFERENCIAS:\n' + 'á' * 12000
        compacted, question = payload.compact_evidence(prompt, 'Pregunta íntegra', 4000)
        self.assertTrue(compacted.startswith('Reglas\nREFERENCIAS:\n'))
        self.assertEqual(question, 'Pregunta íntegra')
        self.assertLessEqual(len(compacted.encode()) + len(question.encode()), 4000)

    def test_no_silent_instruction_truncation(self):
        self.assertIsNone(payload.compact_evidence('reglas' * 4000, 'pregunta', 4000))
        self.assertEqual(payload.compact_evidence('reglas', 'pregunta', 4000), ('reglas', 'pregunta'))
        self.assertIsNone(payload.compact_evidence('reglas', '{JSON roto' * 1000, 4000))


if __name__ == '__main__':
    unittest.main()
