"""
StudyMate AI - study action prompts, chunking with page/section references, grounded Q&A,
and document classification. Pure functions (no network); providers are called by the API layer.
"""
import re
from typing import Dict, List, Optional

ACTIONS = ('summarize', 'explain', 'notes', 'flashcards', 'practice', 'mcqs', 'ask', 'guide')
DIFFICULTIES = ('easy', 'medium', 'difficult')

CATEGORIES = (
    'Assignment instructions', 'Lecture notes', 'Course slides', 'Reading material',
    'Textbook/chapter', 'Syllabus', 'Lab manual', 'Exam prep', 'Reference', 'Other',
)

NOT_IN_DOC = "This isn't covered in the document."

SYSTEM_PROMPT = (
    "You are StudyMate AI, an expert academic tutor. Base everything strictly on the provided "
    "document excerpts. Never invent facts, page numbers or quotes that are not in the excerpts."
)
GROUNDED_SYSTEM_PROMPT = (
    SYSTEM_PROMPT + f" If the answer is not in the excerpts, reply exactly: \"{NOT_IN_DOC}\" "
    "and briefly say what the document does cover. Cite page/slide/section markers when present."
)

_MARKER = re.compile(r'\[(Page|Slide|Table) (\d+)\]')


def _ref_for(text: str) -> str:
    nums = [int(m.group(2)) for m in _MARKER.finditer(text) if m.group(1) in ('Page', 'Slide')]
    kind = 'Slide' if '[Slide ' in text else 'Page'
    if not nums:
        return ''
    lo, hi = min(nums), max(nums)
    return f"{kind} {lo}" if lo == hi else f"{kind}s {lo}-{hi}"


def chunk_with_refs(text: str, max_words: int = 1200, overlap: int = 150) -> List[Dict[str, str]]:
    """Split on paragraph boundaries into ~max_words chunks, each tagged with its page/slide range."""
    paras = [p for p in re.split(r'\n\s*\n', text) if p.strip()]
    chunks: List[Dict[str, str]] = []
    cur: List[str] = []
    count = 0
    last_marker = ''
    for p in paras:
        m = _MARKER.search(p)
        if m and m.group(1) in ('Page', 'Slide'):
            last_marker = m.group(0)
        w = len(p.split())
        if cur and count + w > max_words:
            body = '\n\n'.join(cur)
            chunks.append({'text': body, 'ref': _ref_for(body)})
            tail = ' '.join(body.split()[-overlap:]) if overlap else ''
            cur, count = ([f"{last_marker}\n{tail}"] if tail and last_marker else ([tail] if tail else [])), len(tail.split())
        cur.append(p)
        count += w
    if cur:
        body = '\n\n'.join(cur)
        chunks.append({'text': body, 'ref': _ref_for(body)})
    return chunks or [{'text': text, 'ref': ''}]


def select_chunks(chunks: List[Dict[str, str]], query: str, max_chunks: int = 3) -> List[Dict[str, str]]:
    if len(chunks) <= max_chunks:
        return chunks
    terms = {t for t in re.findall(r'\w+', query.lower()) if len(t) > 2}
    scored = []
    for i, ch in enumerate(chunks):
        low = ch['text'].lower()
        scored.append((sum(low.count(t) for t in terms), -i, ch))
    best = sorted(scored, key=lambda x: (x[0], x[1]), reverse=True)[:max_chunks]
    return [c for _, _, c in sorted(best, key=lambda x: -x[1])]  # keep document order


def build_context(chunks: List[Dict[str, str]]) -> str:
    parts = []
    for i, ch in enumerate(chunks, 1):
        label = f"EXCERPT {i}" + (f" ({ch['ref']})" if ch.get('ref') else '')
        parts.append(f"--- {label} ---\n{ch['text']}")
    return '\n\n'.join(parts)


def build_task_prompt(action: str, doc_title: str, topic: str = '', difficulty: str = 'medium',
                      simple: bool = False, question: str = '') -> str:
    focus = topic or doc_title
    diff = difficulty if difficulty in DIFFICULTIES else 'medium'
    prompts = {
        'summarize': f"Write a structured summary of '{doc_title}': an overview sentence, then headed sections with bullet points, then 3-5 key takeaways.",
        'explain': f"Explain '{focus}' step by step using only '{doc_title}'. Include an example from the text."
                   + (" Use very simple language, short sentences and everyday analogies, as if teaching a beginner." if simple else ""),
        'notes': f"Create structured revision notes from '{doc_title}': hierarchical bullets, key terms with definitions, and formulas or steps where present.",
        'flashcards': f"Create 10 flashcards on '{focus}'. Format each as:\nQ: <question>\nA: <short answer>",
        'practice': f"Create 6 {diff}-difficulty practice questions on '{focus}' (short answer or conceptual). For each give: Difficulty, Question, Model answer, Explanation.",
        'mcqs': f"Create 5 {diff}-difficulty multiple-choice questions on '{focus}'. For each: Question, options A-D, Correct answer, Difficulty, Explanation.",
        'guide': f"Create an exam revision guide for '{doc_title}': key definitions, important points, common pitfalls, and a final checklist.",
        'ask': f"Answer this question using only the excerpts: {question}",
    }
    prompt = prompts.get(action, prompts['summarize'])
    if topic and action not in ('explain', 'ask'):
        prompt += f"\nFocus area: {topic}"
    return prompt


def build_full_prompt(action: str, doc_title: str, context: str, task: str) -> str:
    return (f"Document title: {doc_title}\nAction: {action.upper()}\n\n"
            f"=== DOCUMENT EXCERPTS ===\n{context}\n=== END EXCERPTS ===\n\n"
            f"Task: {task}\nUse clear headings and bullet points. Reference page/slide markers where available.")


# --- Classification -------------------------------------------------------------------------

_HEURISTICS = (
    ('Assignment instructions', ('assignment', 'coursework', 'brief', 'submission deadline', 'marking criteria')),
    ('Syllabus', ('syllabus', 'course outline', 'learning outcomes', 'grading policy')),
    ('Lab manual', ('lab manual', 'laboratory', 'lab ', 'experiment')),
    ('Exam prep', ('past paper', 'exam', 'revision', 'practice questions', 'mock')),
    ('Course slides', ('slide', 'ppt', 'lecture slides')),
    ('Lecture notes', ('lecture', 'notes', 'week ')),
    ('Textbook/chapter', ('chapter', 'textbook', 'isbn')),
    ('Reading material', ('reading', 'article', 'paper', 'journal')),
    ('Reference', ('reference', 'cheat sheet', 'documentation', 'manual')),
)


def heuristic_classify(title: str, filename: str = '', description: str = '', text: str = '',
                       resource_type: str = '') -> str:
    hay = f"{title} {filename} {description} {(text or '')[:1500]}".lower()
    if (resource_type or '').upper() == 'PPTX':
        return 'Course slides'
    for cat, words in _HEURISTICS:
        if any(w in hay for w in words):
            return cat
    return 'Other'


def build_classification_prompt(title: str, filename: str, description: str, text: str) -> str:
    return (f"Classify this course document into exactly one category from: {', '.join(CATEGORIES)}.\n"
            f"Title: {title}\nFilename: {filename}\nDescription: {description[:300]}\n"
            f"Content start: {(text or '')[:1200]}\n\nReply with the category name only.")


def parse_classification(response: str) -> Optional[str]:
    low = (response or '').strip().lower()
    for cat in CATEGORIES:
        if cat.lower() in low:
            return cat
    return None
