import json
import tempfile
import unittest
from pathlib import Path
from publication import active, withdraw, prepare_site

class PublicationTest(unittest.TestCase):
    def test_withdrawal_preserves_archive_and_excludes_images(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            records=[]
            for n in ('12345','54321'):
                w=dict(id=n,code=int(n),full=f'photographs/full/{n}.jpg',thumb=f'photographs/thumbnails/{n}.jpg',width=10,height=10,alt='test')
                records.append(w)
                for kind in ('full','thumb'):
                    p=root/w[kind];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'image')
            archive=root/'archive.json';archive.write_text(json.dumps(records));original=archive.read_bytes()
            (root/'withdrawn_ids.json').write_text('["99999"]')
            with self.assertRaises(ValueError): withdraw('99990',root)
            withdraw('12345',root);withdraw('12345',root)
            self.assertEqual(archive.read_bytes(),original)
            self.assertEqual([w['id'] for w in active(records,root)],['54321'])
            with self.assertRaises(ValueError): withdraw('54321',root)
            site=root/'_site';site.mkdir()
            (site/'index.html').write_text('<figure class="still"><a data-work="12345"><img src="photographs/full/12345.jpg"></a></figure>')
            prepare_site(root)
            self.assertIn('54321',(site/'index.html').read_text())
            for kind in ('full','thumb'):
                self.assertTrue((root/records[0][kind]).exists())
                self.assertFalse((site/records[0][kind]).exists())
                self.assertTrue((site/records[1][kind]).exists())
