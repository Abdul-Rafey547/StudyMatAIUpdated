"""
StudyMate AI - Document text extraction.
extract_document(data, resource_type, filename) -> ExtractionResult
Statuses: Completed, Failed, OCR required, Unsupported format (Pending/Processing are set by callers).
Never fabricates content: empty extraction is reported, not filled in.
"""
import hashlib
import io
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Optional

try:
    import pypdf
except ImportError:  # pragma: no cover
    pypdf = None
try:
    import docx
except ImportError:  # pragma: no cover
    docx = None
try:
    from pptx import Presentation
except ImportError:  # pragma: no cover
    Presentation = None

COMPLETED = 'Completed'
FAILED = 'Failed'
OCR_REQUIRED = 'OCR required'
UNSUPPORTED = 'Unsupported format'


@dataclass
class ExtractionResult:
    text: str
    status: str
    error: str = ''
    content_hash: str = ''
    pages: int = 0

    @property
    def is_scanned(self) -> int:
        return 1 if self.status == OCR_REQUIRED else 0


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_text(text: str) -> str:
    """Normalize whitespace and drop lines repeated on most pages (headers/footers); keep paragraphs."""
    text = text.replace('\x00', '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[ \t\f\v]+', ' ', text)
    text = re.sub(r' *\n *', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _strip_repeated_lines(pages):
    """Remove short lines that appear on >=60% of pages (running headers/footers), needs 3+ pages."""
    if len(pages) < 3:
        return pages
    counts = {}
    for p in pages:
        for line in {l.strip() for l in p.split('\n') if l.strip()}:
            counts[line] = counts.get(line, 0) + 1
    limit = 0.6 * len(pages)
    repeated = {l for l, n in counts.items() if n >= limit and len(l) <= 80
                and not re.fullmatch(r'\[?page \d+\]?', l, re.I)}
    return ['\n'.join(l for l in p.split('\n') if l.strip() not in repeated) for p in pages]


def _pdf(data: bytes) -> ExtractionResult:
    if pypdf is None:
        return ExtractionResult('', UNSUPPORTED, 'pypdf is not installed')
    reader = pypdf.PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            if reader.decrypt('') == 0:
                return ExtractionResult('', FAILED, 'PDF is password-protected')
        except Exception:
            return ExtractionResult('', FAILED, 'PDF is password-protected')
    raw_pages = [(page.extract_text() or '').strip() for page in reader.pages]
    total = len(raw_pages)
    if total == 0:
        return ExtractionResult('', FAILED, 'PDF has no pages')
    raw_pages = _strip_repeated_lines(raw_pages)
    out = [f"[Page {i + 1}]\n{clean_text(t)}" for i, t in enumerate(raw_pages) if t.strip()]
    if not out:
        return ExtractionResult('', OCR_REQUIRED, 'No selectable text (scanned or image-only PDF)', pages=total)
    return ExtractionResult('\n\n'.join(out), COMPLETED, pages=total)


def _docx(data: bytes) -> ExtractionResult:
    if docx is None:
        return ExtractionResult('', UNSUPPORTED, 'python-docx is not installed')
    document = docx.Document(io.BytesIO(data))
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for ti, table in enumerate(document.tables, 1):
        rows = []
        for row in table.rows:
            cells = [c.text.strip().replace('\n', ' ') for c in row.cells]
            if any(cells):
                rows.append(' | '.join(cells))
        if rows:
            parts.append(f"[Table {ti}]\n" + '\n'.join(rows))
    text = clean_text('\n\n'.join(parts))
    if not text:
        return ExtractionResult('', FAILED, 'Document contains no text')
    return ExtractionResult(text, COMPLETED)


def _pptx(data: bytes) -> ExtractionResult:
    if Presentation is None:
        return ExtractionResult('', UNSUPPORTED, 'python-pptx is not installed')
    prs = Presentation(io.BytesIO(data))
    slides = []
    for i, slide in enumerate(prs.slides, 1):
        lines = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                lines.extend(p.text for p in shape.text_frame.paragraphs if p.text.strip())
            if getattr(shape, 'has_table', False) and shape.has_table:
                for row in shape.table.rows:
                    lines.append(' | '.join(c.text.strip() for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(f"Notes: {notes}")
        if lines:
            slides.append(f"[Slide {i}]\n" + '\n'.join(lines))
    text = clean_text('\n\n'.join(slides))
    if not text:
        return ExtractionResult('', FAILED, 'Presentation contains no text', pages=len(prs.slides))
    return ExtractionResult(text, COMPLETED, pages=len(prs.slides))


class _TextHTML(HTMLParser):
    BLOCK = {'p', 'div', 'br', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'section', 'article'}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextHTML()
    parser.feed(html)
    return clean_text(''.join(parser.parts))


def _decode(data: bytes) -> str:
    for enc in ('utf-8-sig', 'utf-16'):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode('latin-1', errors='ignore')


def extract_document(data: Optional[bytes], resource_type: str, filename: str = '') -> ExtractionResult:
    if not data:
        return ExtractionResult('', FAILED, 'File could not be downloaded or is empty')
    digest = sha256(data)
    rtype = (resource_type or '').upper()
    if rtype in ('FILE', '') and filename:
        ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
        rtype = {'pdf': 'PDF', 'docx': 'DOCX', 'pptx': 'PPTX', 'txt': 'TXT',
                 'htm': 'HTML', 'html': 'HTML'}.get(ext, rtype)
    try:
        if rtype == 'PDF':
            res = _pdf(data)
        elif rtype in ('DOCX', 'DOC'):
            res = _docx(data)
        elif rtype in ('PPTX', 'PPT'):
            res = _pptx(data)
        elif rtype == 'TXT':
            text = clean_text(_decode(data))
            res = ExtractionResult(text, COMPLETED if text else FAILED, '' if text else 'File is empty')
        elif rtype in ('HTML', 'PAGE'):
            text = html_to_text(_decode(data))
            res = ExtractionResult(text, COMPLETED if text else FAILED, '' if text else 'Page has no text')
        else:
            res = ExtractionResult('', UNSUPPORTED, f'Unsupported format: {rtype or "unknown"}')
    except Exception as e:  # corrupt/invalid file
        res = ExtractionResult('', FAILED, f'Could not read file: {type(e).__name__}')
    res.content_hash = digest
    return res
