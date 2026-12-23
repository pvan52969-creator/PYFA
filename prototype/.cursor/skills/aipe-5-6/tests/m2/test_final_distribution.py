"""Local source/member checks; no formal Candidate or lifecycle authority."""
import importlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from aipe_vnext_m2.packaging import distribution as dist, profiles

ROOT = Path(__file__).resolve().parents[2]


def refresh(root):
    meta = json.loads((root / dist.META).read_text())
    path = root / profiles.PROFILE
    value = json.loads(path.read_text())
    payload = profiles.content_identity(root, meta)
    value['Skill']['binding'].update({k: meta[k] for k in
        ('skill_id', 'version', 'main_entry', 'required_references', 'capabilities')})
    value['Docs']['binding'].update(version=meta['docs_version'], linked_skill_id=meta['skill_id'],
        linked_skill_version=meta['version'], required_docs=meta['current_docs'])
    for name in ('Skill', 'Candidate', 'Docs'):
        value[name]['binding']['payload_tree_identity'] = payload
    path.write_text(json.dumps(value, indent=2) + '\n')


class DistributionTests(unittest.TestCase):
    def test_current_identity_members_and_capabilities_without_package_authority(self):
        meta = dist.metadata(ROOT)
        self.assertEqual('aipe-5-2', meta['skill_id'])
        self.assertEqual('5.2.0-dev.1', meta['version'])
        self.assertEqual('CONSISTENT', dist.docs_check(ROOT)['status'])
        for item in meta['capabilities'].values():
            module, entry = item['entry'].split(':')
            value = importlib.import_module(module)
            for part in entry.split('.'):
                value = getattr(value, part)
            self.assertTrue(callable(value))
        rows = {r.path: r.sha256 for r in dist.selected_inventory(ROOT)}
        self.assertIn('references/aipe-5-2-development.md', rows)
        self.assertIn('contracts/schemas/AIPE_SUCCESSOR_DEFINITION_V1.yaml', rows)
        result = profiles.qualify(ROOT, meta)
        self.assertEqual('STRUCTURALLY_VALID', result['status'])
        self.assertFalse(result['formal_package_eligible'])
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'unauthorized.tar.gz'
            with self.assertRaises(profiles.ProfileRejected):
                dist.build_package(ROOT, output)
            self.assertFalse(output.exists())

    def test_old_identity_still_supported_and_unknown_identity_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'
            shutil.copytree(ROOT, root)
            meta = json.loads((root / dist.META).read_text())
            meta.update(skill_id='aipe-5-1', version='5.1.0-e3-b3.1', docs_version='5.1.0-e3-b3.1')
            (root / dist.META).write_text(json.dumps(meta, indent=2) + '\n')
            (root / 'VERSION').write_text(meta['version'] + '\n')
            for name in ('SKILL.md', 'agents/openai.yaml', *meta['current_docs']):
                path = root / name
                path.write_text(path.read_text().replace('aipe-5-2', 'aipe-5-1').replace('5.2.0-dev.1', meta['version']))
            refresh(root)
            self.assertEqual('aipe-5-1', dist.metadata(root)['skill_id'])
            self.assertFalse(profiles.qualify(root, meta)['formal_package_eligible'])
            meta['skill_id'] = 'unknown'
            (root / dist.META).write_text(json.dumps(meta))
            with self.assertRaisesRegex(ValueError, 'MAIN_ENTRY_MISMATCH'):
                dist.metadata(root)

    def test_source_drift_rejects_profile_without_mutating_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'
            shutil.copytree(ROOT, root)
            (root / 'docs/user.md').write_text((root / 'docs/user.md').read_text() + '\nDrift\n')
            with self.assertRaises(profiles.ProfileRejected):
                dist.metadata(root)
