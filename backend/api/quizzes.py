"""
StudyMate AI - Quizzes API Blueprint
"""
import json
from flask import Blueprint, request, jsonify
from config import Config
from ai.providers import get_provider
from ai import study_actions as sa
from moodle import quiz_prep as qp
from database.database import get_db_connection
from utils.logger import get_logger

logger = get_logger('studymate.api.quizzes')
quizzes_bp = Blueprint('quizzes', __name__)

@quizzes_bp.route('', methods=['GET'])
def get_quizzes():
    try:
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("""
            SELECT t.*, c.course_name
            FROM tasks t
            LEFT JOIN courses c ON t.course_id = c.course_id
            WHERE t.type = 'QUIZ'
            ORDER BY t.created_at DESC
        """)
        quizzes = [dict(row) for row in c.fetchall()]
        conn.close()
        return jsonify({"success": True, "quizzes": quizzes})
    except Exception as e:
        logger.error(f"Error fetching quizzes: {e}")
        return jsonify({"error": str(e)}), 500


def _load_quiz(c, task_id):
    c.execute("""SELECT t.*, c.course_name FROM tasks t LEFT JOIN courses c ON t.course_id = c.course_id
                 WHERE t.task_id = ? AND t.type = 'QUIZ'""", (task_id,))
    return c.fetchone()


def _course_materials(c, course_id):
    c.execute("SELECT resource_id, title, resource_type, extracted_text FROM resources WHERE course_id = ?",
              (course_id,))
    return [dict(r) for r in c.fetchall()]


@quizzes_bp.route('/<int:task_id>/prep', methods=['GET'])
def quiz_prep(task_id):
    """Quiz overview: Moodle metadata (facts) plus related course materials and inferred topics."""
    conn = get_db_connection()
    try:
        c = conn.cursor()
        quiz = _load_quiz(c, task_id)
        if not quiz:
            return jsonify({"error": "Quiz not found"}), 404
        mats = qp.related_materials(quiz['title'], quiz['description'] or '', _course_materials(c, quiz['course_id']))
        c.execute("SELECT attempt_id, practice_id, score, total, percent, weak_topics, created_at "
                  "FROM practice_attempts WHERE task_id = ? ORDER BY attempt_id DESC LIMIT 10", (task_id,))
        history = [dict(r) for r in c.fetchall()]
        return jsonify({
            "success": True,
            "overview": {
                "title": quiz['title'], "course": quiz['course_name'], "description": quiz['description'],
                "open_date": quiz['open_date'], "close_date": quiz['close_date'],
                "time_limit_seconds": quiz['time_limit_seconds'], "attempts_allowed": quiz['attempts_allowed'],
                "attempts_used": quiz['attempts_used'], "max_grade": quiz['max_grade'],
                "status": quiz['availability_status'], "submission_status": quiz['submission_status'],
                "grading_status": quiz['grading_status'], "url": quiz['moodle_url'],
            },
            "topics": qp.important_topics(quiz['title'], quiz['description'] or '', mats),
            "related_materials": [{"resource_id": m['resource_id'], "title": m['title']} for m in mats],
            "history": history,
        })
    finally:
        conn.close()


