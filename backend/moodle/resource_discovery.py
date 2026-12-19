"""
StudyMate AI - Moodle resource discovery (API-first).
Turns core_course_get_contents modules and assignment intro attachments into
normalized study-material records. Pure functions: no network, no DB.
A plain-text `label` module is never treated as a document.
"""
import os
from typing import Any, Dict, List, Optional
from urllib.parse import quote

FILE_MODS = ('resource', 'folder')
OTHER_MODS = ('page', 'book', 'url')

EXT_TYPES = {
    'pdf': 'PDF', 'doc': 'DOCX', 'docx': 'DOCX', 'ppt': 'PPTX', 'pptx': 'PPTX',
    'txt': 'TXT', 'htm': 'HTML', 'html': 'HTML',
}
MIME_TYPES = {
    'application/pdf': 'PDF',
    'application/msword': 'DOCX',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'DOCX',
    'application/vnd.ms-powerpoint': 'PPTX',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'PPTX',
    'text/plain': 'TXT',
    'text/html': 'HTML',
}


def classify_file(filename: str, mimetype: str = '') -> str:
    """Type from the real filename first, then MIME type. Never from a page URL."""
    ext = os.path.splitext(filename or '')[1].lstrip('.').lower()
    if ext in EXT_TYPES:
        return EXT_TYPES[ext]
    return MIME_TYPES.get((mimetype or '').lower().split(';')[0].strip(), 'FILE')


def _size_str(size_bytes: int) -> str:
    if not size_bytes or size_bytes <= 0:
        return ''
    return f"{round(size_bytes / 1024, 1)} KB"


def _file_item(base: Dict[str, Any], f: Dict[str, Any], first_of_single: bool,
               fallback_title: str) -> Dict[str, Any]:
    filename = f.get('filename', '') or ''
    filepath = f.get('filepath', '/') or '/'
    size = int(f.get('filesize') or 0)
    item = dict(base)
    if first_of_single:
        # Keep legacy keys so existing DB rows are updated, not duplicated.
        item['moodle_resource_id'] = str(base['instance'])
        item['moodle_url'] = base['view_url']
        item['title'] = fallback_title
    else:
        item['moodle_resource_id'] = f"{base['module_type']}:{base['cmid']}:{filepath}{filename}"
        item['moodle_url'] = f"{base['view_url']}#file={quote(filepath + filename)}"
        item['title'] = filename or fallback_title
    item.update({
        'resource_type': classify_file(filename, f.get('mimetype', '')),
        'file_name': filename,
        'file_extension': os.path.splitext(filename)[1].lstrip('.').lower(),
        'mime_type': f.get('mimetype', '') or '',
        'file_size': _size_str(size),
        'file_size_bytes': size,
        'direct_url': f.get('fileurl', '') or '',
        'file_modified': int(f.get('timemodified') or 0),
    })
    return item


def build_items_for_module(mod: Dict[str, Any], course_id: int, base_url: str,
                           intro: str = '') -> List[Dict[str, Any]]:
    """Normalize one core_course_get_contents module. Returns [] for unsupported/label modules."""
    modname = mod.get('modname', '')
    if modname not in FILE_MODS + OTHER_MODS:
        return []

    cmid = mod.get('id')
    view_url = mod.get('url') or (f"{base_url}/mod/{modname}/view.php?id={cmid}" if cmid else '')
    visible = bool(mod.get('visible', 1))
    uservisible = bool(mod.get('uservisible', True))
    info = mod.get('availabilityinfo', '') or ''
    status = 'AVAILABLE' if (visible and uservisible) else 'RESTRICTED'
    title = (mod.get('name') or 'Study Material').strip()

    base = {
        'instance': mod.get('instance'), 'cmid': cmid, 'module_type': modname,
        'view_url': view_url, 'moodle_course_id': course_id,
        'description': intro or mod.get('description', '') or '',
        'availability_status': status, 'availability_info': info,
        'resource_type': 'FILE', 'file_name': '', 'file_extension': '', 'mime_type': '',
        'file_size': '', 'file_size_bytes': 0, 'direct_url': '', 'file_modified': 0,
    }

    contents = [c for c in (mod.get('contents') or []) if c.get('type') == 'file']

    if modname in FILE_MODS:
        if status == 'RESTRICTED' or not contents:
            item = dict(base)
            item.update({'moodle_resource_id': str(mod.get('instance')), 'moodle_url': view_url,
                         'title': title, 'resource_type': 'FOLDER' if modname == 'folder' else 'FILE'})
            return [item]
        single = modname == 'resource'
        items = [_file_item(base, f, single and i == 0, title) for i, f in enumerate(contents)]
        return items

    item = dict(base)
    item.update({'moodle_resource_id': str(mod.get('instance')), 'moodle_url': view_url, 'title': title})
    if modname == 'page':
        item['resource_type'] = 'PAGE'
        if contents and status == 'AVAILABLE':
            item['direct_url'] = contents[0].get('fileurl', '') or ''
            item['file_modified'] = int(contents[0].get('timemodified') or 0)
    elif modname == 'book':
        item['resource_type'] = 'BOOK'
    else:  # url: never downloaded, so the Moodle token cannot leak to an external host
        item['resource_type'] = 'URL'
        ext = (mod.get('contents') or [{}])[0].get('fileurl', '') if mod.get('contents') else ''
        item['description'] = (item['description'] + (f"\nLink: {ext}" if ext else '')).strip()
    return [item]


def build_items_for_assignment(assign: Dict[str, Any], course_id: int, base_url: str,
                               cmid: Optional[int] = None) -> List[Dict[str, Any]]:
    """Instruction files attached to an assignment (mod_assign_get_assignments.introattachments)."""
    files = assign.get('introattachments') or []
    if not files:
        return []
    cmid = cmid or assign.get('cmid')
    view_url = f"{base_url}/mod/assign/view.php?id={cmid}" if cmid else ''
    base = {
        'instance': assign.get('id'), 'cmid': cmid, 'module_type': 'assign',
        'view_url': view_url, 'moodle_course_id': course_id, 'description': '',
        'availability_status': 'AVAILABLE', 'availability_info': '',
    }
    name = (assign.get('name') or 'Assignment').strip()
    items = []
    for f in files:
        it = _file_item(base, f, False, name)
        it['title'] = f"{name} - {f.get('filename', '')}".strip(' -')
        items.append(it)
    return items
