let currentMediaId = null;
let currentTranscript = "";
const $ = (id) => document.getElementById(id);
const status = (message = "", error = false) => { $("status").textContent = message; $("status").classList.toggle("error", error); };

function setBusy(busy, message = "") {
  $("uploadButton").disabled = busy || !$("fileInput").files.length;
  $("analyzeButton").disabled = busy;
  $("askButton").disabled = busy || !currentMediaId;
  $("questionInput").disabled = busy || !currentMediaId;
  if (message) status(message);
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}

function renderNotes(notes) {
  $("emptyNotes").classList.add("hidden");
  const content = $("notesContent");
  content.classList.remove("hidden");
  const list = (items) => items?.length ? `<ul>${items.map(x => `<li>${escapeHtml(x)}</li>`).join("")}</ul>` : `<p class="summary">None stated in the transcript.</p>`;
  content.innerHTML = `<h2 class="notes-title">${escapeHtml(notes.title)}</h2>
    <p class="summary">${escapeHtml(notes.summary)}</p>
    <div class="note-block"><h3>Key points</h3>${list(notes.key_points)}</div>
    <div class="note-block"><h3>Decisions</h3>${list(notes.decisions)}</div>
    <div class="note-block"><h3>Action items</h3>${list(notes.action_items)}</div>`;
  $("copyNotes").disabled = false;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[ch]));
}

function activate(data) {
  currentMediaId = data.media_id;
  currentTranscript = data.transcript;
  renderNotes(data.notes);
  $("questionInput").disabled = false;
  $("askButton").disabled = false;
  $("answerList").innerHTML = `<div class="assistant-message"><span class="ai-mark">✳</span><p>Ready. Ask a question and I’ll look for the answer in the transcript.</p></div>`;
  status("Done — transcript analyzed and ready for questions.");
}

$("fileInput").addEventListener("change", () => {
  const file = $("fileInput").files[0];
  $("fileLabel").innerHTML = file ? `<span>${escapeHtml(file.name)}</span>` : `Drop a recording here or <span>browse files</span>`;
  $("uploadButton").disabled = !file;
});

$("dropzone").addEventListener("dragover", e => { e.preventDefault(); $("dropzone").classList.add("dragover"); });
$("dropzone").addEventListener("dragleave", () => $("dropzone").classList.remove("dragover"));
$("dropzone").addEventListener("drop", e => {
  e.preventDefault(); $("dropzone").classList.remove("dragover");
  if (e.dataTransfer.files.length) { $("fileInput").files = e.dataTransfer.files; $("fileInput").dispatchEvent(new Event("change")); }
});

$("uploadTab").addEventListener("click", () => {
  $("uploadTab").classList.add("active"); $("pasteTab").classList.remove("active");
  $("uploadTab").setAttribute("aria-selected", "true"); $("pasteTab").setAttribute("aria-selected", "false");
  $("uploadPane").classList.remove("hidden"); $("pastePane").classList.add("hidden");
});
$("pasteTab").addEventListener("click", () => {
  $("pasteTab").classList.add("active"); $("uploadTab").classList.remove("active");
  $("pasteTab").setAttribute("aria-selected", "true"); $("uploadTab").setAttribute("aria-selected", "false");
  $("pastePane").classList.remove("hidden"); $("uploadPane").classList.add("hidden");
});

$("uploadButton").addEventListener("click", async () => {
  const file = $("fileInput").files[0]; if (!file) return;
  const body = new FormData(); body.append("file", file); body.append("language_style", $("languageStyle").value);
  setBusy(true, "Transcribing and preparing notes… longer recordings can take a little while.");
  try { activate(await requestJson("/api/transcribe", {method:"POST", body})); }
  catch (e) { status(e.message, true); }
  finally { setBusy(false); }
});

$("analyzeButton").addEventListener("click", async () => {
  const transcript = $("transcriptInput").value.trim();
  if (transcript.length < 20) { status("Paste at least a few sentences of transcript first.", true); return; }
  setBusy(true, "Creating notes and indexing the transcript…");
  try { activate(await requestJson("/api/analyze-transcript", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({transcript, language_style:$("languageStyle").value})})); }
  catch (e) { status(e.message, true); }
  finally { setBusy(false); }
});

$("askForm").addEventListener("submit", async e => {
  e.preventDefault(); const question = $("questionInput").value.trim(); if (!question || !currentMediaId) return;
  const list = $("answerList"); list.insertAdjacentHTML("beforeend", `<div class="question-bubble">${escapeHtml(question)}</div>`);
  $("questionInput").value = ""; setBusy(true, "Searching the transcript…");
  try {
    const result = await requestJson("/api/ask", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({media_id:currentMediaId, question})});
    list.insertAdjacentHTML("beforeend", `<div class="answer"><span class="ai-mark">✳</span><div class="answer-body"><p>${escapeHtml(result.answer).replace(/\n/g,"<br>")}</p><small>TRANSCRIPT EXCERPTS ${result.sources.map(n => `· ${n}`).join(" ")}</small></div></div>`);
    list.scrollTop = list.scrollHeight; status("");
  } catch (err) { status(err.message, true); }
  finally { setBusy(false); }
});

$("suggestions").addEventListener("click", e => {
  if (e.target.tagName !== "BUTTON" || !currentMediaId) return;
  $("questionInput").value = e.target.textContent; $("askForm").requestSubmit();
});

$("copyNotes").addEventListener("click", async () => {
  if (!currentTranscript) return;
  const n = document.querySelector("#notesContent");
  await navigator.clipboard.writeText(n.innerText + "\n\nTRANSCRIPT\n" + currentTranscript);
  status("Notes and transcript copied.");
});
