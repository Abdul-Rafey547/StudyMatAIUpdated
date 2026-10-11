"""
StudyMate AI - Academic Text Humanizer & Sanitizer
Removes telltale AI generation artifacts such as:
- Markdown tables (|---|)
- Horizontal divider lines (---, ***)
- Em-dashes (—) and en-dashes (–)
- Excessive decorative asterisks (*, **)
- Robotic AI metadata headers
Produces clean, authentic human-written university coursework prose.
"""
import re

def humanize_academic_text(text: str) -> str:
    """
    Sanitize and humanize generated academic text to eliminate artificial AI formatting tropes.
    """
    if not text or not isinstance(text, str):
        return ""

    # 1. Protect code blocks from modification
    code_blocks = []
    def save_code(match):
        code_blocks.append(match.group(0))
        return f"__STUDYMATE_CODE_BLOCK_{len(code_blocks)-1}__"

    text = re.sub(r'```[\s\S]*?```', save_code, text)

    # 2. Remove robotic metadata blocks at the start (e.g. 'Course: ...', 'Word Count: ...', 'Student: ...', 'Date: ...')
    metadata_patterns = [
        r'(?mi)^[ \t]*(?:\*\*|\*)?(?:course|student|date|word count|module|author|instructor|professor|title|topic)[ \t]*:.*$',
        r'(?mi)^[ \t]*\[(?:your name|student name|date|insert name)\][ \t]*$'
    ]
    for pat in metadata_patterns:
        text = re.sub(pat, '', text)

    # 3. Remove horizontal divider rules (---, ***, ___)
    text = re.sub(r'(?m)^[ \t]*[-*_]{3,}[ \t]*$', '', text)

    # 4. Convert markdown tables into flowing narrative text
    table_pattern = re.compile(r'((?:^[ \t]*\|[^\n]+\|[ \t]*\n)+)', re.MULTILINE)
    def replace_table(match):
        lines = [l.strip() for l in match.group(0).strip().split('\n') if l.strip()]
        if len(lines) < 2:
            return match.group(0)
        # Check if second line is separator like |---|---|
        if not re.match(r'^[ \t]*\|[ \t]*:?[-]+:?[ \t]*(?:\|[ \t]*:?[-]+:?[ \t]*)+\|[ \t]*$', lines[1]):
            return match.group(0)

        header_cells = [c.strip() for c in lines[0].strip('|').split('|')]
        data_rows = lines[2:]

        paragraphs = []
        for row in data_rows:
            cells = [c.strip() for c in row.strip('|').split('|')]
            if len(cells) == len(header_cells):
                parts = []
                for h, c in zip(header_cells, cells):
                    if h.lower() in ('#', 'no', 'num', 's.no'):
                        continue
                    if c:
                        parts.append(f"{h}: {c}")
                if parts:
                    paragraphs.append(". ".join(parts) + ".")
            else:
                clean_cells = [c for c in cells if c and c != '#']
                if clean_cells:
                    paragraphs.append(" - ".join(clean_cells))
        return "\n\n" + "\n\n".join(paragraphs) + "\n\n"

    text = table_pattern.sub(replace_table, text)

    # 5. Fix unicode dashes in compound words (e.g., real‑world -> real-world, rule‑based -> rule-based)
    text = re.sub(r'(\w)[\u2010\u2011\u2012\u2013\u2014\u2015](\w)', r'\1-\2', text)

    # 6. Replace clause-separating em-dashes and en-dashes with standard spaced hyphens
    text = re.sub(r'[ \t]*[\u2014\u2015][ \t]*', ' - ', text)
    text = re.sub(r'[ \t]*[\u2013][ \t]*', ' - ', text)

    # 7. Remove bullet point asterisks at start of lines
    text = re.sub(r'(?m)^[ \t]*\*[ \t]+', '', text)

    # 8. Remove excessive bold/italic asterisks throughout running text
    # (e.g., **Artificial Intelligence** -> Artificial Intelligence)
    # preserving markdown header prefixes (# or ##)
    text = re.sub(r'\*\*\*([^*]+)\*\*\*', r'\1', text)
    text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
    text = re.sub(r'\*([^*]+)\*', r'\1', text)

    # 9. Clean up any leftover lone pipes that look like table remnants
    text = re.sub(r'(?m)^[ \t]*\|[ \t]*', '', text)
    text = re.sub(r'(?m)[ \t]*\|[ \t]*$', '', text)

    # 10. Clean up weird unicode spaces (narrow no-break space, zero-width space)
    text = text.replace('\u202f', ' ').replace('\u200b', '')

    # 11. Normalize excessive newlines
    text = re.sub(r'\n{3,}', '\n\n', text)

    # 12. Restore protected code blocks
    for idx, cb in enumerate(code_blocks):
        text = text.replace(f"__STUDYMATE_CODE_BLOCK_{idx}__", cb)

    return text.strip()
