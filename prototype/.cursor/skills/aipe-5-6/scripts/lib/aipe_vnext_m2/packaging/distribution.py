"""Bounded AIPE distribution files and observable identities; no lifecycle authority."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile

from .identity import identity_inventory, identity_from_inventory, PROTECTED_IDENTITY_PROFILE

META = 'manifests/aipe-product.json'
DOCS = ('user', 'advanced', 'authority', 'lifecycle', 'examples')


def require(condition, reason):
    if not condition: raise ValueError(reason)


def sha(data): return hashlib.sha256(data).hexdigest()


def metadata(root):
    root = Path(root).resolve(strict=True)
    value = json.loads((root / META).read_text())
    require(value['format'] == 'AIPE_B3_PRODUCT_MAP_V1', 'PRODUCT_MAP_UNSUPPORTED')
    require(value['skill_id'] in {'aipe-5-1', 'aipe-5-2'} and value['main_entry'] == 'SKILL.md', 'MAIN_ENTRY_MISMATCH')
    require(value['version'] == (root / 'VERSION').read_text().strip(), 'VERSION_MAPPING_MISMATCH')
    require(value['docs_version'] == value['version'], 'DOCS_VERSION_MISMATCH')
    require('name: '+value['skill_id']+'\n' in (root / 'SKILL.md').read_text(), 'SKILL_ID_MISMATCH')
    require('$'+value['skill_id'] in (root / 'agents/openai.yaml').read_text(), 'UI_SKILL_ID_MISMATCH')
    required = ['SKILL.md', 'VERSION', 'agents/openai.yaml', META,
                *['docs/'+name+'.md' for name in DOCS],
                'manifests/aipe-profiles.json', 'examples/journeys.json',
                'references/e3-b1-interaction.md', 'references/e3-b2-compatibility-state.md',
                'references/m2-progression-policy.md', *value['required_references']]
    for name in required:
        path = root / name
        require(path.resolve().is_relative_to(root) and path.is_file(), 'REQUIRED_FILE_MISSING:'+name)
        require(not any(name == p or name.startswith(p+'/') for p in value['historical_not_shipped']),
                'CURRENT_REFERENCE_IS_HISTORICAL:'+name)
    for name in value['current_docs']:
        require(name in ['docs/'+n+'.md' for n in DOCS], 'CURRENT_DOC_NOT_DECLARED')
        require('Document status: CURRENT\nSkill version: '+value['docs_version'] in (root/name).read_text(),
                'CURRENT_DOC_VERSION_MISMATCH:'+name)
    require(len(value['current_docs']) == len(DOCS) and len(set(value['current_docs'])) == len(DOCS),
            'REQUIRED_DOCS_MISSING_OR_DUPLICATED')
    from .profiles import qualify
    qualify(root,value)
    return value


def selected_inventory(root, *, include_tests=True):
    root = Path(root).resolve(strict=True); meta = metadata(root)
    roots = set(meta['required_roots']) | ({'tests'} if include_tests else set())
    require(roots >= {'scripts', 'agents', 'references', 'docs', 'contracts', 'policies',
                     'graphs', 'compatibility', 'templates', 'tools'}, 'PACKAGE_ROOT_MISSING')
    for name in meta['required_roots']: require((root/name).is_dir(), 'PACKAGE_ROOT_MISSING:'+name)
    result = []
    for row in identity_inventory(root):
        p = Path(row.path)
        if PROTECTED_IDENTITY_PROFILE.excludes(p): continue
        if any(row.path == x or row.path.startswith(x+'/') for x in meta['historical_not_shipped']): continue
        included = (p.parts[0] in roots or row.path in {'SKILL.md', 'VERSION', META,
                    'manifests/aipe-profiles.json', 'examples/journeys.json'})
        if included:
            require(row.kind == 'F', 'PACKAGE_SYMLINK_UNSUPPORTED')
            require(p.name != 'SKILL.md' or row.path == 'SKILL.md', 'DUPLICATE_MAIN_ENTRY')
            result.append(row)
    return tuple(result)


def docs_check(root):
    root = Path(root).resolve(strict=True); meta = metadata(root)
    selected = {r.path for r in selected_inventory(root)}
    checked = []
    # Legacy references are immutable owner evidence; this checks the maintained entry graph.
    for name in ['SKILL.md', *meta['current_docs']]:
        source = root/name
        for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', source.read_text()):
            if '://' in target or target.startswith('#'): continue
            dest = (source.parent / target.split('#')[0]).resolve()
            require(dest.is_relative_to(root) and dest.is_file(), 'BROKEN_CURRENT_REFERENCE:'+target)
            rel = str(dest.relative_to(root))
            require(rel in selected, 'UNSHIPPED_CURRENT_REFERENCE:'+rel)
            checked.append(rel)
    require(len((root/'SKILL.md').read_text().splitlines()) <= 200, 'SKILL_CONTENT_BUDGET')
    return {'checked_refs': checked, 'status': 'CONSISTENT', 'execution_authorization': False}


def candidate_identity(root):
    rows = identity_inventory(Path(root))
    mapping = {r.path:r.sha256 for r in rows if not PROTECTED_IDENTITY_PROFILE.excludes(Path(r.path))}
    return {'algorithm': 'sorted-path-sha256-compact-json', 'file_count': len(mapping),
            'identity': sha(json.dumps(mapping,sort_keys=True,separators=(',',':')).encode())}


def build_package(root, output, *, include_tests=True, qualification=None):
    root = Path(root).resolve(strict=True); output = Path(output).resolve()
    require(not output.is_relative_to(root), 'PACKAGE_OUTPUT_MUST_BE_OUTSIDE_CANDIDATE')
    require(not output.exists(), 'PACKAGE_OUTPUT_EXISTS')
    meta = metadata(root); docs_check(root); rows = selected_inventory(root, include_tests=include_tests)
    from .profiles import qualify, ProfileRejected
    eligibility=qualify(root,meta,context=qualification,exact_candidate=candidate_identity(root)['identity'])
    if not eligibility['formal_package_eligible']:
        raise ProfileRejected('Candidate/Fixture/Runner','qualification','current external owner inputs',None,root,'MISSING_REQUIRED_FIELD')
    if not any(r.path==json.loads((root/'manifests/aipe-profiles.json').read_text())['Fixture/Runner']['binding']['runner_path'] for r in rows):
        raise ProfileRejected('Fixture/Runner','runner_path','included package member',None,root,'NOT_APPLICABLE')
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as archive:
        for row in rows:
            data = (root/row.path).read_bytes(); require(sha(data)==row.sha256, 'SOURCE_CHANGED')
            item = tarfile.TarInfo(meta['skill_id']+'/'+row.path); item.size=len(data); item.mode=0o644
            archive.addfile(item, io.BytesIO(data))
    content = gzip.compress(buffer.getvalue(), mtime=0)
    output.parent.mkdir(parents=True, exist_ok=True); output.write_bytes(content)
    return {'kind':'B3_PACKAGE_OBSERVATION', 'skill_id':meta['skill_id'], 'version':meta['version'],
            'source_candidate':candidate_identity(root), 'package_path':str(output),
            'package_sha256':sha(content), 'members':{r.path:r.sha256 for r in rows},
            'distribution_tree':identity_from_inventory(root,rows).__dict__,
            'optional_tests_included':include_tests, 'release_status':'NOT_EVALUATED',
            'execution_authorization':False, 'profile_eligibility':eligibility}


def verify_package(package, receipt):
    data = Path(package).read_bytes(); require(sha(data)==receipt['package_sha256'], 'PACKAGE_BYTES_MISMATCH')
    members = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        for item in archive.getmembers():
            p = Path(item.name)
            require(item.isfile() and not p.is_absolute() and '..' not in p.parts
                    and len(p.parts)>1 and p.parts[0]==receipt['skill_id'], 'INVALID_PACKAGE_MEMBER')
            rel = str(Path(*p.parts[1:])); require(rel not in members, 'DUPLICATE_PACKAGE_MEMBER')
            members[rel]=sha(archive.extractfile(item).read())
    require(members==receipt['members'], 'PACKAGE_MANIFEST_MISMATCH')
    return members


def identity_mapping(root, *, binding=None):
    """Read actual owner binding when supplied; serialized descriptors are not accepted."""
    root=Path(root).resolve(strict=True); meta=metadata(root)
    loaded=None
    if binding is not None:
        from aipe_vnext_m2.governance.runtime_activation import validate_production_quick_binding
        loaded=validate_production_quick_binding(binding).descriptor()
    from .identity import protected_baseline_identity
    tree=protected_baseline_identity(root)
    loaded_root=Path(__file__).resolve().parents[4]
    return {'skill':{'id':meta['skill_id'],'version':meta['version']},
            'candidate':candidate_identity(root), 'installed_or_source_tree':tree.__dict__,
            'package':'READ_PACKAGE_RECEIPT_BYTES_IDENTITY',
            'loaded_binding':loaded, 'loaded_module_root':str(loaded_root),
            'loaded_status':'UNKNOWN' if loaded is None else
                'MATCH' if loaded['skill_tree_hash']==tree.tree_hash and loaded['skill_root']==str(root)
                and loaded_root==root else 'MISMATCH',
            'docs':{'version':meta['docs_version'],'source':str(root/'docs')},
            'fixture_runner':'B2_PINNED_COMPATIBILITY_CONTRACT', 'execution_authorization':False}
