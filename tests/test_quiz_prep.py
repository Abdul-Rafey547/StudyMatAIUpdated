"""
Phase 5 tests: quiz preparation (parsing, scoring, recommendations, endpoints). No network.
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from moodle import quiz_prep as qp

GOOD = json.dumps({"questions": [
    {"type": "mcq", "topic": "Plants", "difficulty": "easy", "question": "What makes glucose?",
     "options": ["Photosynthesis", "Respiration", "Digestion", "Osmosis"], "answer": "A", "explanation": "Plants use light."},
    {"type": "tf", "topic": "Plants", "difficulty": "easy", "question": "Chlorophyll is green.", "answer": "True", "explanation": "It is."},
    {"type": "short", "topic": "Cells", "difficulty": "medium", "question": "Name the powerhouse of the cell.",
     "answer": "The mitochondria produces energy", "explanation": "Mitochondria make ATP."},
    {"type": "mcq", "topic": "Bad", "question": "Only two options", "options": ["a", "b"], "answer": "A"},
    {"type": "weird", "question": "x", "answer": "y"},
]})


class QuizPrepTests(unittest.TestCase):
    def test_parse_drops_invalid_questions_and_strips_fences(self):
        qs = qp.parse_questions("```json\n" + GOOD + "\n```")
        self.assertEqual([q['type'] for q in qs], ['mcq', 'tf', 'short'])
        self.assertEqual([q['id'] for q in qs], [1, 2, 3])
        self.assertEqual(qp.parse_questions('not json'), [])
        self.assertEqual(qp.parse_questions(''), [])

    def test_public_questions_hide_answers(self):
        pub = qp.public_questions(qp.parse_questions(GOOD))
        self.assertTrue(all('answer' not in q and 'explanation' not in q for q in pub))

    def test_scoring_review_weak_topics_and_recommendations(self):
        qs = qp.parse_questions(GOOD)
        res = qp.score_attempt(qs, {1: 'A', 2: 'False', 3: 'mitochondria energy'})
        self.assertEqual((res['score'], res['total']), (2, 3))
        self.assertEqual(res['weak_topics'], ['Plants'])  # 1/2 correct = 50% < 60%
        wrong = [r for r in res['review'] if not r['is_correct']]
        self.assertEqual(wrong[0]['correct_answer'], 'True')
        self.assertEqual(wrong[0]['explanation'], 'It is.')
        self.assertTrue(any('Plants' in r for r in res['recommendations']))

    def test_perfect_and_blank_attempts(self):
        qs = qp.parse_questions(GOOD)
        perfect = qp.score_attempt(qs, {1: 'a', 2: 'true', 3: 'The mitochondria produces energy'})
        self.assertEqual(perfect['percent'], 100.0)
        self.assertEqual(perfect['weak_topics'], [])
        blank = qp.score_attempt(qs, {})
        self.assertEqual(blank['score'], 0)
        self.assertEqual(blank['review'][0]['your_answer'], None)

    def test_related_materials_ranked_and_text_required(self):
        res = [{'title': 'Cooking', 'extracted_text': 'pasta sauce'},
               {'title': 'Photosynthesis', 'extracted_text': 'chlorophyll photosynthesis plants'},
               {'title': 'Empty', 'extracted_text': ''}]
        out = qp.related_materials('Photosynthesis Quiz', 'plants and light', res)
        self.assertEqual(out[0]['title'], 'Photosynthesis')
        self.assertNotIn('Empty', [m['title'] for m in out])

    def test_topics_separate_facts_from_inferred(self):
        t = qp.important_topics('Q', 'Covers chapters 1-3', [{'title': 'Ch1'}])
        self.assertEqual(t['facts'], ['Covers chapters 1-3'])
        self.assertIn('Ch1', t['inferred'][0])


class QuizEndpointTests(unittest.TestCase):
    def setUp(self):
        from app import app
        from database.database import get_db_connection, init_db
        init_db()
        self.client = app.test_client()
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("INSERT INTO courses (course_name) VALUES ('P5TEST')")
        self.cid = c.lastrowid
        c.execute("""INSERT INTO tasks (course_id, type, title, description, moodle_url, time_limit_seconds, attempts_allowed)
                     VALUES (?, 'QUIZ', 'Photosynthesis Quiz', 'plants and light', 'http://x/q', 1800, 2)""", (self.cid,))
        self.tid = c.lastrowid
        c.execute("""INSERT INTO resources (course_id, title, resource_type, moodle_url, extracted_text)
                     VALUES (?, 'Photosynthesis Notes', 'PDF', 'http://x/p5test', '[Page 1]\nPlants use chlorophyll.')""", (self.cid,))
        conn.commit()
        conn.close()

    def tearDown(self):
        from database.database import get_db_connection
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("DELETE FROM practice_attempts WHERE task_id=?", (self.tid,))
        c.execute("DELETE FROM practice_quizzes WHERE task_id=?", (self.tid,))
        c.execute("DELETE FROM tasks WHERE task_id=?", (self.tid,))
        c.execute("DELETE FROM resources WHERE course_id=?", (self.cid,))
        c.execute("DELETE FROM courses WHERE course_id=?", (self.cid,))
        conn.commit()
        conn.close()

    def _provider(self, reply=GOOD, configured=True):
        p = mock.Mock()
        p.is_configured.return_value = configured
        p.model_name = 'fake-1'
        p.generate_response.return_value = reply
        return p

    def test_prep_overview(self):
        r = self.client.get(f'/api/quizzes/{self.tid}/prep').get_json()
        self.assertEqual(r['overview']['time_limit_seconds'], 1800)
        self.assertEqual(r['related_materials'][0]['title'], 'Photosynthesis Notes')
        self.assertIn('inferred', r['topics'])

    def test_full_flow_generate_submit_history(self):
        with mock.patch('api.quizzes.get_provider', return_value=self._provider()):
            g = self.client.post(f'/api/quizzes/{self.tid}/practice', json={'provider': 'openai'}).get_json()
        self.assertEqual(g['provider'], 'openai')
        self.assertEqual(len(g['questions']), 3)
        self.assertNotIn('answer', g['questions'][0])
        s = self.client.post(f"/api/quizzes/practice/{g['practice_id']}/submit",
                             json={'answers': {'1': 'B', '2': 'True', '3': ''}}).get_json()
        self.assertEqual(s['score'], 1)
        self.assertEqual(s['review'][0]['correct_answer'], 'A')
        self.assertTrue(s['recommendations'])
        h = self.client.get(f'/api/quizzes/{self.tid}/history').get_json()
        self.assertEqual(len(h['attempts']), 1)

    def test_no_provider_means_no_fabricated_quiz(self):
        with mock.patch('api.quizzes.get_provider', return_value=self._provider(configured=False)):
            r = self.client.post(f'/api/quizzes/{self.tid}/practice', json={'provider': 'openai'})
        self.assertEqual(r.status_code, 502)

    def test_unparseable_reply_rejected(self):
        with mock.patch('api.quizzes.get_provider', return_value=self._provider(reply='sorry')):
            r = self.client.post(f'/api/quizzes/{self.tid}/practice', json={'provider': 'openai'})
        self.assertEqual(r.status_code, 502)

    def test_unknown_quiz_404(self):
        self.assertEqual(self.client.get('/api/quizzes/999999/prep').status_code, 404)


if __name__ == '__main__':
    unittest.main()
