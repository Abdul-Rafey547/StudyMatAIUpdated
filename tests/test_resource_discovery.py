"""
Phase 2 tests: Moodle resource discovery (mocked Moodle responses, temp SQLite DB).
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from moodle.resource_discovery import (
    classify_file, build_items_for_module, build_items_for_assignment)

BASE = 'https://moodle.test'


def file_entry(name, size=2048, modified=100, mime='application/pdf', path='/'):
    return {'type': 'file', 'filename': name, 'filepath': path, 'filesize': size,
            'fileurl': f'{BASE}/webservice/pluginfile.php/1/mod_resource/content/1/{name}',
            'timemodified': modified, 'mimetype': mime}


class DiscoveryTests(unittest.TestCase):
    def test_pdf_with_separate_label(self):
        label = {'modname': 'label', 'id': 10, 'instance': 1, 'name': 'Assignment'}
        res = {'modname': 'resource', 'id': 11, 'instance': 5, 'name': 'Assignment Instructions',
               'url': f'{BASE}/mod/resource/view.php?id=11', 'contents': [file_entry('Assignment Instructions.pdf')]}
        self.assertEqual(build_items_for_module(label, 2, BASE), [])
        items = build_items_for_module(res, 2, BASE)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it['resource_type'], 'PDF')
        self.assertEqual(it['file_name'], 'Assignment Instructions.pdf')
        self.assertTrue(it['direct_url'].endswith('Assignment%20Instructions.pdf') or 'Assignment Instructions.pdf' in it['direct_url'])
        self.assertEqual(it['moodle_resource_id'], '5')
        self.assertEqual(it['cmid'], 11)

    def test_extensionless_view_url_uses_real_filename(self):
        res = {'modname': 'resource', 'id': 12, 'instance': 6, 'name': 'Week 1',
               'url': f'{BASE}/mod/resource/view.php?id=12',
               'contents': [file_entry('week1.pptx', mime='application/vnd.openxmlformats-officedocument.presentationml.presentation')]}
        self.assertEqual(build_items_for_module(res, 2, BASE)[0]['resource_type'], 'PPTX')

    def test_classify_falls_back_to_mime(self):
        self.assertEqual(classify_file('download', 'application/pdf'), 'PDF')
        self.assertEqual(classify_file('notes.docx'), 'DOCX')
        self.assertEqual(classify_file('x.bin', 'application/octet-stream'), 'FILE')

    def test_folder_yields_one_item_per_file(self):
        folder = {'modname': 'folder', 'id': 20, 'instance': 7, 'name': 'Lectures',
                  'url': f'{BASE}/mod/folder/view.php?id=20',
                  'contents': [file_entry('a.pdf'), file_entry('b.docx', mime='application/msword')]}
        items = build_items_for_module(folder, 2, BASE)
        self.assertEqual([i['file_name'] for i in items], ['a.pdf', 'b.docx'])
        self.assertEqual(len({i['moodle_url'] for i in items}), 2)
        self.assertEqual(len({i['moodle_resource_id'] for i in items}), 2)

    def test_restricted_module_is_flagged_without_download_url(self):
        res = {'modname': 'resource', 'id': 13, 'instance': 8, 'name': 'Locked', 'uservisible': False,
               'availabilityinfo': 'Not available unless...', 'url': f'{BASE}/mod/resource/view.php?id=13',
               'contents': []}
        it = build_items_for_module(res, 2, BASE)[0]
        self.assertEqual(it['availability_status'], 'RESTRICTED')
        self.assertEqual(it['direct_url'], '')
        self.assertIn('Not available', it['availability_info'])

    def test_page_book_url(self):
        for modname, expected in (('page', 'PAGE'), ('book', 'BOOK'), ('url', 'URL')):
            mod = {'modname': modname, 'id': 30, 'instance': 9, 'name': 'X',
                   'url': f'{BASE}/mod/{modname}/view.php?id=30', 'contents': []}
            self.assertEqual(build_items_for_module(mod, 2, BASE)[0]['resource_type'], expected)

    def test_url_module_has_no_download_url(self):
        mod = {'modname': 'url', 'id': 31, 'instance': 10, 'name': 'Link',
               'url': f'{BASE}/mod/url/view.php?id=31',
               'contents': [{'type': 'url', 'fileurl': 'https://example.org/page'}]}
        it = build_items_for_module(mod, 2, BASE)[0]
        self.assertEqual(it['direct_url'], '')
        self.assertIn('https://example.org/page', it['description'])

    def test_assignment_intro_attachments(self):
        a = {'id': 4, 'name': 'Assignment 1', 'introattachments': [file_entry('brief.pdf')]}
        items = build_items_for_assignment(a, 2, BASE, cmid=40)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['module_type'], 'assign')
        self.assertEqual(items[0]['title'], 'Assignment 1 - brief.pdf')


class SyncTests(unittest.TestCase):
    def setUp(self):
        import database.database as dbm
        self.dbm = dbm
        self.orig = dbm.DATABASE_FILE
        self.tmp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
        self.tmp.close()
        dbm.DATABASE_FILE = self.tmp.name
        dbm.init_db()
        from moodle.moodle_scanner import MoodleScanner
        self.scanner = MoodleScanner(client=object())
        self.conn = dbm.get_db_connection()
        self.cur = self.conn.cursor()
        self.cur.execute("INSERT INTO courses (course_name) VALUES ('C1')")
        self.cid = self.cur.lastrowid

    def tearDown(self):
        self.conn.close()
        self.dbm.DATABASE_FILE = self.orig
        os.unlink(self.tmp.name)

    def _sync(self, text, modified, replace=False):
        return self.scanner._sync_resource_record(
            self.cur, course_id=self.cid, moodle_resource_id='5', title='T', resource_type='PDF',
            file_name='a.pdf', mime_type='application/pdf', file_size='1 KB', description='',
            moodle_url=f'{BASE}/mod/resource/view.php?id=11', direct_url='u',
            availability_status='AVAILABLE', extracted_text=text, is_scanned_image=0,
            replace_text=replace, extra={'file_modified': modified, 'extraction_status': 'Completed'})

    def test_dedup_on_repeat_scan(self):
        a = self._sync('hello', 100)
        b = self._sync('hello', 100)
        self.assertEqual(a, b)
        self.cur.execute("SELECT COUNT(*) FROM resources")
        self.assertEqual(self.cur.fetchone()[0], 1)

    def test_replaced_file_updates_record_and_drops_old_text(self):
        rid = self._sync('old text', 100)
        self.assertEqual(self._sync('', 200, replace=True), rid)
        self.cur.execute("SELECT extracted_text, file_modified FROM resources WHERE resource_id=?", (rid,))
        row = self.cur.fetchone()
        self.assertEqual(row['extracted_text'], '')
        self.assertEqual(row['file_modified'], 200)

    def test_existing_text_kept_when_unchanged(self):
        rid = self._sync('keep me', 100)
        self._sync('', 100)
        self.cur.execute("SELECT extracted_text FROM resources WHERE resource_id=?", (rid,))
        self.assertEqual(self.cur.fetchone()['extracted_text'], 'keep me')


if __name__ == '__main__':
    unittest.main()
