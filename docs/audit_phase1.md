# Phase 1 Audit (Moodle MVP)

Legend: OK = working, PARTIAL, BROKEN, MISSING

## Backend
- Moodle client (`backend/moodle/moodle_client.py`): OK for courses, contents, assignments, quizzes, resources, pages, books, token kept in backend. PARTIAL: no folder/URL/label calls, no assignment `introattachments` use.
- Scanner resources (`moodle_scanner.py` step 5): PARTIAL. Only `get_resources`; takes `contentfiles[0]` only (multi-file lost); pages/books/folders/URLs never scanned though client has `get_pages`/`get_books`; type chosen from extension/mime only; `moodle_url` is the dedupe key (UNIQUE) so a replaced file keeps stale text.
- Extraction (`_extract_resource_text`): PARTIAL. PDF/DOCX paragraphs/TXT only. MISSING: DOCX tables, PPTX, HTM, password-protected detection, status field, file hash.
- DB (`schema.sql`, `database.py`): PARTIAL. `resources` has no content hash, activity id, cmid, extraction status or AI classification columns; `init_db` has safe ALTER migrations to extend.
- API (`resources.py`): OK for sync/list/get/process/study/fetch-content; study chunking exists (`_chunk_text`). PARTIAL: verify the 7 study actions, provider surfacing, grounded Q&A message.
- Quizzes (`moodle_client.get_quizzes`, `quiz_parser.py`): PARTIAL. Metadata fetch exists; no prep area or interactive practice quiz.

## Extension
- Dashboard (`extension/dashboard/`): PARTIAL. Needs Study Materials cards and Quiz Preparation view per spec.

## Tests / Config
- `tests/test_resource_scanner.py`, `test_moodle_api.py`: exist, need new cases for folders, labels, replacement, extraction statuses.
- `requirements.txt`: missing `python-pptx`, optional `pdfplumber`.

## Plan
Phase 2: new resource scanner using `core_course_get_contents` modules (resource, folder, page, book, url, assign intro files, quiz), multi-file, cmid/activity ids, stable dedupe keys.
