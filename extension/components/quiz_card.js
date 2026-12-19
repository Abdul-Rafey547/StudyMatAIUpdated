/**
 * StudyMate AI - Quiz Card Component
 * Shows Moodle quiz metadata (facts only) and a Preparation entry point.
 */
class QuizCard {
    static create(quiz, options = {}) {
        const { onPrepare } = options;
        const id = quiz.task_id || quiz.id || '';
        const esc = QuizCard.escapeHtml;
        const avail = String(quiz.availability_status || 'UNKNOWN').toUpperCase();
        const availClass = avail === 'AVAILABLE' ? 'quiz-badge--ok' : (avail === 'UNKNOWN' ? 'quiz-badge--muted' : 'quiz-badge--warn');
        const used = quiz.attempts_used;
        const allowed = quiz.attempts_allowed;
        const attempts = (allowed === null || allowed === undefined) ? '' :
            `Attempts: ${used == null ? '?' : used} / ${Number(allowed) === 0 ? 'unlimited' : allowed}`;
        const limit = quiz.time_limit_seconds ? `${Math.round(quiz.time_limit_seconds / 60)} min limit` : '';

        const card = document.createElement('div');
        card.className = 'quiz-card task-card';
        card.dataset.quizId = id;
        card.innerHTML = `
            <div class="task-card__header">
                <div class="task-card__info" style="flex:1;min-width:0;">
                    <h4 class="task-card__title">${esc(quiz.title || 'Untitled Quiz')}</h4>
                    <p class="task-card__meta">${esc(quiz.course_name || quiz.courseName || quiz.course || 'General')}</p>
                </div>
                <span class="quiz-badge ${availClass}">${esc(avail)}</span>
            </div>
            <div class="quiz-card__meta">
                <span>Opens: ${esc(QuizCard.fmtDate(quiz.open_date))}</span>
                <span>Closes: ${esc(QuizCard.fmtDate(quiz.close_date))}</span>
                ${limit ? `<span>${esc(limit)}</span>` : ''}
                ${attempts ? `<span>${esc(attempts)}</span>` : ''}
            </div>
            <div class="task-card__actions" style="display:flex;gap:8px;margin-top:12px;">
                <button class="task-card__btn task-card__btn--primary prepare-btn" data-action="prepare">Preparation</button>
            </div>`;

        const btn = card.querySelector('.prepare-btn');
        if (btn && onPrepare) btn.addEventListener('click', (e) => { e.stopPropagation(); onPrepare(quiz); });
        return card;
    }

    static fmtDate(iso) {
        if (!iso) return 'not set';
        const d = new Date(iso);
        return isNaN(d.getTime()) ? String(iso) : d.toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
    }

    static escapeHtml(text) {
        if (text === null || text === undefined) return '';
        const div = document.createElement('div');
        div.textContent = String(text);
        return div.innerHTML;
    }
}

if (typeof window !== 'undefined') {
    window.QuizCard = QuizCard;
}
