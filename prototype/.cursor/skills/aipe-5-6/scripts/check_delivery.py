"""Read-only check of an extracted delivery. Manifest paths are root-relative POSIX.
Required: version, start, roles {role: entry}, decisions, changes, features {id: AC},
pages [{menu, route, interaction, visual: path, features: [id], acceptance: [AC]}],
active [bundle input paths], references {id: [source paths]}, non_ui {id: rationale},
rules [{files: [paths], forbidden: [exact phrases]}]. Optional: checksums (sha256sum).
Evidence is supplied by the project. This checks consistency, not live execution.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def strings(items):
    return isinstance(items, list) and all(isinstance(s, str) and s.strip() for s in items)


def verify(root, manifest):
    root = Path(root).resolve(strict=True)

    def file(name):
        require(isinstance(name, str) and name.strip() and '\\' not in name and ':' not in name,
                f'Invalid path {name}')
        part = PurePosixPath(name)
        require(not part.is_absolute() and '..' not in part.parts and str(part) == name, name)
        p = root
        for segment in part.parts:
            p = p / segment
            require(not p.is_symlink(), f'Symlink: {name}')
        require(p.is_file() and p.resolve().is_relative_to(root), f'Missing or outside: {name}')
        return p

    data = json.loads(file(manifest).read_text(encoding='utf-8'))
    require(isinstance(data, dict) and isinstance(data['version'], str) and data['version'].strip(), 'version')
    require(isinstance(data['roles'], dict) and data['roles'], 'roles')
    entries = [file(data[k]) for k in ('start', 'decisions', 'changes')]
    entries.extend(file(p) for p in data['roles'].values())
    require(len(set(entries)) == len(entries), 'Separate entry points and ledgers required')
    for entry in entries:
        require(entry.read_text(encoding='utf-8').strip(), f'Empty: {entry}')
    features, non_ui, refs = (data[k] for k in ('features', 'non_ui', 'references'))
    require(all(isinstance(x, dict) for x in (features, non_ui, refs)) and features, 'feature map')
    require(strings(list(features.values())) and strings(list(non_ui.values())), 'Empty evidence')
    require(set(non_ui) <= set(features) and set(refs) == set(features) - set(non_ui), 'Feature scope')
    require(strings(data['active']), 'active inputs')
    active = set(data['active'])
    for path in active:
        file(path)
    for key, paths in refs.items():
        require(strings(paths) and paths and set(paths) <= active, f'Inactive reference: {key}')
    covered = set()
    require(isinstance(data['pages'], list), 'pages')
    for page in data['pages']:
        require(all(isinstance(page[k], str) and page[k].strip()
                    for k in ('menu', 'route', 'interaction')), 'Page detail')
        require(page['visual'] in active, f'Inactive visual: {page["menu"]}')
        ids = page['features']
        require(strings(ids) and ids and set(ids) <= set(refs), f'Page scope: {ids}')
        require(strings(page['acceptance']) and {features[k] for k in ids} == set(page['acceptance']),
                f'Acceptance mismatch: {ids}')
        covered.update(ids)
    require(covered == set(refs), f'Page gaps: {set(refs)-covered}')
    require(isinstance(data['rules'], list), 'rules')
    for rule in data['rules']:
        for k in ('files', 'forbidden'):
            require(strings(rule[k]) and rule[k], f'Empty scan {k}')
        for name in rule['files']:
            body = file(name).read_text(encoding='utf-8')
            for phrase in rule['forbidden']:
                require(phrase not in body, f'Obsolete phrase in {name}: {phrase}')
    if 'checksums' in data:
        index = file(data['checksums'])
        seen = set()
        for line in index.read_text(encoding='utf-8').splitlines():
            digest, name = line.split('  ', 1)
            require(name not in seen and re.fullmatch('[0-9a-f]{64}', digest), 'Malformed checksum')
            require(hashlib.sha256(file(name).read_bytes()).hexdigest() == digest, f'Drift: {name}')
            seen.add(name)
        actual = set()
        for p in root.rglob('*'):
            require(not p.is_symlink(), f'Symlink: {p}')
            if p.is_file() and p != index:
                actual.add(p.relative_to(root).as_posix())
        require(seen == actual and len(actual) == len({s.casefold() for s in actual}),
                f'Inventory mismatch: {seen ^ actual}')
    return dict(version=data['version'], roles=len(data['roles']), features=len(features),
                pages=len(data['pages']), non_ui=len(non_ui), inputs=len(active))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root')
    parser.add_argument('manifest')
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.root, args.manifest), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(f'Delivery check failed: {exc}', file=sys.stderr)
        sys.exit(1)
