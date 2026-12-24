import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from check_delivery import verify


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for item in ('start','backend','frontend','decision','change','live','old'):
            (self.root / item).write_text(item)
        self.data = dict(version='1', start='start', roles=dict(ui='frontend', service='backend'),
                         decisions='decision', changes='change', features={'F1':'AC1','F2':'AC2'},
                         non_ui={'F2':'Scheduled task'}, active=['live'], references={'F1':['live']},
                         pages=[dict(menu='Library', route='/library', interaction='Create',
                                     visual='live', features=['F1'], acceptance=['AC1'])],
                         rules=[dict(files=['live'], forbidden=['publish subset'])])

    def check(self):
        (self.root/'manifest').write_text(json.dumps(self.data))
        return verify(self.root,'manifest')

    def test_complete(self):
        self.assertEqual(self.check()['features'], 2)

    def test_exists_but_unreachable(self):
        self.data['references']['F1'] = ['old']
        self.assertRaisesRegex(ValueError, 'Inactive reference', self.check)

    def test_page_gap(self):
        self.data['pages'] = []
        self.assertRaisesRegex(ValueError, 'Page gaps', self.check)

    def test_wrong_acceptance(self):
        self.data['pages'][0]['acceptance'] = ['AC2']
        self.assertRaisesRegex(ValueError, 'Acceptance mismatch', self.check)

    def test_mixed_records(self):
        self.data['changes'] = 'decision'
        self.assertRaisesRegex(ValueError, 'Separate', self.check)

    def test_stale_body(self):
        (self.root/'live').write_text('Archived notice\nButton: publish subset')
        self.assertRaisesRegex(ValueError, 'Obsolete', self.check)

    def test_path_escape(self):
        self.data['start'] = '../start'
        self.assertRaises(ValueError, self.check)

    def test_extra_file(self):
        self.check()
        self.data['checksums'] = 'hashes'
        (self.root/'manifest').write_text(json.dumps(self.data))
        (self.root/'hashes').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n'
                                                for p in self.root.iterdir()))
        self.check()
        (self.root/'temporary.html').write_text('test')
        self.assertRaisesRegex(ValueError, 'Inventory', self.check)


if __name__ == '__main__':
    unittest.main()
