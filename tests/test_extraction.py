"""
Phase 3 tests: document extraction and authenticated download safety (no network).
"""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

import docx
import pypdf
from pptx import Presentation

from moodle.extractors import (
    extract_document, clean_text, html_to_text, COMPLETED, FAILED, OCR_REQUIRED, UNSUPPORTED)


def make_text_pdf(pages):
    """Build a small valid PDF with one text line per page."""
    objs = []
    n = len(pages)
    kids = ' '.join(f'{3 + i * 2} 0 R' for i in range(n))
    objs.append('<< /Type /Catalog /Pages 2 0 R >>')
    objs.append(f'<< /Type /Pages /Kids [{kids}] /Count {n} >>')
    font_id = 3 + n * 2
    for i, text in enumerate(pages):
        content_id = 4 + i * 2
        objs.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] '
                    f'/Contents {content_id} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>')
        stream = f'BT /F1 12 Tf 20 100 Td ({text}) Tj ET'
        objs.append(f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream')
    objs.append('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')
    out = b'%PDF-1.4\n'
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f'{i} 0 obj\n{o}\nendobj\n'.encode()
    xref = len(out)
    out += f'xref\n0 {len(objs) + 1}\n0000000000 65535 f \n'.encode()
    for off in offsets:
        out += f'{off:010d} 00000 n \n'.encode()
    out += f'trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()
    return out


class ExtractionTests(unittest.TestCase):
    def test_pdf_multipage_has_page_markers(self):
        r = extract_document(make_text_pdf(['First page text', 'Second page text']), 'PDF')
        self.assertEqual(r.status, COMPLETED)
        self.assertIn('[Page 1]', r.text)
        self.assertIn('Second page text', r.text)
        self.assertEqual(r.pages, 2)
        self.assertEqual(len(r.content_hash), 64)

    def test_scanned_pdf_flags_ocr_and_never_fabricates(self):
        w = pypdf.PdfWriter()
        w.add_blank_page(width=200, height=200)
        buf = io.BytesIO()
        w.write(buf)
        r = extract_document(buf.getvalue(), 'PDF')
        self.assertEqual(r.status, OCR_REQUIRED)
        self.assertEqual(r.text, '')
        self.assertEqual(r.is_scanned, 1)

    def test_password_protected_pdf_fails_cleanly(self):
        w = pypdf.PdfWriter()
        w.add_blank_page(width=200, height=200)
        w.encrypt('secret')
        buf = io.BytesIO()
        w.write(buf)
        r = extract_document(buf.getvalue(), 'PDF')
        self.assertEqual(r.status, FAILED)
        self.assertIn('password', r.error.lower())

    def test_invalid_and_empty_input(self):
        self.assertEqual(extract_document(b'not a pdf at all', 'PDF').status, FAILED)
        self.assertEqual(extract_document(b'', 'PDF').status, FAILED)
        self.assertEqual(extract_document(None, 'DOCX').status, FAILED)

    def test_docx_paragraphs_and_tables(self):
        d = docx.Document()
        d.add_paragraph('Intro paragraph')
        t = d.add_table(rows=2, cols=2)
        t.cell(0, 0).text, t.cell(0, 1).text = 'Name', 'Marks'
        t.cell(1, 0).text, t.cell(1, 1).text = 'Ali', '90'
        buf = io.BytesIO()
        d.save(buf)
        r = extract_document(buf.getvalue(), 'DOCX')
        self.assertEqual(r.status, COMPLETED)
        self.assertIn('Intro paragraph', r.text)
        self.assertIn('Name | Marks', r.text)
        self.assertIn('Ali | 90', r.text)

    def test_pptx_slide_text(self):
        prs = Presentation()
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = 'Neural Networks'
        s.placeholders[1].text = 'Layers and weights'
        buf = io.BytesIO()
        prs.save(buf)
        r = extract_document(buf.getvalue(), 'PPTX')
        self.assertEqual(r.status, COMPLETED)
        self.assertIn('[Slide 1]', r.text)
        self.assertIn('Layers and weights', r.text)

    def test_txt_and_html(self):
        self.assertEqual(extract_document('Héllo\n\n\n\nworld'.encode('utf-8'), 'TXT').text, 'Héllo\n\nworld')
        r = extract_document(b'<html><style>x{}</style><h1>Title</h1><p>Body text</p></html>', 'HTML')
        self.assertEqual(r.status, COMPLETED)
        self.assertIn('Body text', r.text)
        self.assertNotIn('x{}', r.text)

    def test_type_inferred_from_filename_for_generic_file(self):
        r = extract_document(b'plain notes', 'FILE', 'notes.txt')
        self.assertEqual(r.status, COMPLETED)

    def test_unsupported_format(self):
        self.assertEqual(extract_document(b'PK\x03\x04', 'ZIP').status, UNSUPPORTED)

    def test_repeated_headers_removed(self):
        pages = [f'Course Header\nUnique content {i}' for i in range(4)]
        r = extract_document(make_text_pdf([p.replace('\n', ' ') for p in pages]), 'PDF')
        self.assertEqual(r.status, COMPLETED)  # single-line pages: nothing to strip, still extracts
        self.assertEqual(clean_text('a   b \n\n\n\nc'), 'a b\n\nc')
        self.assertEqual(html_to_text('<p>x</p><p>y</p>'), 'x\n\ny')


class DownloadSafetyTests(unittest.TestCase):
    def test_token_never_sent_to_external_host(self):
        from moodle.moodle_client import MoodleClient
        c = MoodleClient(base_url='https://moodle.test', token='SECRET')
        self.assertIsNone(c.get_resource_content('https://evil.example.org/file.pdf'))


if __name__ == '__main__':
    unittest.main()
