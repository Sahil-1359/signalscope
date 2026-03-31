/* ═══════════════════════════════════════════════════════════════════
   SignalScope — Research Workspace JS (Green Theme)
   ═══════════════════════════════════════════════════════════════════ */

const API_BASE = window.API_BASE_URL || 'http://localhost:8000';

// ─── Backend Status Check ────────────────────────────────────────
const STATUS_CHECK_INTERVAL = 30000;

async function checkBackendStatus() {
    const dot  = document.getElementById('status-dot');
    const text = document.getElementById('status-text');
    if (!dot || !text) return;
    const start = Date.now();

    try {
        const res = await fetch(`${API_BASE}/health`, {
            signal: AbortSignal.timeout(5000)
        });
        const latency = Date.now() - start;

        if (res.ok) {
            const data = await res.json();
            const ollamaOk = data.ollama  === 'ok';
            const mongoOk  = data.mongodb === 'ok';

            if (ollamaOk && mongoOk) {
                if (latency < 1000) {
                    setStatus('online',  `Backend online · ${latency}ms`);
                } else {
                    setStatus('slow', `Backend slow · ${latency}ms`);
                }
            } else {
                const issues = [];
                if (!ollamaOk)  issues.push('Ollama offline');
                if (!mongoOk)   issues.push('MongoDB offline');
                setStatus('offline', issues.join(', '));
            }
        } else {
            setStatus('offline', 'Backend error');
        }
    } catch (e) {
        setStatus('offline', 'Backend unreachable');
    }
}

function setStatus(state, message) {
    const dot  = document.getElementById('status-dot');
    const text = document.getElementById('status-text');
    if (!dot || !text) return;
    dot.className    = `status-dot ${state}`;
    text.textContent = message;

    // Only disable the query form submit — never touch the login/register buttons
    const queryBtn = document.getElementById('submit-btn');
    if (queryBtn) {
        queryBtn.disabled = (state === 'offline');
        queryBtn.title    = state === 'offline'
            ? 'Start the backend first: ./start.sh'
            : '';
    }
}

checkBackendStatus();
setInterval(checkBackendStatus, STATUS_CHECK_INTERVAL);


let authToken = localStorage.getItem('signalscope_token') || null;

// ─── SESSION STATE ──────────────────────────────────────────────
const sessionId = crypto.randomUUID();
let queryTurnCount = 0;

// ─── Utility API Fetch ──────────────────────────────────────────
async function apiFetch(endpoint, options = {}) {
    const headers = { 'Content-Type': 'application/json', ...options.headers };
    if (authToken) headers['Authorization'] = `Bearer ${authToken}`;
    
    // Remove JSON content-type if pushing form data (file uploads)
    if (options.body instanceof FormData) delete headers['Content-Type'];

    const res = await fetch(`${API_BASE}${endpoint}`, { ...options, headers });
    
    if (res.status === 401) {
        authToken = null;
        localStorage.removeItem('signalscope_token');
        showAuth();
        throw new Error('Session expired. Please sign in again.');
    }
    
    if (!res.ok) {
        let err;
        try { err = await res.json(); } catch { err = { detail: res.statusText }; }
        throw new Error(err.detail || 'Request failed');
    }
    
    return res.json();
}

// Toast
function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(10px)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

function escapeHTML(str) {
    if (!str) return '';
    return str.toString()
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

// ─── AUTH LOGIC ──────────────────────────────────────────────────
function showAuth() {
    document.getElementById('auth-overlay').classList.remove('hidden');
    document.getElementById('app').classList.add('hidden');
}

function showApp() {
    document.getElementById('auth-overlay').classList.add('hidden');
    document.getElementById('app').classList.remove('hidden');
    switchView('home'); 
}

document.querySelectorAll('.auth-tab').forEach(tab => {
    tab.addEventListener('click', () => {
        document.querySelectorAll('.auth-tab').forEach(t => t.classList.remove('active'));
        tab.classList.add('active');
        const target = tab.dataset.tab;
        document.getElementById('login-form').classList.toggle('hidden', target !== 'login');
        document.getElementById('register-form').classList.toggle('hidden', target !== 'register');
        document.getElementById('auth-error').classList.add('hidden');
    });
});

document.getElementById('login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('auth-error');
    errEl.classList.add('hidden');
    try {
        const data = await apiFetch('/api/auth/login', {
            method: 'POST',
            body: JSON.stringify({
                username: document.getElementById('login-username').value,
                password: document.getElementById('login-password').value
            })
        });
        authToken = data.access_token;
        localStorage.setItem('signalscope_token', authToken);
        showApp();
    } catch (err) { errEl.textContent = err.message; errEl.classList.remove('hidden'); }
});

