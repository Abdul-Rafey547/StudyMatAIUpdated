"""
Phase 4 tests: study prompts, chunking with refs, grounded Q&A, classification, provider surfacing.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from ai import study_actions as sa


def long_doc(pages=6, words_per_page=400):
    return '\n\n'.join(f"[Page {i}]\n" + ' '.join(f'word{i}x{j}' for j in range(words_per_page))
                       for i in range(1, pages + 1))


class StudyActionTests(unittest.TestCase):
    def test_all_seven_actions_plus_guide_build_prompts(self):
        for action in sa.ACTIONS:
            p = sa.build_task_prompt(action, 'Doc', 'Topic', 'easy', False, 'What is X?')
            self.assertTrue(p)
        self.assertIn('Q:', sa.build_task_prompt('flashcards', 'Doc'))
        self.assertIn('options A-D', sa.build_task_prompt('mcqs', 'Doc', difficulty='difficult'))
        self.assertIn('difficult-difficulty', sa.build_task_prompt('practice', 'Doc', difficulty='difficult'))
        self.assertIn('very simple language', sa.build_task_prompt('explain', 'Doc', simple=True))
        self.assertNotIn('very simple', sa.build_task_prompt('explain', 'Doc', simple=False))

    def test_chunking_keeps_page_refs(self):
        chunks = sa.chunk_with_refs(long_doc(), max_words=900, overlap=50)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(c['ref'].startswith('Page') for c in chunks))
        self.assertRegex(chunks[0]['ref'], r'^Pages? 1')

    def test_short_doc_single_chunk(self):
        self.assertEqual(len(sa.chunk_with_refs('hello world')), 1)

    def test_retrieval_picks_relevant_chunk_in_document_order(self):
        text = long_doc(6) + '\n\n[Page 7]\n' + ('photosynthesis chlorophyll ' * 300)
        chunks = sa.chunk_with_refs(text, max_words=800, overlap=0)
        picked = sa.select_chunks(chunks, 'photosynthesis chlorophyll', max_chunks=1)
        self.assertEqual(len(picked), 1)
        self.assertIn('photosynthesis', picked[0]['text'])

    def test_context_labels_excerpts(self):
        ctx = sa.build_context([{'text': 'abc', 'ref': 'Page 2'}])
        self.assertIn('EXCERPT 1 (Page 2)', ctx)

    def test_grounded_prompt_requires_not_in_doc_message(self):
        self.assertIn(sa.NOT_IN_DOC, sa.GROUNDED_SYSTEM_PROMPT)

    def test_classification_parsing_and_heuristics(self):
        self.assertEqual(sa.parse_classification('I think: Lecture notes.'), 'Lecture notes')
        self.assertIsNone(sa.parse_classification('no idea'))
        self.assertEqual(sa.heuristic_classify('Assignment 1 Instructions.pdf'), 'Assignment instructions')
        self.assertEqual(sa.heuristic_classify('Week 3', resource_type='PPTX'), 'Course slides')
        self.assertEqual(sa.heuristic_classify('Misc file'), 'Other')


class StudyEndpointTests(unittest.TestCase):
    def setUp(self):
        from app import app
        from database.database import get_db_connection, init_db
        init_db()
        self.client = app.test_client()
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("INSERT INTO courses (course_name) VALUES ('P4TEST')")
        cid = c.lastrowid
        c.execute("""INSERT INTO resources (course_id, title, resource_type, moodle_url, extracted_text)
                     VALUES (?, 'Photosynthesis Notes', 'PDF', 'http://x/p4test', ?)""",
                  (cid, '[Page 1]\nPlants make glucose using chlorophyll and light.'))
        self.rid, self.cid = c.lastrowid, cid
        conn.commit()
        conn.close()

    def tearDown(self):
        from database.database import get_db_connection
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("DELETE FROM notes WHERE session_id IN (SELECT session_id FROM study_sessions WHERE resource_id=?)", (self.rid,))
        c.execute("DELETE FROM study_sessions WHERE resource_id=?", (self.rid,))
        c.execute("DELETE FROM resources WHERE resource_id=?", (self.rid,))
        c.execute("DELETE FROM courses WHERE course_id=?", (self.cid,))
        conn.commit()
        conn.close()

    def _fake_provider(self, reply='AI answer', configured=True, raises=None):
        p = mock.Mock()
        p.is_configured.return_value = configured
        p.display_name = 'Fake'
        p.model_name = 'fake-1'
        if raises:
            p.generate_response.side_effect = raises
        else:
            p.generate_response.return_value = reply
        return p

    def test_provider_and_model_surfaced(self):
        with mock.patch('api.resources.get_provider', return_value=self._fake_provider()):
            r = self.client.post('/api/resources/study', json={'resource_id': self.rid, 'action': 'flashcards', 'provider': 'openai'})
        body = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(body['provider'], 'openai')
        self.assertEqual(body['model'], 'fake-1')
        self.assertFalse(body['fallback_used'])
        self.assertEqual(body['sources'], ['Page 1'])

    def test_provider_failure_reports_fallback(self):
        with mock.patch('api.resources.get_provider', return_value=self._fake_provider(raises=RuntimeError('boom'))):
            r = self.client.post('/api/resources/study', json={'resource_id': self.rid, 'action': 'summarize', 'provider': 'openai'})
        body = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(body['fallback_used'])
        self.assertIn('boom', body['provider_error'])

    def test_ask_requires_question_and_provider(self):
        r = self.client.post('/api/resources/study', json={'resource_id': self.rid, 'action': 'ask'})
        self.assertEqual(r.status_code, 400)
        with mock.patch('api.resources.get_provider', return_value=self._fake_provider(configured=False)):
            r = self.client.post('/api/resources/study', json={'resource_id': self.rid, 'action': 'ask', 'question': 'Why?', 'provider': 'openai'})
        self.assertEqual(r.status_code, 502)  # never fabricate an answer without a model

    def test_ask_prompt_is_grounded(self):
        fake = self._fake_provider(reply=sa.NOT_IN_DOC)
        with mock.patch('api.resources.get_provider', return_value=fake):
            r = self.client.post('/api/resources/study', json={'resource_id': self.rid, 'action': 'ask', 'question': 'Who won the 1990 World Cup?', 'provider': 'openai'})
        self.assertEqual(r.status_code, 200)
        kwargs = fake.generate_response.call_args.kwargs
        self.assertIn(sa.NOT_IN_DOC, kwargs['system_prompt'])
        self.assertIn('Who won the 1990 World Cup?', fake.generate_response.call_args.args[0])

    def test_invalid_action_rejected(self):
        r = self.client.post('/api/resources/study', json={'resource_id': self.rid, 'action': 'bogus'})
        self.assertEqual(r.status_code, 400)

    def test_classify_stores_category(self):
        fake = self._fake_provider(reply='Lecture notes')
        with mock.patch('api.resources.get_provider', return_value=fake):
            r = self.client.post(f'/api/resources/classify/{self.rid}', json={'provider': 'openai'})
        body = r.get_json()
        self.assertEqual(body['classification'], 'Lecture notes')
        self.assertEqual(body['method'], 'ai')
        with mock.patch('api.resources.get_provider', return_value=self._fake_provider(configured=False)):
            r = self.client.post(f'/api/resources/classify/{self.rid}', json={})
        self.assertEqual(r.get_json()['method'], 'heuristic')


if __name__ == '__main__':
    unittest.main()
