"""Read-only local dependency evidence for review, not an approval or a release SBOM."""

import argparse
import csv
from email.parser import BytesHeaderParser
import io
import json
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'docs/DEPENDENCY-INVENTORY.csv'
LABEL = re.compile(r'^(?:licen[cs]e|notice|copying|copyright)', re.I)


def normalize(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def clean(value):
    """Emit only short metadata fields, never copyright text, links or local paths."""
    value = str(value or '').strip()
    if (len(value) > 220 or '\n' in value or '@' in value or '://' in value or
            re.match(r'^(copyright|unknown|noassertion|none|\+|-|=)', value, re.I)):
        return ''
    return value


def parsed_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def notice_files(folder, recursive=False):
    paths = folder.rglob('*') if recursive else folder.iterdir()
    return sorted(
        p for p in paths
        if LABEL.match(p.name) and p.is_file() and p.resolve().is_relative_to(ROOT)
    )


def label(field, notices):
    if field:
        return field, 'metadata'
    for path in notices:
        with path.open('rb') as f:
            text = f.read(8192).decode('utf-8', errors='replace')
        if 'Permission is hereby granted, free of charge' in text and 'THE SOFTWARE IS PROVIDED' in text:
            return 'MIT-like', 'file text; verify'
    return '', 'manual review'


def python_rows():
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8-sig'))
    direct = {normalize(re.split(r'[\[ ;!<>=~]', spec)[0]): spec for spec in project['project']['dependencies']}
    dirs = [ROOT / '.venv/Lib/site-packages', *sorted((ROOT / '.venv/lib').glob('python*/site-packages'))]
    folder = next((d for d in dirs if d.is_dir()), None)
    if not folder:
        raise SystemExit('No project Python environment. Inventory not created.')
    found = set()
    for path in sorted(folder.glob('*.dist-info/METADATA')):
        if not path.resolve().is_relative_to(ROOT):
            raise SystemExit('External package metadata path: inspect separately.')
        headers = BytesHeaderParser().parsebytes(path.read_bytes())
        name = normalize(headers['Name'])
        field = clean(headers.get('License-Expression')) or clean(headers.get('License'))
        if not field:
            field = ' OR '.join(c.split(' :: ')[-1] for c in headers.get_all('Classifier', [])
                                if c.startswith('License :: ') and ' :: OSI Approved :: ' in c)
        notices = notice_files(path.parent, True)
        role = 'direct' if name in direct else 'installed-only or indirect'
        found.add(name)
        yield ['pypi', role, name, headers['Version'], 'installed', *label(field, notices), len(notices), '']
    for name in sorted(direct.keys() - found):
        pin = re.search(r'==([A-Za-z0-9.+!_-]+)$', direct[name])
        yield ['pypi', 'direct', name, pin[1] if pin else '', 'not installed', '', 'manual review', 0, '']


def npm_rows():
    ui = ROOT / 'ui'
    manifest, lock = parsed_json(ui / 'package.json'), parsed_json(ui / 'package-lock.json')['packages']
    for key in ('dependencies', 'devDependencies'):
        if manifest.get(key, {}) != lock[''].get(key, {}):
            raise SystemExit('Local npm lock disagrees with manifest. Inventory not created.')
    for rel, entry in sorted(lock.items()):
        if not rel:
            continue
        folder = ui / rel
        if not rel.startswith('node_modules/') or not folder.resolve().is_relative_to(ui):
            raise SystemExit('External npm entry: inspect separately.')
        name = rel.rsplit('node_modules/', 1)[-1]
        direct = rel == 'node_modules/' + name and name in manifest['dependencies']
        role = 'direct' if direct else 'dev' if entry.get('dev') else 'non-dev lock'
        package = folder / 'package.json'
        present = package.is_file() and package.resolve().is_relative_to(ui)
        state = 'optional absent' if entry.get('optional') else 'not installed'
        notices = []
        if present:
            actual = parsed_json(package)
            state = 'matched' if actual.get('version') == entry.get('version') else 'version mismatch'
            if state == 'matched':
                notices = notice_files(folder)
        yield ['npm', role, name, entry.get('version', ''), state, *label(clean(entry.get('license')), notices),
               len(notices), rel]


def report():
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['ecosystem', 'scope', 'name', 'version', 'local_state', 'license_label', 'label_source',
                     'notice_like_files', 'lock_path'])
    for row in sorted([*python_rows(), *npm_rows()]):
        writer.writerow([("'" + cell if isinstance(cell, str) and cell.startswith(('=', '+', '-', '@')) else cell)
                         for cell in row])
    return out.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='compare with the saved local audit snapshot')
    options = parser.parse_args()
    result = report()
    if options.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding='utf-8-sig') != result:
            raise SystemExit('Inventory differs from reviewed snapshot.')
        print('Local metadata snapshot matches; this is not release authorization.')
    else:
        sys.stdout.buffer.write(result.encode('utf-8'))