document.getElementById('register-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('auth-error');
    errEl.classList.add('hidden');
    try {
        await apiFetch('/api/auth/register', {
            method: 'POST',
            body: JSON.stringify({
                username: document.getElementById('reg-username').value,
                email: document.getElementById('reg-email').value,
                password: document.getElementById('reg-password').value
            })
        });
        showToast('Account created. Please login.', 'success');
        document.querySelector('.auth-tab[data-tab="login"]').click();
    } catch (err) { errEl.textContent = err.message; errEl.classList.remove('hidden'); }
});

document.getElementById('logout-btn')?.addEventListener('click', () => {
    authToken = null;
    localStorage.removeItem('signalscope_token');
    showAuth();
});

// ─── VIEW ROUTER ─────────────────────────────────────────────────
function switchView(viewId) {
    // Nav Items Reset
    document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
    document.querySelector(`.nav-item[data-view="${viewId}"]`)?.classList.add('active');

    // Sections Reset
    document.querySelectorAll('.view-section').forEach(el => el.classList.add('hidden'));
    document.getElementById(`view-${viewId}`)?.classList.remove('hidden');

    // Context Loading
    if (viewId === 'home') loadDocumentsSidebar();
    if (viewId === 'uploads') loadUploadsTable();
    if (viewId === 'history') loadHistoryTable();
}

document.querySelectorAll('.nav-item, .nav-redirect').forEach(btn => {
    btn.addEventListener('click', (e) => {
        switchView(e.currentTarget.dataset.view);
    });
});

// ─── UPLOADS / DOCUMENTS ─────────────────────────────────────────
const fileInput = document.getElementById('file-input');
const triggerBtn = document.getElementById('trigger-upload');
const fileNameDisplay = document.getElementById('file-name');

triggerBtn?.addEventListener('click', () => fileInput.click());

fileInput?.addEventListener('change', async (e) => {
    if (!e.target.files.length) return;
    const file = e.target.files[0];
    fileNameDisplay.textContent = file.name;
    fileNameDisplay.classList.remove('hidden');
    triggerBtn.textContent = 'Uploading...';
    triggerBtn.disabled = true;

    try {
        const formData = new FormData();
        formData.append('file', file);
        await apiFetch('/api/ingest/upload', { method: 'POST', body: formData });
        showToast('Document ingested securely into ChromaDB.', 'success');
        fileInput.value = '';
        setTimeout(() => fileNameDisplay.classList.add('hidden'), 2000);
        loadUploadsTable(); 
        loadDocumentsSidebar();
    } catch (err) {
        showToast(`Upload failed: ${err.message}`, 'error');
    } finally {
        triggerBtn.textContent = 'Select File';
        triggerBtn.disabled = false;
    }
});

async function loadDocumentsSidebar() {
    try {
        const docs = await apiFetch('/api/ingest/documents');
        const ul = document.getElementById('quick-doc-list');
        if (!docs.length) { ul.innerHTML = `<li class="doc-item placeholder">No documents mapped</li>`; return; }
        
        ul.innerHTML = docs.slice(0, 5).map(d => `<li class="doc-item">📄 ${escapeHTML(d.title)}</li>`).join('');
        if (docs.length > 5) ul.innerHTML += `<li class="doc-item placeholder" style="font-size:0.75rem; border:none; background:transparent;">+ ${docs.length - 5} more stored.</li>`;
    } catch (e) {
        document.getElementById('quick-doc-list').innerHTML = `<li class="doc-item placeholder" style="color:var(--danger)">Failed to load.</li>`;
    }
}

