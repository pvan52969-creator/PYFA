"""Thin Host reader controls. Synthetic metadata is not qualification proof."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from aipe_vnext_m2.production.host_context import _collect_test_metadata, reread_current_context
from aipe_vnext_m2.production.role_authority import AuthorityRejected


class HostFactsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.context=str(uuid.uuid4());self.path=self.root/'metadata.jsonl'
        self.environment=patch.dict(os.environ,{'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE':'1',
            'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT':str(self.root/'registry')})
        self.environment.start()

    def tearDown(self):self.environment.stop();self.temp.cleanup()

    def metadata(self,origin='agent_created_thread',**changes):
        meta={'id':self.context,'session_id':self.context,'thread_source':origin,
            'originator':'codex_work_desktop',**changes}
        self.path.write_text(json.dumps({'type':'session_meta','payload':meta})+'\n')

    def test_actual_origin_is_preserved_and_never_qualifies(self):
        for origin in ('user','agent_created_thread'):
            self.metadata(origin);facts=_collect_test_metadata(self.path,self.context)
            self.assertEqual(origin,facts['actual_origin']);self.assertTrue(facts['synthetic'])
            self.assertFalse(facts['current_execution_binding']);self.assertFalse(facts['role_issued'])
            self.assertFalse(facts['execution_authorization']);self.assertFalse(facts['Human_observation'])
            self.assertEqual('NOT_EVALUATED',facts['qualification'])

    def test_unknown_origin_or_wrong_identity_is_refused(self):
        for changes in ({'origin':'imported_chat'},{'session_id':'foreign'}):
            self.metadata(**changes)
            with self.assertRaisesRegex(AuthorityRejected,'PLATFORM_CONTEXT_NOT_VERIFIED'):
                _collect_test_metadata(self.path,self.context)

    def test_synthetic_facts_cannot_be_real_current_proposal(self):
        self.metadata();facts=_collect_test_metadata(self.path,self.context)
        with self.assertRaisesRegex(AuthorityRejected,'REAL_CURRENT_PLATFORM_PROPOSAL_REQUIRED'):
            reread_current_context(facts)

    def test_unregistered_synthetic_source_is_refused(self):
        self.metadata()
        with patch.dict(os.environ,{'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE':'0'}):
            with self.assertRaisesRegex(AuthorityRejected,'NOT_AUTHORIZED'):
                _collect_test_metadata(self.path,self.context)

    def test_symlink_or_truncated_metadata_is_refused(self):
        self.metadata();linked=self.root/'link.jsonl';linked.symlink_to(self.path)
        with self.assertRaisesRegex(AuthorityRejected,'SOURCE_INVALID'):
            _collect_test_metadata(linked,self.context)
        self.path.write_text('{')
        with self.assertRaisesRegex(AuthorityRejected,'BOUNDED_INPUT_REQUIRED'):
            _collect_test_metadata(self.path,self.context)


if __name__=='__main__':unittest.main()
