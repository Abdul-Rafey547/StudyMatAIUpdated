"""
StudyMate AI - Quiz preparation helpers (pure functions).
StudyMate only prepares students with its OWN practice questions. It never reads or reproduces
protected Moodle quiz questions/answers.
"""
import json
import re
from typing import Any, Dict, List, Optional

TYPES = ('mcq', 'tf', 'short')
LETTERS = 'ABCD'

SYSTEM_PROMPT = (
    "You are StudyMate AI, an exam-preparation tutor. Write practice questions strictly from the "
    "provided course material excerpts. Do not claim to know the real quiz questions. "
    "Reply with JSON only, no markdown fences."
)


def related_materials(quiz_title: str, quiz_description: str, resources: List[Dict[str, Any]],
                      limit: int = 3) -> List[Dict[str, Any]]:
    """Rank same-course resources that have extracted text by keyword overlap with the quiz metadata."""
    terms = {t for t in re.findall(r'[a-z0-9]{3,}', f"{quiz_title} {quiz_description}".lower())
             if t not in {'quiz', 'the', 'and', 'for', 'with', 'week', 'test'}}
    scored = []
    for r in resources:
        if not (r.get('extracted_text') or '').strip():
            continue
        hay = f"{r.get('title', '')} {(r.get('extracted_text') or '')[:4000]}".lower()
        scored.append((sum(1 for t in terms if t in hay), r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in scored[:limit]]


def important_topics(quiz_title: str, quiz_description: str, materials: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Separate facts from Moodle metadata and suggestions inferred from related materials."""
    facts = []
    if quiz_description.strip():
        facts.append(quiz_description.strip()[:500])
    inferred = []
    for m in materials:
        inferred.append(f"{m.get('title')} (related course material)")
    return {'facts': facts, 'inferred': inferred,
            'note': "Facts come from the Moodle quiz page. Suggested topics are inferred from your course materials, not from the real quiz."}


def build_generation_prompt(quiz_title: str, context: str, counts: Dict[str, int], difficulty: str) -> str:
    return (
        f"Create a practice quiz to prepare for '{quiz_title}'.\n"
        f"Difficulty: {difficulty}. Include exactly {counts.get('mcq', 5)} multiple-choice, "
        f"{counts.get('tf', 3)} true/false and {counts.get('short', 2)} short-answer questions.\n"
        "Return JSON: {\"questions\":[{\"type\":\"mcq|tf|short\",\"topic\":\"...\",\"difficulty\":\"easy|medium|difficult\","
        "\"question\":\"...\",\"options\":[\"...\",\"...\",\"...\",\"...\"] (mcq only),"
        "\"answer\":\"A-D letter for mcq, True/False for tf, model answer for short\","
        "\"explanation\":\"...\"}]}\n\n=== COURSE MATERIAL ===\n" + context + "\n=== END ==="
    )


def parse_questions(text: str) -> List[Dict[str, Any]]:
    """Parse and validate model output. Invalid questions are dropped, never repaired by guessing."""
    if not text:
        return []
    cleaned = re.sub(r'^```(?:json)?|```$', '', text.strip(), flags=re.M).strip()
    start, end = cleaned.find('{'), cleaned.rfind('}')
    if start < 0 or end < 0:
        return []
    try:
        data = json.loads(cleaned[start:end + 1])
    except ValueError:
        return []
    out = []
    for raw in data.get('questions', []) if isinstance(data, dict) else []:
        qtype = str(raw.get('type', '')).lower()
        q = str(raw.get('question', '')).strip()
        ans = str(raw.get('answer', '')).strip()
        if qtype not in TYPES or not q or not ans:
            continue
        item = {'type': qtype, 'question': q, 'topic': str(raw.get('topic') or 'General').strip(),
                'difficulty': str(raw.get('difficulty') or 'medium').lower(),
                'explanation': str(raw.get('explanation') or '').strip()}
        if qtype == 'mcq':
            opts = [str(o).strip() for o in (raw.get('options') or [])][:4]
            letter = ans[:1].upper()
            if len(opts) != 4 or letter not in LETTERS:
                continue
            item.update(options=opts, answer=letter)
        elif qtype == 'tf':
            low = ans.lower()
            if low not in ('true', 'false'):
                continue
            item['answer'] = 'True' if low == 'true' else 'False'
        else:
            item['answer'] = ans
        out.append(item)
    for i, q in enumerate(out, 1):
        q['id'] = i
    return out


def public_questions(questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What the quiz taker sees before submitting (no answers or explanations)."""
    return [{k: v for k, v in q.items() if k not in ('answer', 'explanation')} for q in questions]


def _short_correct(expected: str, given: str) -> bool:
    keys = {w for w in re.findall(r'[a-z0-9]{4,}', expected.lower())}
    if not keys:
        return given.strip().lower() == expected.strip().lower()
    hit = sum(1 for k in keys if k in given.lower())
    return hit / len(keys) >= 0.6


def score_attempt(questions: List[Dict[str, Any]], answers: Dict[Any, Any]) -> Dict[str, Any]:
    answers = {str(k): v for k, v in (answers or {}).items()}
    review, topic_stats = [], {}
    correct_n = 0
    for q in questions:
        given = str(answers.get(str(q['id']), '') or '').strip()
        if q['type'] == 'short':
            ok = bool(given) and _short_correct(q['answer'], given)
        else:
            ok = given.lower() == q['answer'].lower()
        correct_n += ok
        t = topic_stats.setdefault(q['topic'], {'correct': 0, 'total': 0})
        t['total'] += 1
        t['correct'] += ok
        review.append({'id': q['id'], 'question': q['question'], 'type': q['type'], 'topic': q['topic'],
                       'your_answer': given or None, 'correct_answer': q['answer'], 'is_correct': ok,
                       'explanation': q.get('explanation', ''),
                       'grading': 'approximate keyword match' if q['type'] == 'short' else 'exact'})
    total = len(questions)
    weak = sorted([t for t, s in topic_stats.items() if s['correct'] / s['total'] < 0.6],
                  key=lambda t: topic_stats[t]['correct'] / topic_stats[t]['total'])
    return {'score': correct_n, 'total': total,
            'percent': round(100 * correct_n / total, 1) if total else 0.0,
            'review': review, 'weak_topics': weak, 'topic_breakdown': topic_stats,
            'recommendations': recommendations(weak, review)}


def recommendations(weak_topics: List[str], review: List[Dict[str, Any]]) -> List[str]:
    if not review:
        return []
    if not weak_topics:
        return ["Strong result. Retake with a harder difficulty or a different material to confirm."]
    recs = [f"Revise '{t}' and retry questions on it." for t in weak_topics]
    missed = [r['question'] for r in review if not r['is_correct']][:3]
    if missed:
        recs.append("Re-read the explanations for the questions you missed, then generate a new practice quiz.")
    return recs