async function loadUploadsTable() {
    const tbody = document.getElementById('uploads-table-body');
    tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--text-muted);">Fetching encoded documents...</td></tr>`;
    try {
        const docs = await apiFetch('/api/ingest/documents');
        if (!docs.length) { tbody.innerHTML = `<tr><td colspan="5" style="text-align:center;">No documents uploaded yet.</td></tr>`; return; }
        
        tbody.innerHTML = docs.map(d => `
            <tr>
                <td style="font-weight:500;">${escapeHTML(d.title)}</td>
                <td><span class="status-badge success">Processed Vector</span></td>
                <td>${d.word_count || 'N/A'}</td>
                <td>${new Date(d.created_at).toLocaleDateString()}</td>
                <td><button class="btn quiet-btn outline delete-doc-btn" data-id="${d.id}" style="color:var(--danger); border-color:var(--danger); padding:0.25rem 0.5rem; font-size:0.75rem;">Delete</button></td>
            </tr>
        `).join('');

        // Attach Delete Handlers
        document.querySelectorAll('.delete-doc-btn').forEach(btn => {
            btn.addEventListener('click', async (e) => {
                const docId = e.currentTarget.dataset.id;
                const tr = e.currentTarget.closest('tr');
                tr.style.opacity = '0.5';
                try {
                    await apiFetch(`/api/ingest/documents/${docId}`, { method: 'DELETE' });
                    showToast('Document and its embedding vectors deleted.', 'success');
                    tr.remove();
                    if(!tbody.children.length) loadUploadsTable(); 
                } catch (err) {
                    showToast(`Delete failed: ${err.message}`, 'error');
                    tr.style.opacity = '1';
                }
            });
        });

    } catch(e) { tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--danger)">Error loading documents.</td></tr>`; }
}

document.getElementById('refresh-uploads')?.addEventListener('click', loadUploadsTable);

// ─── HISTORY TABLE ───────────────────────────────────────────────
async function loadHistoryTable() {
    const tbody = document.getElementById('history-table-body');
    tbody.innerHTML = `<tr><td colspan="4" style="text-align:center; color:var(--text-muted);">Fetching intelligent reports...</td></tr>`;
    try {
        // Assume reports API is /api/reports according to previous routes logic
        const response = await apiFetch('/api/reports');
        if (!response.length) { tbody.innerHTML = `<tr><td colspan="4" style="text-align:center;">No queries processed yet.</td></tr>`; return; }
        
        tbody.innerHTML = response.map(r => {
            const score = r.output?.confidence_overall ?? r.output?.eval_scores?.computed_confidence ?? 0;
            const pct = Math.round(score);
            return `
            <tr>
                <td style="font-weight:500;">${escapeHTML(r.query)}</td>
                <td><span class="status-badge ${r.status === 'completed' ? 'success' : ''}">${r.status}</span></td>
                <td><div class="confidence-bar-bg" style="width:60px; display:inline-block; vertical-align:middle; margin-right:8px;"><div class="confidence-bar-fill" style="width:${Math.min(pct, 100)}%;"></div></div> ${pct}%</td>
                <td>${new Date(r.created_at).toLocaleString()}</td>
            </tr>
        `}).join('');
    } catch(e) { tbody.innerHTML = `<tr><td colspan="4" style="text-align:center; color:var(--danger)">Network error loading reports.</td></tr>`; }
}
document.getElementById('refresh-history')?.addEventListener('click', loadHistoryTable);

// ─── QUERY CANVAS LOGIC ─────────────────────────────────────────
const queryForm = document.getElementById('query-form');
let loadingIntervals = [];

function updateMemoryIndicator() {
    const memoryEl = document.getElementById('memory-indicator');
    if (memoryEl) {
        const memoryText = queryTurnCount > 0 ? `Researching with context from ${queryTurnCount} previous quer${queryTurnCount === 1 ? 'y' : 'ies'}` : '';
        if (memoryText && memoryText.trim().length > 0) {
            memoryEl.textContent = memoryText;
            memoryEl.style.display = 'flex';
        } else {
            memoryEl.style.display = 'none';
        }
    }
}

document.getElementById('clear-memory-btn')?.addEventListener('click', async () => {
    try {
        const res = await apiFetch(`/api/session/clear?session_id=${sessionId}`, { method: 'POST' });
        queryTurnCount = 0;
        updateMemoryIndicator();
        showToast('Memory cleared. New context will be generated.', 'info');
    } catch(err) {
        showToast('Failed to clear memory: ' + err.message, 'error');
    }
});

