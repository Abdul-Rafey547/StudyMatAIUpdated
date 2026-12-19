/**
 * StudyMate AI - Quizzes view: Moodle quiz list, preparation overview,
 * interactive practice (StudyMate practice only, not the real Moodle quiz), scored review.
 */
(function () {
    const esc = (t) => (window.QuizCard ? QuizCard.escapeHtml(t) : String(t ?? ''));
    const root = () => document.getElementById('quizzesRoot');
    const notify = (kind, msg) => { try { StudyMateNotification[kind](msg); } catch (e) { console.log(msg); } };

    async function api(path, opts = {}) {
        const stored = await chrome.storage.local.get('config');
        const base = ((stored.config && stored.config.backendUrl) || 'http://localhost:5000/api').replace(/\/$/, '');
        const res = await fetch(base + path, { headers: { 'Content-Type': 'application/json' }, ...opts });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { const err = new Error(data.error || `Request failed (${res.status})`); err.data = data; throw err; }
        return data;
    }

    function empty(title, desc) {
        return `<div class="empty-state"><div class="empty-state__title">${esc(title)}</div>` +
               `<div class="empty-state__desc">${esc(desc)}</div></div>`;
    }

    async function load() {
        const r = root(); if (!r) return;
        r.innerHTML = '<p class="quiz-muted">Loading quizzes...</p>';
        try {
            const data = await api('/quizzes');
            const quizzes = data.quizzes || [];
            if (!quizzes.length) { r.innerHTML = empty('No quizzes discovered yet', 'Refresh from Moodle to detect quizzes in your courses.'); return; }
            const grid = document.createElement('div');
            grid.className = 'task-grid';
            quizzes.forEach(q => grid.appendChild(QuizCard.create(q, { onPrepare: (x) => openPrep(x.task_id) })));
            r.innerHTML = '';
            r.appendChild(grid);
        } catch (e) {
            r.innerHTML = empty('Could not load quizzes', e.message + ' (is the backend running?)');
        }
    }

    function backBtn(label, fn) {
        const b = document.createElement('button');
        b.className = 'btn btn-secondary'; b.textContent = label; b.style.marginBottom = '16px';
        b.addEventListener('click', fn);
        return b;
    }

    async function openPrep(taskId) {
        const r = root(); if (!r) return;
        r.innerHTML = '<p class="quiz-muted">Loading preparation...</p>';
        try {
            const d = await api(`/quizzes/${taskId}/prep`);
            const o = d.overview || {}, t = d.topics || {};
            const list = (arr) => (arr && arr.length) ? `<ul>${arr.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '<p class="quiz-muted">None.</p>';
            const hist = (d.history || []).map(h => `<li>${esc(QuizCard.fmtDate(h.created_at))}: ${esc(h.score)}/${esc(h.total)} (${esc(h.percent)}%)</li>`).join('');
            r.innerHTML = '';
            r.appendChild(backBtn('Back to quizzes', load));
            const wrap = document.createElement('div');
            wrap.className = 'card';
            wrap.innerHTML = `
                <h2>${esc(o.title)}</h2>
                <p class="quiz-muted">${esc(o.course || '')}</p>
                <h3>From Moodle</h3>
                <div class="quiz-card__meta">
                    <span>Status: ${esc(o.status || 'unknown')}</span>
                    <span>Opens: ${esc(QuizCard.fmtDate(o.open_date))}</span>
                    <span>Closes: ${esc(QuizCard.fmtDate(o.close_date))}</span>
                    ${o.time_limit_seconds ? `<span>${Math.round(o.time_limit_seconds / 60)} min limit</span>` : ''}
                    ${o.attempts_allowed != null ? `<span>Attempts: ${esc(o.attempts_used ?? '?')} / ${Number(o.attempts_allowed) === 0 ? 'unlimited' : esc(o.attempts_allowed)}</span>` : ''}
                    ${o.max_grade != null ? `<span>Max grade: ${esc(o.max_grade)}</span>` : ''}
                </div>
                ${list(t.facts)}
                <h3>Suggested focus (inferred)</h3>
                <p class="quiz-muted">${esc(t.note || '')}</p>
                ${list(t.inferred)}
                ${hist ? `<h3>Your practice history</h3><ul>${hist}</ul>` : ''}
                <h3>Practice quiz</h3>
                <p class="quiz-muted">A StudyMate AI practice quiz built from your extracted course materials. It does not use or reveal real Moodle quiz questions.</p>
                <div class="quiz-controls">
                    <label>Difficulty
                        <select id="qpDifficulty"><option value="easy">Easy</option><option value="medium" selected>Medium</option><option value="difficult">Difficult</option></select>
                    </label>
                    <label>MCQ <input id="qpMcq" type="number" min="0" max="15" value="5"></label>
                    <label>True/False <input id="qpTf" type="number" min="0" max="10" value="3"></label>
                    <label>Short <input id="qpShort" type="number" min="0" max="10" value="2"></label>
                    <button class="btn btn-primary" id="qpGenerate">Generate practice quiz</button>
                </div>
                <p id="qpStatus" class="quiz-muted"></p>`;
            r.appendChild(wrap);
            wrap.querySelector('#qpGenerate').addEventListener('click', () => generate(taskId, wrap));
        } catch (e) {
            r.innerHTML = '';
            r.appendChild(backBtn('Back to quizzes', load));
            r.insertAdjacentHTML('beforeend', empty('Could not load preparation', e.message));
        }
    }

    async function generate(taskId, wrap) {
        const btn = wrap.querySelector('#qpGenerate'), status = wrap.querySelector('#qpStatus');
        const num = (id) => parseInt(wrap.querySelector(id).value, 10) || 0;
        const body = { difficulty: wrap.querySelector('#qpDifficulty').value, mcq: num('#qpMcq'), tf: num('#qpTf'), short: num('#qpShort') };
        if (body.mcq + body.tf + body.short < 1) { notify('warning', 'Choose at least one question.'); return; }
        btn.disabled = true; status.textContent = 'Generating with your AI provider...';
        try {
            const d = await api(`/quizzes/${taskId}/practice`, { method: 'POST', body: JSON.stringify(body) });
            status.textContent = '';
            notify('success', `Practice quiz ready (${d.provider}${d.model ? ' / ' + d.model : ''}).`);
            runPractice(taskId, d);
        } catch (e) {
            status.textContent = e.message;
            notify('error', e.message);
        } finally { btn.disabled = false; }
    }

    function runPractice(taskId, quiz) {
        const r = root();
        const qs = quiz.questions || [];
        const answers = {};
        let i = 0;
        const render = () => {
            const q = qs[i];
            r.innerHTML = '';
            r.appendChild(backBtn('Exit practice', () => openPrep(taskId)));
            const card = document.createElement('div');
            card.className = 'card';
            let input;
            if (q.type === 'mcq') {
                const L = ['A', 'B', 'C', 'D'];
                input = (q.options || []).map((o, k) => `<label class="quiz-opt"><input type="radio" name="ans" value="${L[k]}" ${answers[q.id] === L[k] ? 'checked' : ''}> ${L[k]}. ${esc(o)}</label>`).join('');
            } else if (q.type === 'tf') {
                input = ['True', 'False'].map(v => `<label class="quiz-opt"><input type="radio" name="ans" value="${v}" ${answers[q.id] === v ? 'checked' : ''}> ${v}</label>`).join('');
            } else {
                input = `<textarea id="shortAns" rows="3" style="width:100%">${esc(answers[q.id] || '')}</textarea>`;
            }
            card.innerHTML = `
                <p class="quiz-muted">StudyMate practice quiz | ${esc(quiz.difficulty)} | Question ${i + 1} of ${qs.length} | Topic: ${esc(q.topic)}</p>
                <h3>${esc(q.question)}</h3>${input}
                <div style="display:flex;gap:8px;margin-top:16px;">
                    <button class="btn btn-secondary" id="qPrev" ${i === 0 ? 'disabled' : ''}>Previous</button>
                    ${i < qs.length - 1 ? '<button class="btn btn-primary" id="qNext">Next</button>' : '<button class="btn btn-primary" id="qSubmit">Submit</button>'}
                </div>`;
            r.appendChild(card);
            const save = () => {
                const sel = card.querySelector('input[name="ans"]:checked');
                const ta = card.querySelector('#shortAns');
                const v = sel ? sel.value : (ta ? ta.value.trim() : '');
                if (v) answers[q.id] = v; else delete answers[q.id];
            };
            card.querySelector('#qPrev').addEventListener('click', () => { save(); i--; render(); });
            const next = card.querySelector('#qNext');
            if (next) next.addEventListener('click', () => { save(); i++; render(); });
            const sub = card.querySelector('#qSubmit');
            if (sub) sub.addEventListener('click', () => { save(); submit(taskId, quiz.practice_id, answers, qs.length); });
        };
        if (!qs.length) { r.innerHTML = empty('No questions', 'The AI returned no valid questions. Try again.'); return; }
        render();
    }

    async function submit(taskId, practiceId, answers, total) {
        const unanswered = total - Object.keys(answers).length;
        if (unanswered > 0 && !confirm(`${unanswered} question(s) unanswered. Submit anyway?`)) return;
        try {
            const res = await api(`/quizzes/practice/${practiceId}/submit`, { method: 'POST', body: JSON.stringify({ answers }) });
            showResults(taskId, res);
        } catch (e) { notify('error', e.message); }
    }

    function showResults(taskId, res) {
        const r = root();
        r.innerHTML = '';
        r.appendChild(backBtn('Back to preparation', () => openPrep(taskId)));
        const items = (res.review || []).map(x => `
            <div class="quiz-review ${x.is_correct ? 'quiz-review--ok' : 'quiz-review--bad'}">
                <strong>${x.is_correct ? 'Correct' : 'Incorrect'}</strong> | ${esc(x.topic)}
                <p>${esc(x.question)}</p>
                <p>Your answer: ${esc(x.your_answer || 'no answer')}</p>
                ${x.is_correct ? '' : `<p>Correct answer: ${esc(x.correct_answer)}</p>`}
                ${x.explanation ? `<p class="quiz-muted">${esc(x.explanation)}</p>` : ''}
                ${x.grading !== 'exact' ? `<p class="quiz-muted">Short answers are graded by keyword match (approximate).</p>` : ''}
            </div>`).join('');
        const weak = (res.weak_topics || []).map(t => `<li>${esc(t)}</li>`).join('');
        const recs = (res.recommendations || []).map(t => `<li>${esc(t)}</li>`).join('');
        const card = document.createElement('div');
        card.className = 'card';
        card.innerHTML = `<h2>Score: ${esc(res.score)} / ${esc(res.total)} (${esc(res.percent)}%)</h2>
            ${weak ? `<h3>Weak topics</h3><ul>${weak}</ul>` : ''}
            ${recs ? `<h3>Study recommendations</h3><ul>${recs}</ul>` : ''}
            <h3>Review</h3>${items}`;
        r.appendChild(card);
    }

    window.StudyMateQuizzes = { load };
})();
