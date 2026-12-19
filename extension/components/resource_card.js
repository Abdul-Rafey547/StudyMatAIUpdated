/**
 * StudyMate AI - Resource Card Component
 * Moodle learning material card: file type, course, size, processing status,
 * AI classification, last updated, error display, and study actions.
 */
class ResourceCard {
    static create(resource, options = {}) {
        const { onStudy, onOpen, onExtract } = options;
        const esc = ResourceCard.escapeHtml;
        const card = document.createElement('div');
        card.className = 'resource-card task-card';
        const id = resource.id || resource.resource_id || '';
        card.dataset.resourceId = id;

        const type = (resource.resource_type || resource.type || 'PDF').toUpperCase();
        const typeBadge = ResourceCard.getTypeBadge(type);
        const rawUrl = resource.url || resource.moodle_url || resource.direct_url || '';
        const moodleUrl = /^https?:\/\//i.test(rawUrl) ? rawUrl : '';
        const title = resource.title || resource.file_name || 'Learning Material';
        const courseName = resource.courseName || resource.course_name || resource.course || 'Course Resource';
        const fileSize = resource.file_size || resource.fileSize || '';
        const status = resource.extraction_status || (resource.has_extracted_text ? 'Completed' : 'Pending');
        const statusInfo = ResourceCard.getStatusInfo(status);
        const hasText = !!resource.has_extracted_text;
        const updated = resource.updated_at ? new Date(String(resource.updated_at).replace(' ', 'T') + (String(resource.updated_at).includes('Z') ? '' : 'Z')) : null;
        const updatedLabel = updated && !isNaN(updated.getTime()) ? updated.toLocaleDateString([], { dateStyle: 'medium' }) : '';
        const aiDisabled = hasText ? '' : 'disabled title="Extract content first"';

        card.innerHTML = `
            <div class="task-card__header">
                <div class="task-card__icon task-card__icon--resource" style="background: rgba(99,102,241,0.1); color: #6366f1; display:flex; align-items:center; justify-content:center; width:36px; height:36px; border-radius:8px;">
                    ${ResourceCard.getTypeIcon(type)}
                </div>
                <div class="task-card__info" style="flex:1; min-width:0;">
                    <h4 class="task-card__title" title="${esc(title)}" style="font-size:14px; font-weight:600; margin:0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${esc(title)}</h4>
                    <p class="task-card__meta" style="font-size:12px; color:var(--text-secondary,#64748b); margin:2px 0 0 0;">
                        ${esc(courseName)}${fileSize ? ` • ${esc(fileSize)}` : ''}${updatedLabel ? ` • Updated ${esc(updatedLabel)}` : ''}
                    </p>
                </div>
                <span class="task-card__badge ${typeBadge.class}">${esc(typeBadge.label)}</span>
            </div>
            <div class="res-chips">
                <span class="quiz-badge ${statusInfo.cls}">${esc(status)}</span>
                ${resource.classification ? `<span class="quiz-badge quiz-badge--muted">${esc(resource.classification)}</span>` : ''}
            </div>
            ${resource.extraction_error ? `<p class="res-error">${esc(ResourceCard.truncate(resource.extraction_error, 160))}</p>` : ''}
            <div class="task-card__actions res-actions">
                ${moodleUrl ? `<a href="${esc(moodleUrl)}" target="_blank" rel="noopener noreferrer" class="task-card__btn task-card__btn--secondary open-resource-btn">Open</a>` : ''}
                <button class="task-card__btn task-card__btn--secondary extract-btn">${hasText ? 'Re-extract' : 'Extract Content'}</button>
                <button class="task-card__btn task-card__btn--primary study-resource-btn">Study with AI</button>
                <button class="task-card__btn task-card__btn--secondary quick-btn" data-action="summarize" ${aiDisabled}>Summarize</button>
                <button class="task-card__btn task-card__btn--secondary quick-btn" data-action="notes" ${aiDisabled}>Generate Notes</button>
                <button class="task-card__btn task-card__btn--secondary quick-btn" data-action="practice" ${aiDisabled}>Practice Questions</button>
            </div>`;

        card.querySelector('.study-resource-btn').addEventListener('click', (e) => { e.stopPropagation(); if (onStudy) onStudy(resource); });
        card.querySelector('.extract-btn').addEventListener('click', (e) => { e.stopPropagation(); if (onExtract) onExtract(resource, e.currentTarget); });
        card.querySelectorAll('.quick-btn').forEach(b => b.addEventListener('click', (e) => { e.stopPropagation(); if (onStudy) onStudy(resource, b.dataset.action); }));
        const openBtn = card.querySelector('.open-resource-btn');
        if (openBtn && onOpen) openBtn.addEventListener('click', () => onOpen(resource));
        return card;
    }

    static getStatusInfo(status) {
        const s = String(status || '').toLowerCase();
        if (s === 'completed') return { cls: 'quiz-badge--ok' };
        if (s === 'failed' || s === 'ocr required' || s === 'unsupported format') return { cls: 'quiz-badge--warn' };
        return { cls: 'quiz-badge--muted' };
    }

    static getTypeBadge(type) {
        const badges = {
            'PDF': { label: 'PDF Book / Doc', class: 'badge--pdf' },
            'DOCX': { label: 'Word Document', class: 'badge--doc' },
            'PPTX': { label: 'Presentation', class: 'badge--ppt' },
            'TXT': { label: 'Text Notes', class: 'badge--txt' },
            'BOOK': { label: 'Moodle Book', class: 'badge--book' },
            'PAGE': { label: 'Moodle Page', class: 'badge--page' },
            'URL': { label: 'Web Resource', class: 'badge--url' },
            'FILE': { label: 'Course File', class: 'badge--file' }
        };
        return badges[type] || { label: type, class: 'badge--file' };
    }

    static getTypeIcon(type) {
        if (type === 'PDF') {
            return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/></svg>`;
        }
        if (type === 'BOOK' || type === 'PAGE') {
            return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>`;
        }
        return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><polyline points="13 2 13 9 20 9"/></svg>`;
    }

    static truncate(text, maxLen) {
        if (!text || text.length <= maxLen) return text;
        return text.substring(0, maxLen).trim() + '...';
    }

    static escapeHtml(text) {
        if (text === null || text === undefined) return '';
        const div = document.createElement('div');
        div.textContent = String(text);
        return div.innerHTML;
    }
}

if (typeof window !== 'undefined') {
    window.ResourceCard = ResourceCard;
}