// Map agent stage keys → loader element IDs
const STAGE_LOADER_MAP = {
    research_agent:    'loader-search',
    analysis_agent:    'loader-search',
    knowledge_agent:   'loader-analyze',
    web_search_agent:  'loader-analyze',
    reasoning_agent:   'loader-analyze',
    report_agent:      'loader-insights',
    eval_agent:        'loader-insights',
};

queryForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const query = document.getElementById('query-input').value;
    startLoadingState();

    try {
        const useWebSearch = document.getElementById('web-search-toggle')?.checked ?? true;
        const isFastMode = document.getElementById('fast-mode-toggle')?.checked ?? false;
        const response = await fetch(`${API_BASE}/api/query/stream`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                ...(authToken ? { 'Authorization': `Bearer ${authToken}` } : {})
            },
            body: JSON.stringify({ query, session_id: sessionId, use_web_search: useWebSearch, fast_mode: isFastMode })
        });

        if (!response.ok) {
            let err;
            try { err = await response.json(); } catch { err = { detail: response.statusText }; }
            throw new Error(err.detail || 'Stream request failed');
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop(); // keep incomplete last line

            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                let data;
                try { data = JSON.parse(line.slice(6)); } catch { continue; }

                console.log('[SignalScope SSE]', data);

                if (data.type === 'progress') {
                    updateProgressUI(data.stage, data.message);
                } else if (data.type === 'complete') {
                    queryTurnCount++;
                    updateMemoryIndicator();
                    window._lastReport = data.report;
                    renderReport({
                        output: data.report,
                        evidence_chunks: data.report?.evidence_cards
                                      || data.report?.evidence_chunks
                                      || [],
                        agent_trace: data.agent_trace || [],
                        eval_scores: data.eval_scores || {},
                        web_sources: data.web_sources || data.report?.web_sources || [],
                    });
                } else if (data.type === 'error') {
                    stopLoadingState();
                    showToast(`Pipeline error (${data.failed_agent || 'unknown'}): ${data.message}`, 'error');
                }
            }
        }
    } catch (err) {
        stopLoadingState();
        showToast(`Query failed: ${err.message}`, 'error');
    }
});


function startLoadingState() {
    document.getElementById('query-result').classList.remove('hidden');
    document.getElementById('report-content').classList.add('hidden');
    document.getElementById('insights-content').classList.add('hidden');
    document.getElementById('insights-empty').classList.remove('hidden');

    const loaders = document.getElementById('loading-states');
    loaders.classList.remove('hidden');

    // Reset all steps to inactive
    ['loader-search', 'loader-analyze', 'loader-insights'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.className = 'loader-item';
    });
    // Activate first step immediately
    document.getElementById('loader-search')?.classList.add('active');
}

function updateProgressUI(stage, message) {
    const loaderId = STAGE_LOADER_MAP[stage];
    if (!loaderId) return;

    // Mark the previous step done and activate this one
    const allLoaders = ['loader-search', 'loader-analyze', 'loader-insights'];
    const idx = allLoaders.indexOf(loaderId);

    allLoaders.forEach((id, i) => {
        const el = document.getElementById(id);
        if (!el) return;
        if (i < idx) {
            el.classList.remove('active');
            el.classList.add('done');
        } else if (i === idx) {
            el.classList.remove('done');
            el.classList.add('active');
        }
    });

    console.log(`[SignalScope] Stage: ${stage} — ${message}`);
}

function stopLoadingState() {
    loadingIntervals.forEach(clearTimeout);
    document.getElementById('loading-states').classList.add('hidden');
}