@quizzes_bp.route('/<int:task_id>/practice', methods=['POST'])
def generate_practice(task_id):
    """Generate a StudyMate practice quiz from related course materials (needs a working AI provider)."""
    data = request.get_json(silent=True) or {}
    difficulty = (data.get('difficulty') or 'medium').lower()
    counts = {'mcq': int(data.get('mcq', 5)), 'tf': int(data.get('tf', 3)), 'short': int(data.get('short', 2))}
    conn = get_db_connection()
    try:
        c = conn.cursor()
        quiz = _load_quiz(c, task_id)
        if not quiz:
            return jsonify({"error": "Quiz not found"}), 404
        pool = _course_materials(c, quiz['course_id'])
        wanted = data.get('resource_ids')
        mats = [m for m in pool if m['resource_id'] in wanted and (m['extracted_text'] or '').strip()] if wanted \
            else qp.related_materials(quiz['title'], quiz['description'] or '', pool)
        if not mats:
            return jsonify({"error": "No extracted course materials found for this course. Fetch content for a material first."}), 400

        query = f"{quiz['title']} {quiz['description'] or ''}"
        chunks = []
        for m in mats:
            for ch in sa.select_chunks(sa.chunk_with_refs(m['extracted_text']), query, max_chunks=2):
                chunks.append({'text': ch['text'], 'ref': f"{m['title']}" + (f", {ch['ref']}" if ch['ref'] else '')})
        context = sa.build_context(chunks[:4])
        prompt = qp.build_generation_prompt(quiz['title'], context, counts, difficulty)

        name = (data.get('provider') or Config.AI_PROVIDER or 'google').strip().lower()
        try:
            provider = get_provider(name, api_key=data.get('api_key'), model_name=data.get('model'))
            if not provider.is_configured():
                return jsonify({"error": f"Provider '{name}' is not configured (missing API key).", "provider": name}), 502
            reply = provider.generate_response(prompt, system_prompt=qp.SYSTEM_PROMPT)
        except Exception as e:
            logger.error(f"Practice quiz generation failed: {e}")
            return jsonify({"error": f"{name} request failed: {e}", "provider": name}), 502
        questions = qp.parse_questions(reply)
        if not questions:
            return jsonify({"error": "The AI response could not be turned into valid questions. Try again.", "provider": name}), 502

        model = getattr(provider, 'model_name', None)
        c.execute("""INSERT INTO practice_quizzes (task_id, resource_ids, difficulty, questions_json, provider, model)
                     VALUES (?, ?, ?, ?, ?, ?)""",
                  (task_id, json.dumps([m['resource_id'] for m in mats]), difficulty, json.dumps(questions), name, model))
        conn.commit()
        return jsonify({"success": True, "practice_id": c.lastrowid, "provider": name, "model": model,
                        "difficulty": difficulty, "questions": qp.public_questions(questions)})
    finally:
        conn.close()


@quizzes_bp.route('/practice/<int:practice_id>', methods=['GET'])
def get_practice(practice_id):
    conn = get_db_connection()
    try:
        c = conn.cursor()
        c.execute("SELECT * FROM practice_quizzes WHERE practice_id = ?", (practice_id,))
        row = c.fetchone()
        if not row:
            return jsonify({"error": "Practice quiz not found"}), 404
        return jsonify({"success": True, "practice_id": practice_id, "difficulty": row['difficulty'],
                        "provider": row['provider'], "model": row['model'],
                        "questions": qp.public_questions(json.loads(row['questions_json']))})
    finally:
        conn.close()


@quizzes_bp.route('/practice/<int:practice_id>/submit', methods=['POST'])
def submit_practice(practice_id):
    """Score a practice attempt, return review with explanations, weak topics and recommendations."""
    data = request.get_json(silent=True) or {}
    conn = get_db_connection()
    try:
        c = conn.cursor()
        c.execute("SELECT * FROM practice_quizzes WHERE practice_id = ?", (practice_id,))
        row = c.fetchone()
        if not row:
            return jsonify({"error": "Practice quiz not found"}), 404
        result = qp.score_attempt(json.loads(row['questions_json']), data.get('answers') or {})
        c.execute("""INSERT INTO practice_attempts (practice_id, task_id, score, total, percent, weak_topics, result_json)
                     VALUES (?, ?, ?, ?, ?, ?, ?)""",
                  (practice_id, row['task_id'], result['score'], result['total'], result['percent'],
                   json.dumps(result['weak_topics']), json.dumps(result)))
        conn.commit()
        result.update(success=True, attempt_id=c.lastrowid)
        return jsonify(result)
    finally:
        conn.close()


@quizzes_bp.route('/<int:task_id>/history', methods=['GET'])
def practice_history(task_id):
    conn = get_db_connection()
    try:
        c = conn.cursor()
        c.execute("SELECT attempt_id, practice_id, score, total, percent, weak_topics, created_at "
                  "FROM practice_attempts WHERE task_id = ? ORDER BY attempt_id DESC", (task_id,))
        return jsonify({"success": True, "attempts": [dict(r) for r in c.fetchall()]})
    finally:
        conn.close()
