"""Read downloaded SAT/SW workbooks into the offline diagnostic catalogue.

Usage: python tools/build_sw_error_catalog.py /path/to/sources.json
Readers: xlrd and openpyxl. No credentials or network calls are used here.
sources.json records name, url, source, path and sha256 for each workbook.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import sys

import openpyxl
import xlrd


def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def build(manifest):
    sources = json.loads(Path(manifest).read_text())
    entries = {}
    for index, source in enumerate(sources):
        data = Path(source['path']).read_bytes()
        assert hashlib.sha256(data).hexdigest() == source['sha256']
        if data[:2] == b'PK':
            sheets = [list(sheet.values) for sheet in openpyxl.load_workbook(io.BytesIO(data), data_only=True).worksheets]
        else:
            sheets = [[sheet.row_values(i) for i in range(sheet.nrows)] for sheet in xlrd.open_workbook(file_contents=data).sheets()]
        count = 0
        for rows in sheets:
            for row in rows:
                cells = [clean(value) for value in row]
                internal = 'internos SW' in source['name']
                col = 0 if internal else (2 if 'Nómina' in source['name'] else 4)
                if len(cells) <= col or not re.fullmatch(r'(?:[A-Za-z]{1,14}\d{1,6}|\d{3}|CASD)', cells[col]):
                    continue
                code = cells[col].upper()
                if internal:
                    message, rule, field = cells[1], cells[4], ''
                elif col == 2:
                    message, rule, field = cells[3], cells[1], ''
                else:
                    message, rule = cells[5], cells[3]
                    field = '.'.join(filter(None, cells[1:3]))
                record = {'message': message, 'rule': rule, 'field': field, 'source': index}
                # Some codes occur in CFDI and Retenciones. Keep both official contexts.
                if code in entries:
                    if record['message'] != entries[code]['message']:
                        entries[code].setdefault('variants', []).append(record)
                else:
                    entries[code] = record
                count += 1
        source['rows'] = count
        source.pop('path', None)
        source.pop('size', None)
        assert count, source['name']
    result = {'retrieved': '2026-10-30', 'sources': sources, 'errors': dict(sorted(entries.items()))}
    target = Path(__file__).resolve().parents[1] / 'xas_sw_cfdi/data/error_catalog.json'
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print('Unique codes:', len(entries))
    for source in sources:
        print(source['name'], source['rows'])


if __name__ == '__main__':
    build(sys.argv[1])