function renderReport(res) {
    stopLoadingState();
    
    const output = res.output || {};
    const evChunks = res.evidence_chunks || [];
    
    // Canvas Data
    const summaryText = output.summary
        || output.reasoning
        || output.raw_response
        || "";
    document.getElementById('res-summary').textContent =
        summaryText.length > 20
            ? summaryText
            : "Summary could not be generated for this query.";
    
    const findingsList = document.getElementById('res-findings');
    findingsList.innerHTML = (output.key_findings || []).map(f => {
        const text = typeof f === 'string' ? f : (f.finding || f.conclusion || JSON.stringify(f));
        const badge = f.source === 'web' ? ' <span class="badge" style="background:var(--accent); font-size:0.65rem; margin-left:8px; padding:2px 6px; border-radius:4px; font-weight:bold;">WEB</span>' : '';
        return `<li style="display:flex; align-items:flex-start; margin-bottom:8px;"><span>${escapeHTML(text)}</span>${badge}</li>`;
    }).join('') || `<p>No explicit findings returned.</p>`;
    
    const evGrid = document.getElementById('res-evidence');
    evGrid.innerHTML = evChunks.map(c => `
        <div class="evidence-card">
            <span class="evidence-label">DOCUMENT CHUNK</span>
            <div class="evidence-text">${escapeHTML(c.content)}</div>
            <div class="evidence-toggle" onclick="this.previousElementSibling.classList.toggle('expanded'); this.textContent = this.textContent === 'Show more' ? 'Show less' : 'Show more'">Show more</div>
        </div>
    `).join('') || `<p>No document snippets mapped directly.</p>`;
    
    // Web Sources
    const webSources = res.web_sources || output.web_sources || [];
    const webSection = document.getElementById('web-sources-section');
    const webGrid = document.getElementById('res-web-sources');
    if (webSources.length > 0) {
        webSection.classList.remove('hidden');
        webGrid.innerHTML = webSources.map(ws => `
            <div class="web-source-card">
                <div class="web-source-badge">WEB</div>
                <p class="web-source-snippet">${escapeHTML(ws.snippet || ws.content || '')}</p>
                ${ws.url ? `<a href="${escapeHTML(ws.url)}" target="_blank" rel="noopener" class="web-source-link">${escapeHTML(ws.url)}</a>` : ''}
            </div>
        `).join('');
    } else {
        webSection.classList.add('hidden');
        webGrid.innerHTML = '';
    }

    document.getElementById('res-reasoning').textContent = output.reasoning || "Reasoning explicitly omitted by LLM.";
    document.getElementById('report-content').classList.remove('hidden');
    
    // Insights Data
    document.getElementById('insights-empty').classList.add('hidden');
    document.getElementById('insights-content').classList.remove('hidden');
    
    const score = output.confidence_overall
               ?? output.eval_scores?.computed_confidence
               ?? 50; // Fallback to 50% if unprovided
    const confPct = Math.round(score);
    setTimeout(() => { document.getElementById('res-confidence-bar').style.width = Math.min(confPct, 100) + '%'; }, 200);
    document.getElementById('res-confidence-text').textContent = confPct + '%';
    
    renderList('res-strengths', output.strengths || ["Successfully navigated context."]);
    renderList('res-weaknesses', output.weaknesses || ["Small 3B parameter model precision limitation."]);
    renderList('res-gaps', output.gaps || ["No immediate gaps identified."]);
}

function renderList(elId, items) {
    const el = document.getElementById(elId);
    if (!items || !items.length) { el.innerHTML = `<li>None specified</li>`; return; }
    el.innerHTML = items.map(s => `<li>${escapeHTML(typeof s === 'string' ? s : JSON.stringify(s))}</li>`).join('');
}

// ─── PDF EXPORT ───────────────────────────────────────────────
async function downloadReportPDF() {
  const report = window._lastReport;
  const query = document.querySelector(
    'input[type="text"]')?.value || 'report';
  if (!report) {
    alert('Run a query first.');
    return;
  }
  const btn = document.querySelector('[id*="download"],[id*="pdf"]');
  const original = btn?.textContent;
  if (btn) { btn.textContent = 'Generating…'; btn.disabled = true; }
  try {
    const res = await fetch(`${API_BASE}/api/report/pdf`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ report, query })
    });
    if (!res.ok) throw new Error();
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `signalscope-${
      query.toLowerCase().replace(/[^a-z0-9]+/g,'-').substring(0,40)
    }.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  } catch {
    alert('PDF failed. Is the backend running?');
  } finally {
    if (btn) { btn.textContent = original; btn.disabled = false; }
  }
}

document.getElementById('download-pdf-btn')?.addEventListener('click', () => {
    downloadReportPDF();
});

// ─── INITIALIZE ───────────────────────────────────────────────
if (authToken) {
    apiFetch('/api/auth/me')
        .then(() => showApp())
        .catch(() => showAuth());
} else {
    showAuth();
}
