/* AutoSub-Learn — interfață vanilla, fără CDN sau proces de build. */
(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const clone = value => value == null ? value : JSON.parse(JSON.stringify(value));
  const state = {
    page: "projects",
    project: null,
    projects: [],
    dictionary: [],
    settings: null,
    status: null,
    queue: [],
    undo: [],
    redo: [],
    focusSnapshot: null,
    selectedSegmentId: null,
    editingEntry: null,
    pendingChat: null,
    chatLog: [],
    chatBusy: false,
  };
  const i18n = window.AutoSubI18n;
  const PAGE_NAMES = Object.fromEntries(["projects", "transcribe", "editor", "dictionary", "chat", "settings"].map(page => [page, i18n?.t(`page.${page}`) || page]));
  const PROVIDERS = {
    gemini: { label: "Google Gemini", hint: "API key Google AI Studio", placeholder: "https://generativelanguage.googleapis.com/v1beta" },
    nvidia: { label: "NVIDIA NIM", hint: "API key NVIDIA NIM", placeholder: "https://integrate.api.nvidia.com/v1" },
    anthropic: { label: "Anthropic", hint: "API key Anthropic", placeholder: "https://api.anthropic.com" },
    openai_compatible: { label: "OpenAI-compatibil", hint: "OpenAI · OpenRouter · Groq · Together · Ollama", placeholder: "http://localhost:11434/v1" },
  };

  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    const init = { ...options, headers };
    if (options.body && !(options.body instanceof FormData) && typeof options.body !== "string") {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    const response = await fetch(path, init);
    const type = response.headers.get("content-type") || "";
    const data = type.includes("application/json") ? await response.json() : await response.text();
    if (!response.ok) {
      const message = typeof data === "object" && data ? (data.detail || data.message) : data;
      throw new Error(message || `Eroare HTTP ${response.status}`);
    }
    return data;
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
  }

  function toast(message, kind = "success") {
    const region = $("#toastRegion");
    const item = document.createElement("div");
    item.className = `toast ${kind}`;
    item.innerHTML = `<span class="toast-mark">${kind === "error" ? "!" : "✓"}</span><span>${escapeHtml(message)}</span>`;
    region.append(item);
    window.setTimeout(() => item.remove(), 4200);
  }

  function showNotice(message, kind = "warning") {
    const host = $("#notices");
    if (!host || host.querySelector(`[data-message="${CSS.escape(message)}"]`)) return;
    const box = document.createElement("div");
    box.className = `notice ${kind}`;
    box.dataset.message = message;
    box.innerHTML = `<span class="notice-icon">${kind === "error" ? "!" : "i"}</span><span>${escapeHtml(message)}</span><button aria-label="Închide">×</button>`;
    box.querySelector("button").addEventListener("click", () => box.remove());
    host.append(box);
  }

  function setPage(page) {
    if (!PAGE_NAMES[page]) return;
    state.page = page;
    $$(".page").forEach(section => section.classList.toggle("active", section.id === `page-${page}`));
    $$(".nav-link[data-page]").forEach(button => button.classList.toggle("active", button.dataset.page === page));
    $("#breadcrumbCurrent").textContent = PAGE_NAMES[page];
    $("#breadcrumbSection").textContent = page === "settings" ? "Preferințe" : "Workspace";
    $(".content-wrap").scrollTop = 0;
    if (page === "projects") loadProjects();
    if (page === "dictionary") loadDictionary();
    if (page === "settings") renderSettings();
    if (page === "editor") renderEditor();
    if (page === "chat") renderChatContext();
    if (page === "transcribe") syncTranscriptionDefaults();
    $("#sidebar").classList.remove("open");
  }

  async function loadStatus() {
    try {
      state.status = await api("/api/status");
      const status = state.status;
      $("#statusLight").classList.toggle("ready", status.faster_whisper);
      $("#localStatus").textContent = status.faster_whisper ? "Motor local pregătit" : "Motor Whisper indisponibil";
      $("#whisperStatus").textContent = status.faster_whisper ? "Whisper: instalat" : "Whisper: lipsește pachetul";
      if (!status.faster_whisper) showNotice("faster-whisper nu este instalat. Rulează start.bat (sau pip install -r requirements.txt); modelele se descarcă la prima rulare.");
      if (!status.ffmpeg) showNotice("ffmpeg nu a fost găsit. Fișierele audio funcționează; pentru MP4/MKV instalează ffmpeg și adaugă-l în PATH.");
    } catch (error) {
      $("#localStatus").textContent = "Server local indisponibil";
      showNotice(error.message, "error");
    }
  }

  async function loadProjects() {
    try {
      state.projects = await api("/api/projects");
      renderProjects();
    } catch (error) {
      toast(`Nu am putut încărca proiectele: ${error.message}`, "error");
    }
  }

  function relativeDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "—";
    return new Intl.DateTimeFormat("ro-RO", { day: "numeric", month: "short", year: "numeric" }).format(date);
  }

  function formatDuration(seconds) {
    if (!Number.isFinite(Number(seconds))) return "—";
    const value = Math.max(0, Math.round(Number(seconds)));
    const hours = Math.floor(value / 3600);
    const minutes = Math.floor(value % 3600 / 60);
    const secs = value % 60;
    return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}` : `${minutes}:${String(secs).padStart(2, "0")}`;
  }

  function renderProjects() {
    const projects = state.projects || [];
    $("#projectCount").textContent = String(projects.length);
    const completed = projects.filter(item => item.status === "complete").length;
    const words = projects.reduce((sum, item) => sum + (item.segment_count || 0), 0);
    $("#projectMetrics").innerHTML = [
      metricCard("PROIECTE TOTALE", projects.length, "În spațiul tău de lucru", "◫", "blue"),
      metricCard("FINALIZATE", completed, "Transcrieri gata de editare", "✓", "green"),
      metricCard("SEGMENTE", words.toLocaleString("ro-RO"), "Subtitrări salvate", "≋", "violet"),
    ].join("");
    const host = $("#projectList");
    if (!projects.length) {
      host.innerHTML = `<div class="empty-state"><span class="empty-icon">◫</span><strong>Încă nu ai proiecte</strong><p>Adaugă un fișier audio sau video ca să începi.</p><button class="button secondary small" data-goto="transcribe">Adaugă primul fișier</button></div>`;
      return;
    }
    host.innerHTML = projects.map(project => {
      const status = project.status === "complete" ? ["complete", "Finalizat"] : project.status === "error" ? ["error", "Eroare"] : ["processing", project.status === "queued" ? "În coadă" : "În lucru"];
      const ext = (project.source_name || "").split(".").pop().toUpperCase();
      return `<article class="project-card">
        <button class="project-open" data-open-project="${escapeHtml(project.id)}" aria-label="Deschide ${escapeHtml(project.name)}">
          <div class="project-thumb ${status[0]}"><span class="file-type">${escapeHtml(ext || "MEDIA")}</span><span class="thumb-wave">▂▅▃▇▂▆</span><span class="thumb-play">▶</span></div>
          <div class="project-card-body"><div class="project-card-title"><h3>${escapeHtml(project.name || project.source_name)}</h3><span class="project-status ${status[0]}"><i></i>${status[1]}</span></div>
          <p>${escapeHtml(project.source_name || "Fișier audio/video")}</p><div class="project-meta"><span>${escapeHtml((project.segment_count || 0).toLocaleString("ro-RO"))} segmente</span><span>·</span><span>${escapeHtml((project.language || "auto").toUpperCase())}</span><span>·</span><span>${escapeHtml(relativeDate(project.updated_at))}</span></div></div>
        </button><button class="project-delete" data-delete-project="${escapeHtml(project.id)}" aria-label="Șterge proiectul ${escapeHtml(project.name)}" title="Șterge">×</button>
      </article>`;
    }).join("");
  }

  function metricCard(label, value, note, icon, color) {
    return `<div class="metric-card"><div><span class="metric-label">${label}</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(note)}</small></div><span class="metric-icon ${color}">${icon}</span></div>`;
  }

  async function loadProject(projectId) {
    try {
      state.project = await api(`/api/projects/${encodeURIComponent(projectId)}`);
      state.undo = [];
      state.redo = [];
      state.selectedSegmentId = state.project.segments?.[0]?.id || null;
      renderEditor();
      renderChatContext();
      setPage("editor");
      toast(`Proiectul „${state.project.name}” este deschis.`);
    } catch (error) {
      toast(`Nu am putut deschide proiectul: ${error.message}`, "error");
    }
  }

  async function deleteProject(projectId) {
    const project = state.projects.find(item => item.id === projectId);
    if (!window.confirm(`Ștergi proiectul „${project?.name || "acesta"}” și fișierul media local?`)) return;
    try {
      await api(`/api/projects/${encodeURIComponent(projectId)}`, { method: "DELETE" });
      if (state.project?.id === projectId) state.project = null;
      await loadProjects();
      toast("Proiectul a fost șters.");
    } catch (error) { toast(error.message, "error"); }
  }

  function addFiles(files) {
    const accepted = [...files].filter(file => /\.(mp3|wav|m4a|mp4|mkv|mov|avi|webm|m4v)$/i.test(file.name));
    const rejected = files.length - accepted.length;
    if (rejected) toast("Unele fișiere au fost ignorate: format neacceptat.", "error");
    for (const file of accepted) {
      if (!state.queue.some(item => item.file.name === file.name && item.file.size === file.size)) state.queue.push({ file, status: "queued" });
    }
    renderQueue();
  }

  function renderQueue() {
    const wrap = $("#queueWrap");
    wrap.hidden = state.queue.length === 0;
    $("#queueList").innerHTML = state.queue.map((item, index) => {
      const message = item.status === "queued" ? "Pregătit" : item.status === "working" ? "Se procesează" : item.status === "complete" ? "Finalizat" : item.status === "error" ? "Eroare" : "";
      const size = item.file ? `${(item.file.size / 1024 / 1024).toFixed(1)} MB` : "";
      return `<div class="queue-item ${item.status}"><span class="queue-file-icon">${escapeHtml((item.file?.name.split(".").pop() || "FILE").toUpperCase())}</span><div class="queue-file"><strong>${escapeHtml(item.file?.name || "Fișier")}</strong><small>${size} · ${message}${item.error ? ` · ${escapeHtml(item.error)}` : ""}</small></div>${item.status === "queued" ? `<button class="icon-button queue-remove" data-remove-queue="${index}" aria-label="Elimină">×</button>` : `<span class="queue-state">${item.status === "complete" ? "✓" : item.status === "error" ? "!" : "…"}</span>`}</div>`;
    }).join("");
    $("#startQueue").disabled = !state.queue.some(item => item.status === "queued") || state.queue.some(item => item.status === "working");
  }

  function syncTranscriptionDefaults() {
    if (state.settings) {
      $("#modelSelect").value = state.settings.default_model || "base";
      $("#languageSelect").value = state.settings.default_language || "auto";
    }
  }

  function selectedLanguage() {
    const value = $("#languageSelect").value;
    return value === "other" ? ($("#customLanguage").value.trim() || "auto") : value;
  }

  async function startQueue() {
    if (state.queue.some(item => item.status === "working")) return;
    const model = $("#modelSelect").value;
    const language = selectedLanguage();
    const todo = state.queue.map((item, index) => ({ item, index })).filter(row => row.item.status === "queued");
    if (!todo.length) { toast("Adaugă cel puțin un fișier în coadă.", "error"); return; }
    for (const { item, index } of todo) {
      item.status = "working";
      renderQueue();
      $("#jobTitle").textContent = item.file.name;
      setProgress(1, "Încarc fișierul…");
      try {
        const form = new FormData();
        form.append("file", item.file, item.file.name);
        form.append("model", model);
        form.append("language", language);
        form.append("vad", String($("#vadToggle").checked));
        form.append("word_timestamps", String($("#wordToggle").checked));
        const response = await api("/api/projects", { method: "POST", body: form });
        item.projectId = response.project.id;
        await watchJob(response.job.job_id);
        const job = await api(`/api/jobs/${response.job.job_id}`);
        if (job.status === "complete") {
          item.status = "complete";
          state.project = await api(`/api/projects/${response.project.id}`);
          state.selectedSegmentId = state.project.segments?.[0]?.id || null;
          renderEditor();
          toast(`Transcriere gata: ${item.file.name}`);
        } else {
          item.status = "error";
          item.error = job.error || "Transcrierea a eșuat.";
          toast(`Eroare la ${item.file.name}: ${item.error}`, "error");
        }
      } catch (error) {
        item.status = "error";
        item.error = error.message;
        setProgress(100, error.message);
        toast(error.message, "error");
      }
      state.queue[index] = item;
      renderQueue();
      await loadProjects();
    }
    setPage(state.project ? "editor" : "transcribe");
  }

  function setProgress(value, message) {
    $("#progressBar").style.width = `${Math.max(0, Math.min(100, Number(value)))}%`;
    $("#progressPercent").textContent = `${Math.round(value)}%`;
    $("#progressMessage").textContent = message || "";
  }

  function watchJob(jobId) {
    return new Promise(resolve => {
      const events = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/events`);
      let settled = false;
      let fallbackTimer;
      const finish = () => {
        if (settled) return;
        settled = true;
        events.close();
        clearInterval(fallbackTimer);
        resolve();
      };
      events.onmessage = event => {
        try {
          const job = JSON.parse(event.data);
          setProgress(job.progress || 0, job.message || "În curs…");
          if (job.status === "complete" || job.status === "error") finish();
        } catch (_) { /* ignoră un mesaj SSE incomplet */ }
      };
      events.onerror = () => {
        // EventSource reîncearcă; polling-ul oferă fallback când proxy-ul nu livrează SSE.
        if (!fallbackTimer) fallbackTimer = window.setInterval(async () => {
          try {
            const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
            setProgress(job.progress || 0, job.message || "În curs…");
            if (job.status === "complete" || job.status === "error") finish();
          } catch (_) { finish(); }
        }, 1200);
      };
      window.setTimeout(finish, 60 * 60 * 1000);
    });
  }

  function segmentMarkup(segment, index) {
    const pieces = String(segment.text || "").match(/\s+|[^\s]+/g) || [];
    let wordIndex = 0;
    const words = segment.words || [];
    const annotations = segment.auto_corrections || [];
    const markup = pieces.map(piece => {
      if (/^\s+$/.test(piece)) return escapeHtml(piece);
      const word = words[wordIndex] || {};
      const token = piece.replace(/[^\w\u00C0-\u024F]/g, "").toLocaleLowerCase();
      const annotation = annotations.find(item => String(item.correct || "").toLocaleLowerCase() === token);
      const low = word.probability != null && Number(word.probability) < 0.5;
      const classes = [low ? "low-confidence" : "", annotation ? "auto-corrected" : ""].filter(Boolean).join(" ");
      wordIndex += 1;
      return `<span class="${classes}" ${low ? `title="Încredere Whisper: ${Math.round(Number(word.probability) * 100)}%"` : ""}>${escapeHtml(piece)}</span>`;
    }).join("");
    const correctionButtons = annotations.map(item => `<button class="undo-auto" data-undo-event="${escapeHtml(item.event_id)}" data-segment-id="${escapeHtml(segment.id)}" title="Anulează corectarea automată ${escapeHtml(item.correct)}">↶ ${escapeHtml(item.correct)}</button>`).join("");
    const confidence = segment.confidence == null ? "" : `<span class="confidence-chip ${segment.confidence < 0.5 ? "low" : ""}">${Math.round(segment.confidence * 100)}%</span>`;
    return `<article class="segment-row ${segment.id === state.selectedSegmentId ? "selected" : ""}" data-segment-row="${escapeHtml(segment.id)}">
      <div class="segment-number">${String(index + 1).padStart(2, "0")}</div>
      <div class="segment-time"><label><span>IN</span><input class="time-input" data-time="start" data-segment-id="${escapeHtml(segment.id)}" type="number" min="0" step="0.01" value="${Number(segment.start || 0).toFixed(2)}" aria-label="Timp de început"></label><label><span>OUT</span><input class="time-input" data-time="end" data-segment-id="${escapeHtml(segment.id)}" type="number" min="0" step="0.01" value="${Number(segment.end || 0).toFixed(2)}" aria-label="Timp de sfârșit"></label></div>
      <div class="segment-body"><div class="segment-text" contenteditable="true" role="textbox" aria-label="Textul segmentului ${index + 1}" data-edit-segment="${escapeHtml(segment.id)}" spellcheck="true">${markup}</div><div class="segment-markers">${correctionButtons}</div></div><div class="segment-aux">${confidence}<span>${formatDuration(Number(segment.end || 0) - Number(segment.start || 0))}</span></div>
    </article>`;
  }

  function renderEditor() {
    const project = state.project;
    const list = $("#segmentList");
    if (!project) {
      $("#editorSubtitle").textContent = "Alege un proiect pentru a începe editarea.";
      $("#mediaPanel").innerHTML = `<div class="media-placeholder"><span>▶</span><strong>Deschide un proiect pentru a reda media</strong><button class="button secondary small" data-goto="projects">Vezi proiectele</button></div>`;
      list.innerHTML = `<div class="empty-state compact"><strong>Niciun segment încă</strong><p>Începe o transcriere sau deschide un proiect salvat.</p></div>`;
      $("#segmentCount").textContent = "0";
      $("#projectInfo").innerHTML = `<div><span>Proiect</span><b>—</b></div><div><span>Durată</span><b>—</b></div><div><span>Limbă</span><b>—</b></div><div><span>Segmente</span><b>—</b></div>`;
      $("#undoButton").disabled = true;
      $("#redoButton").disabled = true;
      return;
    }
    const segments = project.segments || [];
    $("#editorSubtitle").textContent = `${project.name} · ${project.source_name || "media"}`;
    const extension = (project.source_name || "").split(".").pop().toLowerCase();
    const tag = ["mp4", "mkv", "mov", "avi", "webm", "m4v"].includes(extension) ? "video" : "audio";
    $("#mediaPanel").innerHTML = `<${tag} id="mediaPlayer" controls preload="metadata" src="${escapeHtml(project.media_url || "")}"></${tag}>`;
    $("#segmentCount").textContent = String(segments.length);
    list.innerHTML = segments.length ? segments.map(segmentMarkup).join("") : `<div class="empty-state compact"><strong>Transcrierea nu are segmente</strong><p>${project.status === "error" ? escapeHtml(project.error || "A apărut o eroare.") : "Așteaptă finalizarea jobului sau rulează din nou transcrierea."}</p></div>`;
    const lowCount = segments.reduce((count, segment) => count + (segment.words || []).filter(word => word.probability != null && word.probability < 0.5).length, 0);
    const allConf = segments.flatMap(segment => (segment.words || []).map(word => Number(word.probability)).filter(value => Number.isFinite(value)));
    const average = allConf.length ? Math.round(allConf.reduce((sum, value) => sum + value, 0) / allConf.length * 100) : null;
    $("#projectInfo").innerHTML = `<div><span>Proiect</span><b title="${escapeHtml(project.name)}">${escapeHtml(project.name)}</b></div><div><span>Durată</span><b>${formatDuration(project.duration || segments.at(-1)?.end || 0)}</b></div><div><span>Limbă</span><b>${escapeHtml((project.language || "auto").toUpperCase())}</b></div><div><span>Segmente</span><b>${segments.length}</b></div>`;
    $("#qualityValue").textContent = average == null ? "—" : `${average}%`;
    $("#qualityRing").style.setProperty("--score", `${average || 0}%`);
    $("#qualityLabel").textContent = average == null ? "Așteaptă transcrierea" : average >= 85 ? "Încredere foarte bună" : average >= 65 ? "Încredere bună" : "Necesită verificare";
    $("#qualitySub").textContent = average == null ? "Modelul nu a raportat scoruri" : `${allConf.length} cuvinte evaluate · probabilitate Whisper`;
    $("#qualityTips").innerHTML = lowCount ? `<span>•</span> ${lowCount} cuvinte cu încredere sub 50%.` : `<span>•</span> Nu sunt cuvinte cu încredere scăzută.`;
    $("#undoButton").disabled = state.undo.length === 0;
    $("#redoButton").disabled = state.redo.length === 0;
    syncStyleInputs(project.style || {});
    const player = $("#mediaPlayer");
    if (player) player.addEventListener("timeupdate", syncActiveSegment);
  }

  function syncStyleInputs(style) {
    if (!$("#styleFont")) return;
    $("#styleFont").value = style.font_name || "Arial";
    $("#styleSize").value = style.font_size || 48;
    $("#styleColor").value = style.color || "#ffffff";
    $("#styleOutline").value = style.outline_color || "#000000";
    $("#stylePosition").value = style.position || "bottom";
    $("#styleKaraoke").checked = Boolean(style.karaoke);
  }

  function syncActiveSegment() {
    const player = $("#mediaPlayer");
    if (!player || !state.project) return;
    const active = (state.project.segments || []).find(segment => player.currentTime >= segment.start && player.currentTime <= segment.end);
    if (!active || active.id === state.selectedSegmentId) return;
    state.selectedSegmentId = active.id;
    $$(".segment-row").forEach(row => row.classList.toggle("selected", row.dataset.segmentRow === active.id));
    const row = $(`[data-segment-row="${CSS.escape(active.id)}"]`);
    if (row) row.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function pushUndo(snapshot = state.project) {
    if (!snapshot) return;
    state.undo.push(clone(snapshot));
    if (state.undo.length > 80) state.undo.shift();
    state.redo = [];
    updateUndoButtons();
  }

  function updateUndoButtons() {
    $("#undoButton").disabled = !state.undo.length;
    $("#redoButton").disabled = !state.redo.length;
  }

  function undo() {
    if (!state.project || !state.undo.length) return;
    state.redo.push(clone(state.project));
    state.project = state.undo.pop();
    state.selectedSegmentId = state.project.segments?.[0]?.id || null;
    renderEditor();
    updateUndoButtons();
  }

  function redo() {
    if (!state.project || !state.redo.length) return;
    state.undo.push(clone(state.project));
    state.project = state.redo.pop();
    state.selectedSegmentId = state.project.segments?.[0]?.id || null;
    renderEditor();
    updateUndoButtons();
  }

  function saveEditorState() {
    if (!state.project) return null;
    return api(`/api/projects/${encodeURIComponent(state.project.id)}`, { method: "PUT", body: { segments: state.project.segments, style: state.project.style, name: state.project.name } });
  }

  async function saveProject() {
    if (!state.project) { toast("Deschide un proiect mai întâi.", "error"); return; }
    try {
      state.project = await saveEditorState();
      toast("Proiectul a fost salvat.");
      loadProjects();
    } catch (error) { toast(`Salvare eșuată: ${error.message}`, "error"); }
  }

  async function saveCorrections() {
    if (!state.project) { toast("Deschide un proiect mai întâi.", "error"); return; }
    try {
      state.project = await saveEditorState();
      const response = await api(`/api/projects/${encodeURIComponent(state.project.id)}/corrections`, {
        method: "POST",
        body: {
          original_text: state.project.baseline_text || "",
          corrected_text: (state.project.segments || []).map(segment => segment.text || "").join(" "),
          language: state.project.language || "auto",
        },
      });
      toast(response.message || "Corecțiile au fost salvate în dicționar.");
      if (state.page === "dictionary") loadDictionary();
    } catch (error) { toast(`Nu am putut salva corecțiile: ${error.message}`, "error"); }
  }

  function selectedSegmentIndex() {
    return (state.project?.segments || []).findIndex(segment => segment.id === state.selectedSegmentId);
  }

  function splitSelected() {
    const index = selectedSegmentIndex();
    if (index < 0) { toast("Selectează un segment mai întâi.", "error"); return; }
    const segment = state.project.segments[index];
    const words = String(segment.text || "").trim().split(/\s+/).filter(Boolean);
    if (words.length < 2) { toast("Segmentul are nevoie de cel puțin două cuvinte pentru split.", "error"); return; }
    let cut = -1;
    for (let i = 0; i < words.length - 1; i++) if (/[.!?,;:]$/.test(words[i])) { cut = i + 1; break; }
    if (cut <= 0 || cut >= words.length) cut = Math.ceil(words.length / 2);
    const leftText = words.slice(0, cut).join(" ");
    const rightText = words.slice(cut).join(" ");
    const ratio = leftText.length / Math.max(1, leftText.length + rightText.length);
    const middle = segment.start + (segment.end - segment.start) * ratio;
    pushUndo();
    const left = { ...segment, text: leftText, end: middle, words: [] };
    const right = { ...segment, id: `${segment.id}-split-${Date.now().toString(36)}`, text: rightText, start: middle, words: [], auto_corrections: [] };
    state.project.segments.splice(index, 1, left, right);
    state.selectedSegmentId = right.id;
    renderEditor();
  }

  function mergeSelected() {
    const index = selectedSegmentIndex();
    if (index <= 0) { toast("Alege un segment care are unul anterior.", "error"); return; }
    pushUndo();
    const previous = state.project.segments[index - 1];
    const current = state.project.segments[index];
    previous.end = current.end;
    previous.text = `${previous.text.trim()} ${current.text.trim()}`.trim();
    previous.words = [...(previous.words || []), ...(current.words || [])];
    previous.auto_corrections = [...(previous.auto_corrections || []), ...(current.auto_corrections || [])];
    state.project.segments.splice(index, 1);
    state.selectedSegmentId = previous.id;
    renderEditor();
  }

  async function undoAutoCorrection(eventId, segmentId) {
    try {
      state.project = await api(`/api/projects/${encodeURIComponent(state.project.id)}/undo-correction`, { method: "POST", body: { event_id: eventId, segment_id: segmentId } });
      renderEditor();
      toast("Corectarea automată a fost anulată în proiect.");
    } catch (error) { toast(error.message, "error"); }
  }

  async function exportProject() {
    if (!state.project) { toast("Deschide un proiect mai întâi.", "error"); return; }
    try {
      state.project = await saveEditorState();
      const format = $("#exportFormat").value;
      const anchor = document.createElement("a");
      anchor.href = `/api/projects/${encodeURIComponent(state.project.id)}/export/${format}`;
      anchor.download = `${state.project.name}.${format}`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
    } catch (error) { toast(error.message, "error"); }
  }

  function updateStyle() {
    if (!state.project) { toast("Deschide un proiect pentru a salva stilul.", "error"); return; }
    pushUndo();
    state.project.style = {
      ...(state.project.style || {}),
      font_name: $("#styleFont").value.trim() || "Arial",
      font_size: Number($("#styleSize").value) || 48,
      color: $("#styleColor").value,
      outline_color: $("#styleOutline").value,
      position: $("#stylePosition").value,
      karaoke: $("#styleKaraoke").checked,
    };
    saveEditorState().then(project => { state.project = project; toast("Stilul exportului a fost salvat."); }).catch(error => toast(error.message, "error"));
  }

  async function loadDictionary(query = "") {
    try {
      const response = await api(`/api/dictionary?q=${encodeURIComponent(query)}`);
      state.dictionary = response.entries || [];
      renderDictionary(response.stats);
    } catch (error) { toast(`Dicționar indisponibil: ${error.message}`, "error"); }
  }

  function renderDictionary(stats = {}) {
    const threshold = Number(state.settings?.min_confirmations || 2);
    $("#confirmationCount").textContent = `${threshold} ${threshold === 1 ? "confirmare" : "confirmări"}`;
    $("#dictionaryMetrics").innerHTML = [
      metricCard("REGULI ÎNVĂȚATE", stats.total_entries || 0, "Perechi salvate în dicționar", "▤", "blue"),
      metricCard("REGULI ACTIVE", stats.active_entries || 0, "Disponibile la transcriere", "✓", "green"),
      metricCard("APLICĂRI AUTOMATE", stats.auto_applied || 0, "Corecții asistate de dicționar", "↻", "violet"),
      metricCard("RATA DE ÎMBUNĂTĂȚIRE", `${Math.round((stats.improvement_rate || 0) * 100)}%`, "Aplicări păstrate de utilizator", "↗", "orange"),
    ].join("");
    const rows = $("#dictionaryRows");
    if (!state.dictionary.length) {
      rows.innerHTML = `<tr><td colspan="6"><div class="empty-state compact"><strong>Dicționarul este gol</strong><p>Corectează o transcriere și salvează diferențele pentru a învăța termeni noi.</p></div></td></tr>`;
      $("#dictionaryFooter").textContent = "0 reguli";
      return;
    }
    rows.innerHTML = state.dictionary.map(entry => {
      const mature = entry.frequency >= threshold;
      const active = Boolean(entry.active);
      const status = !active ? ["disabled", "Dezactivată"] : mature ? ["auto", "Automată"] : ["learning", "În învățare"];
      const context = [entry.context_before && `… ${entry.context_before}`, entry.context_after && `${entry.context_after} …`].filter(Boolean).join(" · ") || "Context liber";
      if (state.editingEntry === entry.id) {
        return `<tr data-dictionary-row="${entry.id}" class="editing"><td><input class="table-input" data-edit-wrong value="${escapeHtml(entry.wrong)}" aria-label="Transcriere greșită"></td><td><input class="table-input" data-edit-correct value="${escapeHtml(entry.correct)}" aria-label="Corectare"></td><td><input class="table-input" data-edit-language value="${escapeHtml(entry.language)}" aria-label="Limbă"></td><td>${entry.frequency}</td><td><span class="rule-status ${status[0]}">${status[1]}</span></td><td class="table-actions"><button class="mini-action save-entry" title="Salvează">✓</button><button class="mini-action cancel-entry" title="Anulează">×</button></td></tr>`;
      }
      return `<tr data-dictionary-row="${entry.id}"><td><span class="wrong-term">${escapeHtml(entry.wrong)}</span><small class="context-text">${escapeHtml(context)}</small></td><td><span class="correct-term">${escapeHtml(entry.correct)}</span></td><td><span class="lang-pill">${escapeHtml((entry.language || "auto").toUpperCase())}</span><small class="context-text">${escapeHtml(context)}</small></td><td><span class="frequency">${entry.frequency}×</span><small class="context-text">${entry.confidence == null ? "confirmat de utilizator" : `încredere ${Math.round(entry.confidence * 100)}%`}</small></td><td><span class="rule-status ${status[0]}"><i></i>${status[1]}</span></td><td class="table-actions"><button class="mini-action edit-entry" title="Editează" aria-label="Editează">✎</button><button class="mini-action toggle-entry" title="${active ? "Dezactivează" : "Activează"}" aria-label="${active ? "Dezactivează" : "Activează"}">${active ? "⊘" : "✓"}</button><button class="mini-action delete-entry" title="Șterge" aria-label="Șterge">×</button></td></tr>`;
    }).join("");
    $("#dictionaryFooter").textContent = `${state.dictionary.length} ${state.dictionary.length === 1 ? "regulă" : "reguli"} · rata de îmbunătățire măsoară aplicări nedebifate`;
  }

  async function handleDictionaryAction(event) {
    const row = event.target.closest("tr[data-dictionary-row]");
    if (!row) return;
    const id = row.dataset.dictionaryRow;
    const entry = state.dictionary.find(item => String(item.id) === id);
    try {
      if (event.target.closest(".edit-entry")) { state.editingEntry = Number(id); renderDictionary(); }
      else if (event.target.closest(".cancel-entry")) { state.editingEntry = null; renderDictionary(); }
      else if (event.target.closest(".save-entry")) {
        const body = { wrong: $(`[data-edit-wrong]`, row).value, correct: $(`[data-edit-correct]`, row).value, language: $(`[data-edit-language]`, row).value };
        await api(`/api/dictionary/${id}`, { method: "PATCH", body });
        state.editingEntry = null;
        await loadDictionary($("#dictionarySearch").value.trim());
        toast("Regula a fost actualizată.");
      } else if (event.target.closest(".toggle-entry")) {
        await api(`/api/dictionary/${id}`, { method: "PATCH", body: { active: !Boolean(entry?.active) } });
        await loadDictionary($("#dictionarySearch").value.trim());
        toast(entry?.active ? "Regula a fost dezactivată." : "Regula a fost activată.");
      } else if (event.target.closest(".delete-entry")) {
        if (!window.confirm(`Ștergi regula „${entry?.wrong} → ${entry?.correct}”?`)) return;
        await api(`/api/dictionary/${id}`, { method: "DELETE" });
        await loadDictionary($("#dictionarySearch").value.trim());
        toast("Regula a fost ștearsă.");
      }
    } catch (error) { toast(error.message, "error"); }
  }

  async function renderSettings() {
    if (!state.settings) {
      try { state.settings = await api("/api/settings"); } catch (error) { toast(error.message, "error"); return; }
    }
    $("#settingsTheme").value = state.settings.theme || "dark";
    $("#settingsModel").value = state.settings.default_model || "base";
    $("#settingsLanguage").value = state.settings.default_language || "auto";
    $("#minConfirmations").value = state.settings.min_confirmations || 2;
    $("#contextMatching").checked = Boolean(state.settings.context_matching);
    $("#providerCards").innerHTML = Object.entries(PROVIDERS).map(([key, provider]) => {
      const configured = state.settings.providers?.[key]?.configured;
      const model = state.settings.providers?.[key]?.model || "";
      const base = state.settings.providers?.[key]?.base_url || "";
      return `<article class="provider-card"><div class="provider-card-head"><div><span class="provider-mark">${key === "gemini" ? "✦" : key === "nvidia" ? "N" : key === "anthropic" ? "A" : "↗"}</span><div><h3>${provider.label}</h3><p>${provider.hint}</p></div></div><span class="provider-indicator ${configured ? "configured" : ""}"><i></i>${configured ? "Configurat" : "Neconfigurat"}</span></div><div class="provider-fields"><label class="field"><span>Model</span><input id="provider-${key}-model" value="${escapeHtml(model)}" placeholder="Numele modelului"></label><label class="field"><span>Base URL / endpoint</span><input id="provider-${key}-base" value="${escapeHtml(base)}" placeholder="${escapeHtml(provider.placeholder)}"></label><label class="field key-field"><span>API key <small>${configured ? "cheie salvată · lăsați gol pentru a păstra" : "opțional"}</small></span><input type="password" autocomplete="new-password" id="provider-${key}-key" placeholder="${configured ? "••••••••••••••••" : "Lipește cheia API"}"></label><label class="clear-key"><input type="checkbox" id="provider-${key}-clear"> Șterge cheia salvată</label></div></article>`;
    }).join("");
    applyTheme(state.settings.theme || "dark");
  }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme === "light" ? "light" : "dark";
    const meta = $("meta[name='theme-color']");
    if (meta) meta.content = theme === "light" ? "#f4f6fa" : "#101217";
  }

  async function saveSettings() {
    const providers = {};
    for (const key of Object.keys(PROVIDERS)) {
      providers[key] = {
        model: $(`#provider-${key}-model`)?.value || "",
        base_url: $(`#provider-${key}-base`)?.value || "",
        api_key: $(`#provider-${key}-key`)?.value || "",
        clear_api_key: Boolean($(`#provider-${key}-clear`)?.checked),
      };
    }
    const changes = {
      theme: $("#settingsTheme").value,
      default_model: $("#settingsModel").value,
      default_language: $("#settingsLanguage").value,
      min_confirmations: Number($("#minConfirmations").value) || 2,
      context_matching: $("#contextMatching").checked,
      providers,
    };
    try {
      state.settings = await api("/api/settings", { method: "PUT", body: changes });
      applyTheme(state.settings.theme);
      $("#settingsSaved").textContent = "Salvat local · acum";
      toast("Setările au fost salvate pe acest dispozitiv.");
      renderSettings();
    } catch (error) { toast(error.message, "error"); }
  }

  function setSettingsTab(name) {
    $$(".settings-tab").forEach(tab => tab.classList.toggle("active", tab.dataset.settingsTab === name));
    $$(".settings-section").forEach(section => section.classList.toggle("active", section.id === `settings-${name}`));
  }

  function renderChatContext() {
    const box = $("#chatContext");
    if (!box) return;
    if (!state.project) {
      box.innerHTML = `<div class="context-icon">▤</div><strong>Niciun proiect selectat</strong><p>Deschide un proiect în editor. Chatul va primi segmentele, stilul și termenii din dicționar.</p><button class="button secondary small" data-goto="projects">Alege proiect</button>`;
      return;
    }
    const corrections = (state.dictionary || []).length;
    box.innerHTML = `<div class="context-icon active">✓</div><strong>${escapeHtml(state.project.name)}</strong><p>${(state.project.segments || []).length} segmente · ${escapeHtml((state.project.language || "auto").toUpperCase())} · ${corrections} reguli în dicționar</p><button class="button secondary small" data-goto="editor">Deschide editorul</button>`;
  }

  function previewValue(value, fallback) {
    if (value === undefined || value === null || value === "") return fallback;
    return typeof value === "object" ? JSON.stringify(value) : String(value);
  }

  function renderChatMessages() {
    const host = $("#chatMessages");
    if (!state.chatLog.length) {
      host.innerHTML = `<div class="chat-welcome"><div class="welcome-spark">✦</div><h2>Cu ce te ajut?</h2><p>Alege un proiect și cere o modificare. Vei vedea un preview înainte de aplicare.</p><div class="prompt-suggestions"><button data-prompt="Împarte segmentele mai lungi de 5 secunde.">Împarte segmentele peste 5 s <span>↗</span></button><button data-prompt="Pune textul galben cu contur negru, jos.">Stil galben cu contur negru <span>↗</span></button><button data-prompt="Tradu subtitrarea în engleză.">Tradu în engleză <span>↗</span></button><button data-prompt="Formatează ca subtitrare pentru TikTok, mare și centrată.">Format TikTok <span>↗</span></button></div></div>`;
      return;
    }
    host.innerHTML = state.chatLog.map((item, index) => {
      if (item.role === "user") return `<div class="message user-message"><div class="message-avatar">TU</div><div class="message-content"><span class="message-label">Tu</span><p>${escapeHtml(item.text)}</p></div></div>`;
      const preview = item.preview && item.preview.changes?.length ? `<div class="action-preview"><div class="preview-head"><div><span class="eyebrow">PREVIEW MODIFICĂRI</span><strong>${item.preview.changes.length} schimbări propuse</strong></div><span class="badge badge-review">NEAPLICAT</span></div><div class="preview-diff">${item.preview.changes.slice(0, 12).map(change => `<div class="diff-line"><span>${escapeHtml(previewValue(change.before, change.segment_id || change.type))}</span><b>→</b><span>${escapeHtml(previewValue(change.after, change.parts ? `${change.parts} segmente` : change.type))}</span></div>`).join("")}${item.preview.changes.length > 12 ? `<small>+${item.preview.changes.length - 12} modificări</small>` : ""}</div><div class="preview-actions"><button class="button secondary small cancel-preview" data-message-index="${index}">Anulează</button><button class="button primary small apply-preview" data-message-index="${index}">Aplică modificările</button></div></div>` : "";
      return `<div class="message assistant-message"><div class="message-avatar ai-orb">✦</div><div class="message-content"><span class="message-label">Subtitle assistant</span><p>${escapeHtml(item.text || "Am analizat cererea.")}</p>${preview}</div></div>`;
    }).join("");
    if (state.chatBusy) host.insertAdjacentHTML("beforeend", `<div class="message assistant-message typing-message"><div class="message-avatar ai-orb">✦</div><div class="typing-dots"><i></i><i></i><i></i></div></div>`);
    host.scrollTop = host.scrollHeight;
  }

  async function sendChat(text = $("#chatInput").value.trim()) {
    if (!text || state.chatBusy) return;
    if (!state.project) { toast("Alege un proiect din Editor înainte de a folosi chatul.", "error"); return; }
    state.chatLog.push({ role: "user", text });
    $("#chatInput").value = "";
    state.chatBusy = true;
    renderChatMessages();
    try {
      const response = await api(`/api/chat/${encodeURIComponent(state.project.id)}`, { method: "POST", body: { message: text, provider: $("#chatProvider").value } });
      state.chatLog.push({ role: "assistant", text: response.message || "Am pregătit răspunsul.", preview: response.changes?.length ? { actions: response.actions, changes: response.changes, project: response.preview } : null });
      if (response.configured === false) toast("Configurează un provider AI în Setări pentru a activa chatul.", "error");
    } catch (error) {
      state.chatLog.push({ role: "assistant", text: `Nu am putut obține o propunere: ${error.message}` });
    } finally {
      state.chatBusy = false;
      renderChatMessages();
    }
  }

  async function applyChatPreview(index) {
    const item = state.chatLog[index];
    if (!item?.preview || !state.project) return;
    const before = clone(state.project);
    try {
      const result = await api(`/api/projects/${encodeURIComponent(state.project.id)}/apply-chat`, { method: "POST", body: { actions: item.preview.actions } });
      state.project = result.project;
      pushUndo(before);
      item.preview = null;
      item.text += " — modificările au fost aplicate.";
      renderChatMessages();
      renderChatContext();
      toast("Modificările propuse au fost aplicate.");
    } catch (error) { toast(`Nu am putut aplica modificările: ${error.message}`, "error"); }
  }

  function cancelChatPreview(index) {
    if (state.chatLog[index]) {
      state.chatLog[index].preview = null;
      state.chatLog[index].text += " — propunerea a fost anulată.";
      renderChatMessages();
    }
  }

  function bindEvents() {
    document.addEventListener("click", event => {
      const nav = event.target.closest("[data-page]");
      if (nav) { setPage(nav.dataset.page); return; }
      const goto = event.target.closest("[data-goto]");
      if (goto) { setPage(goto.dataset.goto); return; }
      const open = event.target.closest("[data-open-project]");
      if (open) { loadProject(open.dataset.openProject); return; }
      const remove = event.target.closest("[data-delete-project]");
      if (remove) { deleteProject(remove.dataset.deleteProject); return; }
      const queueRemove = event.target.closest("[data-remove-queue]");
      if (queueRemove) { state.queue.splice(Number(queueRemove.dataset.removeQueue), 1); renderQueue(); return; }
      const autoUndo = event.target.closest("[data-undo-event]");
      if (autoUndo) { undoAutoCorrection(autoUndo.dataset.undoEvent, autoUndo.dataset.segmentId); return; }
      const suggestion = event.target.closest("[data-prompt]");
      if (suggestion) { $("#chatInput").value = suggestion.dataset.prompt; $("#chatInput").focus(); return; }
      const apply = event.target.closest(".apply-preview");
      if (apply) { applyChatPreview(Number(apply.dataset.messageIndex)); return; }
      const cancel = event.target.closest(".cancel-preview");
      if (cancel) { cancelChatPreview(Number(cancel.dataset.messageIndex)); return; }
      const row = event.target.closest("[data-segment-row]");
      if (row && !event.target.closest("input,button,[contenteditable='true']")) {
        const segment = state.project?.segments?.find(item => item.id === row.dataset.segmentRow);
        if (segment) {
          state.selectedSegmentId = segment.id;
          $("#mediaPlayer")?.pause();
          if ($("#mediaPlayer")) $("#mediaPlayer").currentTime = segment.start;
          $$(".segment-row").forEach(item => item.classList.toggle("selected", item === row));
        }
      }
    });

    $("#browseFiles").addEventListener("click", event => { event.stopPropagation(); $("#fileInput").click(); });
    $("#dropZone").addEventListener("click", event => { if (event.target.id !== "browseFiles") $("#fileInput").click(); });
    $("#dropZone").addEventListener("keydown", event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); $("#fileInput").click(); } });
    $("#fileInput").addEventListener("change", event => { addFiles(event.target.files); event.target.value = ""; });
    ["dragenter", "dragover"].forEach(name => $("#dropZone").addEventListener(name, event => { event.preventDefault(); $("#dropZone").classList.add("dragover"); }));
    ["dragleave", "drop"].forEach(name => $("#dropZone").addEventListener(name, event => { event.preventDefault(); $("#dropZone").classList.remove("dragover"); }));
    $("#dropZone").addEventListener("drop", event => addFiles(event.dataTransfer.files));
    $("#startQueue").addEventListener("click", startQueue);
    $("#clearQueue").addEventListener("click", () => { state.queue = state.queue.filter(item => item.status === "working"); renderQueue(); });
    $("#languageSelect").addEventListener("change", event => $("#customLanguageField").classList.toggle("hidden", event.target.value !== "other"));
    $("#refreshProjects").addEventListener("click", loadProjects);
    $("#saveProject").addEventListener("click", saveProject);
    $("#saveCorrections").addEventListener("click", saveCorrections);
    $("#undoButton").addEventListener("click", undo);
    $("#redoButton").addEventListener("click", redo);
    $("#splitButton").addEventListener("click", splitSelected);
    $("#mergeButton").addEventListener("click", mergeSelected);
    $("#exportButton").addEventListener("click", exportProject);
    $("#saveStyle").addEventListener("click", updateStyle);
    $("#dictionaryRows").addEventListener("click", handleDictionaryAction);
    let searchTimer;
    $("#dictionarySearch").addEventListener("input", event => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => loadDictionary(event.target.value.trim()), 220);
    });
    $("#exportDictionaryJson").addEventListener("click", () => { window.location.href = "/api/dictionary/export?format=json"; });
    $("#exportDictionaryCsv").addEventListener("click", () => { window.location.href = "/api/dictionary/export?format=csv"; });
    $("#dictionaryImport").addEventListener("change", async event => {
      const file = event.target.files[0];
      if (!file) return;
      try {
        const form = new FormData(); form.append("file", file, file.name);
        const result = await api("/api/dictionary/import", { method: "POST", body: form });
        await loadDictionary(); toast(`Importate ${result.imported} reguli.`);
      } catch (error) { toast(error.message, "error"); }
      event.target.value = "";
    });
    $("#saveSettings").addEventListener("click", saveSettings);
    $("#settingsTheme").addEventListener("change", event => applyTheme(event.target.value));
    $(".settings-nav").addEventListener("click", event => { const tab = event.target.closest("[data-settings-tab]"); if (tab) setSettingsTab(tab.dataset.settingsTab); });
    $("#mobileMenu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
    $("#themeToggle").addEventListener("click", async () => {
      const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
      applyTheme(next);
      $("#settingsTheme").value = next;
      try { state.settings = await api("/api/settings", { method: "PUT", body: { theme: next } }); } catch (_) { /* tema locală rămâne activă */ }
    });
    $("#openSettings").addEventListener("click", () => setPage("settings"));
    $("#sendChat").addEventListener("click", () => sendChat());
    $("#chatInput").addEventListener("keydown", event => {
      if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); sendChat(); }
    });
    $("#chatMessages").addEventListener("click", event => {
      const prompt = event.target.closest("[data-prompt]");
      if (prompt) { $("#chatInput").value = prompt.dataset.prompt; $("#chatInput").focus(); }
    });

    const editorList = $("#segmentList");
    editorList.addEventListener("focusin", event => {
      if (event.target.matches("[contenteditable='true'], .time-input")) state.focusSnapshot = clone(state.project);
    });
    editorList.addEventListener("input", event => {
      const id = event.target.dataset.editSegment;
      if (id && state.project) {
        const segment = state.project.segments.find(item => item.id === id);
        if (segment) segment.text = event.target.innerText.replace(/\u00a0/g, " ").trim();
      }
    });
    editorList.addEventListener("change", event => {
      if (!event.target.matches(".time-input") || !state.project) return;
      const segment = state.project.segments.find(item => item.id === event.target.dataset.segmentId);
      if (segment) {
        segment[event.target.dataset.time] = Math.max(0, Number(event.target.value) || 0);
        if (segment.end < segment.start) segment.end = segment.start;
      }
      commitFocusSnapshot();
      const row = event.target.closest("[data-segment-row]");
      if (row && segment) {
        row.querySelectorAll(".time-input").forEach(input => { input.value = Number(segment[input.dataset.time]).toFixed(2); });
      }
    });
    editorList.addEventListener("focusout", event => {
      if (event.target.matches("[contenteditable='true']")) {
        const id = event.target.dataset.editSegment;
        const segment = state.project?.segments?.find(item => item.id === id);
        if (segment) segment.text = event.target.innerText.replace(/\u00a0/g, " ").trim();
        commitFocusSnapshot();
      }
    });
    editorList.addEventListener("click", event => {
      const button = event.target.closest("[data-undo-event]");
      if (button) return;
      const row = event.target.closest("[data-segment-row]");
      if (row && !event.target.closest("input,button,[contenteditable='true']")) {
        const segment = state.project?.segments?.find(item => item.id === row.dataset.segmentRow);
        if (segment) {
          state.selectedSegmentId = segment.id;
          if ($("#mediaPlayer")) $("#mediaPlayer").currentTime = segment.start;
          $$(".segment-row").forEach(item => item.classList.toggle("selected", item === row));
        }
      }
    });
    document.addEventListener("keydown", event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
        const editableText = event.target.closest("input,textarea");
        const inSubtitleText = Boolean(event.target.closest("[contenteditable='true']"));
        if (!editableText || inSubtitleText) {
          event.preventDefault();
          commitFocusSnapshot();
          if (event.shiftKey) redo(); else undo();
        }
      }
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && state.page === "editor") { event.preventDefault(); splitSelected(); }
      if (state.page === "editor" && !event.target.closest("input,textarea,[contenteditable='true']") && ["ArrowDown", "ArrowUp"].includes(event.key)) {
        const segments = state.project?.segments || [];
        if (!segments.length) return;
        event.preventDefault();
        const current = Math.max(0, selectedSegmentIndex());
        const next = Math.max(0, Math.min(segments.length - 1, current + (event.key === "ArrowDown" ? 1 : -1)));
        state.selectedSegmentId = segments[next].id;
        $(`[data-segment-row="${CSS.escape(state.selectedSegmentId)}"]`)?.click();
      }
    });
  }

  function commitFocusSnapshot() {
    if (!state.focusSnapshot) return;
    if (state.project && JSON.stringify(state.focusSnapshot) !== JSON.stringify(state.project)) pushUndo(state.focusSnapshot);
    state.focusSnapshot = null;
    updateUndoButtons();
  }

  async function boot() {
    i18n?.apply();
    bindEvents();
    try {
      state.settings = await api("/api/settings");
      applyTheme(state.settings.theme || "dark");
      syncTranscriptionDefaults();
    } catch (error) { showNotice(`Nu am putut încărca setările: ${error.message}`, "error"); }
    await Promise.all([loadStatus(), loadProjects(), loadDictionary()]);
    renderChatContext();
    renderEditor();
  }

  boot();
})();
