"""Simple NAS - cross-platform, local-network file storage."""

from __future__ import annotations

import hmac
import io
import logging
import math
import os
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import (
    Flask,
    after_this_request,
    jsonify,
    make_response,
    redirect,
    render_template_string,
    request,
    send_file,
    send_from_directory,
    url_for,
)
from PIL import Image, ImageEnhance, UnidentifiedImageError
from werkzeug.utils import secure_filename
from werkzeug.exceptions import RequestEntityTooLarge

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = Path(os.environ.get("NAS_STORAGE_DIR", str(BASE_DIR / "nas_storage"))).expanduser().resolve()
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

MAX_UPLOAD_BYTES = int(os.environ.get("NAS_MAX_UPLOAD_BYTES", str(4 * 1024**3)))
app = Flask(__name__)
app.config.update(
    UPLOAD_FOLDER=str(STORAGE_DIR),
    MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
    JSON_SORT_KEYS=False,
)

# SVG is intentionally excluded: Pillow cannot safely edit SVG files as raster images.
IMAGE_EXTS = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "tif", "tiff"}
VIDEO_EXTS = {"mp4", "webm", "mov", "mkv", "avi", "flv", "m4v"}
AUDIO_EXTS = {"mp3", "wav", "ogg", "m4a", "flac", "aac", "opus"}
DOC_EXTS = {
    "pdf", "docx", "doc", "txt", "xlsx", "xls", "pptx", "ppt", "csv",
    "json", "py", "md", "zip", "tar", "gz", "7z", "rar", "yaml", "yml",
    "xml", "toml", "ini", "log", "html", "css", "js", "sh", "bat",
}
TEXT_EXTS = {
    "txt", "csv", "json", "py", "md", "html", "css", "js", "log", "xml",
    "yaml", "yml", "toml", "ini", "sh", "bat", "conf", "cfg",
}

NAS_USERNAME = os.environ.get("NAS_USERNAME", "nas")
NAS_PASSWORD = os.environ.get("NAS_PASSWORD", "")

HTML_TEMPLATE = r"""
<!doctype html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#2563eb">
  <title>Simple NAS · Storage Hub</title>
  <style>
    :root {
      color-scheme: light;
      --bg:#f4f7fb; --card:#fff; --text:#122033; --muted:#607086;
      --border:#dce4ef; --primary:#2563eb; --primary-hover:#1d4ed8;
      --danger:#dc2626; --shadow:0 8px 24px rgba(15,23,42,.06);
      --img:#3b82f6; --vid:#8b5cf6; --aud:#d97706; --doc:#059669; --other:#64748b;
    }
    [data-theme="dark"] {
      color-scheme: dark;
      --bg:#0b1220; --card:#131f32; --text:#edf3fb; --muted:#a3b2c7;
      --border:#2a3a52; --primary:#60a5fa; --primary-hover:#93c5fd;
      --danger:#f87171; --shadow:0 8px 24px rgba(0,0,0,.18);
    }
    *{box-sizing:border-box}
    body{margin:0;padding:20px;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;max-width:1180px;margin-inline:auto}
    button,input,textarea{font:inherit}
    header{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;margin-bottom:20px}
    h1{font-size:1.55rem;line-height:1.2;margin:0;color:var(--primary)}
    h2,h3{margin:0 0 12px} h2{font-size:1.08rem} h3{font-size:1rem}
    p{margin:5px 0;color:var(--muted)}
    .header-actions,.toolbar,.actions,.legend,.control-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
    .card{background:var(--card);border:1px solid var(--border);border-radius:15px;padding:19px;margin-bottom:18px;box-shadow:var(--shadow)}
    .btn{border:0;border-radius:8px;padding:9px 13px;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;font-weight:600;font-size:.88rem}
    .btn:disabled{opacity:.55;cursor:not-allowed}.primary{background:var(--primary);color:white}.primary:hover{background:var(--primary-hover)}
    .secondary{background:var(--border);color:var(--text)}.danger{background:var(--danger);color:white}
    .storage-top{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
    .storage-bar{display:flex;height:18px;border-radius:99px;overflow:hidden;background:var(--border);margin:14px 0 10px}
    .segment{height:100%;min-width:0}.legend{font-size:.82rem;color:var(--muted);gap:10px 17px}
    .legend-item{display:flex;align-items:center;gap:6px}.dot{width:9px;height:9px;border-radius:50%;display:inline-block}
    .upload-area{border:2px dashed var(--primary);border-radius:12px;padding:25px 15px;text-align:center;cursor:pointer;background:color-mix(in srgb,var(--primary) 4%,var(--card));transition:.15s}
    .upload-area.dragover{background:color-mix(in srgb,var(--primary) 13%,var(--card));border-style:solid}
    .progress-wrap{display:none;margin-top:14px}.progress-bg{height:11px;border-radius:99px;background:var(--border);overflow:hidden}.progress-fill{height:100%;width:0;background:#10b981;transition:width .12s}.progress-meta{display:flex;justify-content:space-between;font-size:.82rem;color:var(--muted);margin-top:5px}
    .toolbar{margin-bottom:14px}.search{flex:1;min-width:210px;padding:10px 12px;border:1px solid var(--border);border-radius:9px;background:var(--bg);color:var(--text)}
    .filter{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:8px 11px;color:var(--text);cursor:pointer}.filter.active{background:var(--primary);color:#fff;border-color:var(--primary)}
    .file-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(265px,1fr));gap:13px}
    .file-card{min-width:0;border:1px solid var(--border);border-radius:11px;padding:14px;background:var(--card);display:flex;flex-direction:column;gap:12px}
    .file-main{min-width:0}.file-top{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:9px}
    .file-badge{font-size:.67rem;font-weight:800;letter-spacing:.04em;text-transform:uppercase;border-radius:5px;padding:3px 7px;color:white}
    .badge-image{background:var(--img)}.badge-video{background:var(--vid)}.badge-audio{background:var(--aud)}.badge-document{background:var(--doc)}.badge-other{background:var(--other)}
    .file-name{font-weight:650;overflow-wrap:anywhere;line-height:1.35}.file-info{font-size:.78rem;color:var(--muted);margin-top:7px}
    .file-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:auto}.file-actions .btn{font-size:.78rem;padding:7px 9px}
    audio{width:100%;height:34px}.empty{padding:30px;text-align:center;color:var(--muted);grid-column:1/-1}
    .modal{display:none;position:fixed;inset:0;background:rgba(2,8,23,.72);z-index:10;align-items:center;justify-content:center;padding:15px}
    .modal-content{width:min(720px,100%);max-height:92vh;overflow:auto;background:var(--card);border:1px solid var(--border);border-radius:14px;padding:20px}
    .preview{display:block;width:100%;max-height:360px;object-fit:contain;background:#050505;border-radius:9px;margin:12px 0}
    .control{display:flex;flex-direction:column;gap:5px;flex:1;min-width:130px}.control input{width:100%}
    textarea{width:100%;min-height:290px;resize:vertical;padding:11px;border-radius:9px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:ui-monospace,monospace}
    .modal-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
    .muted-small{font-size:.8rem;color:var(--muted)}
    @media(max-width:620px){body{padding:12px}.card{padding:15px}.file-grid{grid-template-columns:1fr}.header-actions{width:100%}.header-actions .btn{flex:1}.toolbar{align-items:stretch}.filter{flex:1}}
  </style>
</head>
<body>
  <header>
    <div><h1>💾 Simple NAS</h1><p>Private file storage on your local network</p></div>
    <div class="header-actions">
      <button class="btn secondary" type="button" onclick="toggleTheme()">🌓 Theme</button>
      <button class="btn primary" type="button" onclick="downloadSelectedZip()">📦 Download selected</button>
    </div>
  </header>

  <section class="card">
    <div class="storage-top"><h2>Storage overview</h2><span class="muted-small">{{ storage.total_gb }} GB disk · {{ storage.free_gb }} GB free</span></div>
    <div class="storage-bar" aria-label="Stored files by category">
      <div class="segment" style="width:{{ storage.pct_img }}%;background:var(--img)" title="Images {{ storage.pct_img }}%"></div>
      <div class="segment" style="width:{{ storage.pct_vid }}%;background:var(--vid)" title="Videos {{ storage.pct_vid }}%"></div>
      <div class="segment" style="width:{{ storage.pct_aud }}%;background:var(--aud)" title="Audio {{ storage.pct_aud }}%"></div>
      <div class="segment" style="width:{{ storage.pct_doc }}%;background:var(--doc)" title="Documents {{ storage.pct_doc }}%"></div>
      <div class="segment" style="width:{{ storage.pct_other }}%;background:var(--other)" title="Other {{ storage.pct_other }}%"></div>
    </div>
    <div class="legend">
      <span class="legend-item"><i class="dot" style="background:var(--img)"></i>Images {{ storage.gb_img }} GB</span>
      <span class="legend-item"><i class="dot" style="background:var(--vid)"></i>Videos {{ storage.gb_vid }} GB</span>
      <span class="legend-item"><i class="dot" style="background:var(--aud)"></i>Audio {{ storage.gb_aud }} GB</span>
      <span class="legend-item"><i class="dot" style="background:var(--doc)"></i>Documents {{ storage.gb_doc }} GB</span>
      <span class="legend-item"><i class="dot" style="background:var(--other)"></i>Other {{ storage.gb_other }} GB</span>
      <span class="legend-item">Total stored: {{ storage.stored_gb }} GB</span>
    </div>
  </section>

  <section class="card">
    <h2>Upload files</h2>
    <div class="upload-area" id="uploadArea" role="button" tabindex="0" aria-label="Choose files to upload">
      <strong>📁 Drop files here or tap to browse</strong><p>Multiple files supported · Existing files are never overwritten</p>
      <input type="file" id="fileInput" multiple hidden>
    </div>
    <div class="progress-wrap" id="progressWrap"><div class="progress-bg"><div class="progress-fill" id="progressFill"></div></div><div class="progress-meta"><span id="progressStatus">Preparing upload…</span><span id="progressPercent">0%</span></div></div>
  </section>

  <section class="card">
    <div class="toolbar">
      <input class="search" id="searchInput" type="search" placeholder="🔍 Search files…" autocomplete="off">
      <button class="filter active" type="button" data-category="all">All</button>
      <button class="filter" type="button" data-category="image">Images</button>
      <button class="filter" type="button" data-category="video">Videos</button>
      <button class="filter" type="button" data-category="audio">Audio</button>
      <button class="filter" type="button" data-category="document">Docs</button>
      <button class="filter" type="button" data-category="other">Other</button>
    </div>
    <div class="file-grid" id="fileGrid">
      {% for file in files %}
      <article class="file-card" data-name="{{ file.name|lower }}" data-category="{{ file.category }}">
        <div class="file-main">
          <div class="file-top">
            <label title="Select {{ file.name }}"><input class="file-select" type="checkbox" value="{{ file.name }}" aria-label="Select {{ file.name }}"></label>
            <span class="file-badge badge-{{ file.category }}">{{ file.category }}</span>
          </div>
          <div class="file-name">{{ file.name }}</div>
          <div class="file-info">📅 {{ file.date }} · 📦 {{ file.size_mb }} MB</div>
        </div>
        {% if file.category == 'audio' %}<audio controls preload="none"><source src="{{ url_for('serve_file', filename=file.name) }}"></audio>{% endif %}
        <div class="file-actions">
          <a class="btn secondary" href="{{ url_for('serve_file', filename=file.name) }}" target="_blank" rel="noopener">Open</a>
          <button class="btn secondary" type="button" data-filename="{{ file.name }}" onclick="renameFile(this.dataset.filename)">✏️ Rename</button>
          {% if file.is_image %}<button class="btn primary" type="button" data-filename="{{ file.name }}" onclick="openImageEditor(this.dataset.filename)">Edit image</button>{% endif %}
          {% if file.category == 'video' %}<button class="btn primary" type="button" data-filename="{{ file.name }}" onclick="openVideoEditor(this.dataset.filename)">Trim video</button>{% endif %}
          {% if file.is_text %}<button class="btn primary" type="button" data-filename="{{ file.name }}" onclick="openTextEditor(this.dataset.filename)">Edit text</button>{% endif %}
          <button class="btn danger" type="button" data-filename="{{ file.name }}" onclick="deleteFile(this.dataset.filename)" aria-label="Delete {{ file.name }}">🗑 Delete</button>
        </div>
      </article>
      {% else %}<div class="empty">No files yet. Upload something to get started.</div>{% endfor %}
    </div>
  </section>

  <div class="modal" id="imageModal"><div class="modal-content">
    <h2>🖼️ Image editor</h2><img id="imagePreview" class="preview" alt="Image preview">
    <div class="control-row">
      <div class="control"><label>Rotation</label><button class="btn secondary" type="button" onclick="rotateImage()">Rotate 90°</button></div>
      <div class="control"><label>Brightness: <span id="brightVal">1.0</span></label><input id="brightRange" type="range" min="0.2" max="2" step="0.1" value="1"></div>
      <div class="control"><label>Contrast: <span id="contrastVal">1.0</span></label><input id="contrastRange" type="range" min="0.2" max="2" step="0.1" value="1"></div>
    </div>
    <div class="modal-actions"><button class="btn primary" type="button" onclick="saveEditedImage()">Save as new file</button><button class="btn secondary" type="button" onclick="closeModal('imageModal')">Cancel</button></div>
    <p class="muted-small">The original image is preserved; edits are saved as a new file.</p>
  </div></div>

  <div class="modal" id="videoModal"><div class="modal-content">
    <h2>🎬 Video trimmer</h2><video id="videoPreview" class="preview" controls></video>
    <div class="control-row"><div class="control"><label for="trimStart">Start (seconds)</label><input id="trimStart" type="number" min="0" step="0.1" value="0"></div><div class="control"><label for="trimEnd">End (seconds)</label><input id="trimEnd" type="number" min="0.1" step="0.1" value="10"></div></div>
    <div class="modal-actions"><button class="btn primary" type="button" onclick="trimVideo()">Trim and save copy</button><button class="btn secondary" type="button" onclick="closeModal('videoModal')">Close</button></div>
  </div></div>

  <div class="modal" id="textModal"><div class="modal-content">
    <h2 id="textEditorTitle">📄 Text editor</h2><textarea id="textContent" spellcheck="false"></textarea>
    <div class="modal-actions"><button class="btn primary" type="button" onclick="saveTextFile()">Save file</button><button class="btn secondary" type="button" onclick="closeModal('textModal')">Close</button></div>
  </div></div>

<script>
  let currentFile = '';
  let currentRotation = 0;
  let activeCategory = 'all';

  function toggleTheme() {
    const root = document.documentElement;
    const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    root.dataset.theme = next;
    try { localStorage.setItem('simpleNasTheme', next); } catch (_) {}
  }
  try { const saved = localStorage.getItem('simpleNasTheme'); if (saved) document.documentElement.dataset.theme = saved; } catch (_) {}

  async function responseData(response) {
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
  }
  function showError(error) { alert(error?.message || String(error)); }

  const fileInput = document.getElementById('fileInput');
  const uploadArea = document.getElementById('uploadArea');
  uploadArea.addEventListener('click', () => fileInput.click());
  uploadArea.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); fileInput.click(); } });
  fileInput.addEventListener('change', () => { if (fileInput.files.length) uploadFiles(fileInput.files); });
  uploadArea.addEventListener('dragover', (event) => { event.preventDefault(); uploadArea.classList.add('dragover'); });
  uploadArea.addEventListener('dragleave', () => uploadArea.classList.remove('dragover'));
  uploadArea.addEventListener('drop', (event) => { event.preventDefault(); uploadArea.classList.remove('dragover'); if (event.dataTransfer.files.length) uploadFiles(event.dataTransfer.files); });

  function uploadFiles(files) {
    const formData = new FormData();
    Array.from(files).forEach(file => formData.append('files', file));
    const wrap = document.getElementById('progressWrap');
    const fill = document.getElementById('progressFill');
    const percent = document.getElementById('progressPercent');
    const status = document.getElementById('progressStatus');
    wrap.style.display = 'block'; status.textContent = 'Uploading…';
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/upload');
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) { const value = Math.round(event.loaded / event.total * 100); fill.style.width = value + '%'; percent.textContent = value + '%'; }
    };
    xhr.onload = () => {
      let data = {}; try { data = JSON.parse(xhr.responseText); } catch (_) {}
      if (xhr.status >= 200 && xhr.status < 300) { status.textContent = 'Upload complete'; window.location.reload(); }
      else { status.textContent = 'Upload failed'; alert(data.error || `Upload failed (${xhr.status})`); }
    };
    xhr.onerror = () => { status.textContent = 'Network error'; alert('Upload failed because the server could not be reached.'); };
    xhr.send(formData);
  }

  document.getElementById('searchInput').addEventListener('input', filterFiles);
  document.querySelectorAll('.filter').forEach(button => button.addEventListener('click', () => {
    activeCategory = button.dataset.category;
    document.querySelectorAll('.filter').forEach(item => item.classList.toggle('active', item === button));
    filterFiles();
  }));
  function filterFiles() {
    const query = document.getElementById('searchInput').value.trim().toLowerCase();
    document.querySelectorAll('.file-card').forEach(card => {
      const matchesName = card.dataset.name.includes(query);
      const matchesCategory = activeCategory === 'all' || card.dataset.category === activeCategory;
      card.hidden = !(matchesName && matchesCategory);
    });
  }

  async function renameFile(filename) {
    const newName = prompt('Enter the new file name:', filename);
    if (!newName || newName.trim() === filename) return;
    try {
      await responseData(await fetch('/api/rename', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({old_name:filename,new_name:newName.trim()})}));
      window.location.reload();
    } catch (error) { showError(error); }
  }
  async function deleteFile(filename) {
    if (!confirm(`Delete "${filename}"? This cannot be undone.`)) return;
    try {
      await responseData(await fetch('/api/delete', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({filename})}));
      window.location.reload();
    } catch (error) { showError(error); }
  }
  async function downloadSelectedZip() {
    const names = Array.from(document.querySelectorAll('.file-select:checked')).map(item => item.value);
    if (!names.length) { alert('Select at least one file first.'); return; }
    try {
      const response = await fetch('/api/download-zip', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filenames:names})});
      if (!response.ok) { const data = await response.json().catch(() => ({})); throw new Error(data.error || 'Could not create ZIP archive.'); }
      const blob = await response.blob(); const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement('a'); link.href = objectUrl; link.download = 'simple-nas-files.zip'; document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(objectUrl);
    } catch (error) { showError(error); }
  }

  async function openTextEditor(filename) {
    currentFile = filename;
    try {
      const response = await fetch('/files/' + encodeURIComponent(filename));
      if (!response.ok) throw new Error('Could not open this file.');
      document.getElementById('textEditorTitle').textContent = '📄 Editing ' + filename;
      document.getElementById('textContent').value = await response.text();
      document.getElementById('textModal').style.display = 'flex';
    } catch (error) { showError(error); }
  }
  async function saveTextFile() {
    try {
      await responseData(await fetch('/api/save-text',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:currentFile,content:document.getElementById('textContent').value})}));
      closeModal('textModal'); alert('File saved.');
    } catch (error) { showError(error); }
  }

  function openImageEditor(filename) {
    currentFile = filename; currentRotation = 0;
    document.getElementById('brightRange').value = 1; document.getElementById('contrastRange').value = 1;
    updateImageParams();
    const preview = document.getElementById('imagePreview');
    preview.style.transform = 'rotate(0deg)'; preview.src = '/files/' + encodeURIComponent(filename) + '?t=' + Date.now();
    document.getElementById('imageModal').style.display = 'flex';
  }
  function updateImageParams() {
    document.getElementById('brightVal').textContent = document.getElementById('brightRange').value;
    document.getElementById('contrastVal').textContent = document.getElementById('contrastRange').value;
  }
  document.getElementById('brightRange').addEventListener('input', updateImageParams);
  document.getElementById('contrastRange').addEventListener('input', updateImageParams);
  function rotateImage() { currentRotation = (currentRotation + 90) % 360; document.getElementById('imagePreview').style.transform = `rotate(${currentRotation}deg)`; }
  async function saveEditedImage() {
    try {
      const data = await responseData(await fetch('/api/edit-image',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:currentFile,rotation:currentRotation,brightness:Number(document.getElementById('brightRange').value),contrast:Number(document.getElementById('contrastRange').value)})}));
      alert('Edited copy saved as ' + data.filename); window.location.reload();
    } catch (error) { showError(error); }
  }

  function openVideoEditor(filename) {
    currentFile = filename; const player = document.getElementById('videoPreview');
    player.src = '/files/' + encodeURIComponent(filename); player.load();
    document.getElementById('trimStart').value = 0; document.getElementById('trimEnd').value = 10;
    player.onloadedmetadata = () => { document.getElementById('trimEnd').value = Number.isFinite(player.duration) ? Math.max(.1, player.duration.toFixed(1)) : 10; };
    document.getElementById('videoModal').style.display = 'flex';
  }
  async function trimVideo() {
    try {
      const data = await responseData(await fetch('/api/trim-video',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:currentFile,start:Number(document.getElementById('trimStart').value),end:Number(document.getElementById('trimEnd').value)})}));
      alert('Trimmed copy saved as ' + data.filename); window.location.reload();
    } catch (error) { showError(error); }
  }
  function closeModal(id) {
    document.getElementById(id).style.display = 'none';
    if (id === 'videoModal') { const player = document.getElementById('videoPreview'); player.pause(); player.removeAttribute('src'); player.load(); }
  }
</script>
</body>
</html>
"""


def categorize_ext(ext: str) -> str:
    ext = ext.lower().lstrip(".")
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in DOC_EXTS:
        return "document"
    return "other"


def safe_storage_path(raw_name: Any) -> Path:
    """Return a path for one file directly inside storage; reject traversal/symlinks."""
    if not isinstance(raw_name, str) or not raw_name or raw_name in {".", ".."}:
        raise ValueError("A valid filename is required.")
    if "\x00" in raw_name or "/" in raw_name or "\\" in raw_name:
        raise ValueError("Paths and folders are not allowed; use a filename only.")
    path = STORAGE_DIR / raw_name
    if path.parent != STORAGE_DIR or path.is_symlink():
        raise ValueError("Invalid file path.")
    return path


def unique_destination(filename: str) -> Path:
    """Pick a non-existing destination without overwriting an existing file."""
    candidate_name = secure_filename(filename) or "upload"
    candidate = STORAGE_DIR / candidate_name
    if not candidate.exists() and not candidate.is_symlink():
        return candidate
    stem, suffix = Path(candidate_name).stem, Path(candidate_name).suffix
    counter = 1
    while True:
        candidate = STORAGE_DIR / f"{stem} ({counter}){suffix}"
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        counter += 1


def json_body() -> dict[str, Any]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Request must contain a JSON object.")
    return data


def get_categorized_storage() -> dict[str, Any]:
    total, _used, free = shutil.disk_usage(STORAGE_DIR)
    cat_sizes = {"image": 0, "video": 0, "audio": 0, "document": 0, "other": 0}
    for entry in os.scandir(STORAGE_DIR):
        try:
            if entry.is_file(follow_symlinks=False):
                ext = Path(entry.name).suffix.lower().lstrip(".")
                cat_sizes[categorize_ext(ext)] += entry.stat(follow_symlinks=False).st_size
        except OSError:
            app.logger.warning("Could not inspect storage entry: %s", entry.name)

    stored = sum(cat_sizes.values())
    denominator = stored or 1
    total_gb = total / (1024**3)
    result: dict[str, Any] = {
        "total_gb": round(total_gb, 2),
        "free_gb": round(free / (1024**3), 2),
        "stored_gb": round(stored / (1024**3), 3),
    }
    key_map = {"image": "img", "video": "vid", "audio": "aud", "document": "doc", "other": "other"}
    for category, short in key_map.items():
        result[f"gb_{short}"] = round(cat_sizes[category] / (1024**3), 3)
        result[f"pct_{short}"] = round((cat_sizes[category] / denominator) * 100, 1) if stored else 0
    return result


def list_storage_files() -> list[dict[str, Any]]:
    files_data: list[dict[str, Any]] = []
    for entry in os.scandir(STORAGE_DIR):
        try:
            if not entry.is_file(follow_symlinks=False):
                continue
            stat = entry.stat(follow_symlinks=False)
            ext = Path(entry.name).suffix.lower().lstrip(".")
            files_data.append({
                "name": entry.name,
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "date": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                "timestamp": stat.st_mtime,
                "category": categorize_ext(ext),
                "is_text": ext in TEXT_EXTS,
                "is_image": ext in IMAGE_EXTS,
            })
        except OSError:
            app.logger.warning("Could not list storage entry: %s", entry.name)
    files_data.sort(key=lambda item: item["timestamp"], reverse=True)
    return files_data


@app.before_request
def optional_http_auth():
    """Enable HTTP Basic authentication when NAS_PASSWORD is configured."""
    if not NAS_PASSWORD:
        return None
    credentials = request.authorization
    username_ok = bool(credentials and hmac.compare_digest(credentials.username or "", NAS_USERNAME))
    password_ok = bool(credentials and hmac.compare_digest(credentials.password or "", NAS_PASSWORD))
    if not (username_ok and password_ok):
        response = make_response("Authentication required", 401)
        response.headers["WWW-Authenticate"] = 'Basic realm="Simple NAS"'
        return response
    return None


@app.after_request
def add_security_headers(response):
    """Set defensive headers for the NAS UI and user-uploaded content."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE, storage=get_categorized_storage(), files=list_storage_files())


@app.route("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/upload", methods=["POST"])
def upload():
    uploaded_files = request.files.getlist("files")
    if not uploaded_files or not any(item.filename for item in uploaded_files):
        return jsonify({"error": "Choose at least one file to upload."}), 400

    saved: list[str] = []
    for item in uploaded_files:
        if not item.filename:
            continue
        destination = unique_destination(Path(item.filename.replace("\\", "/")).name)
        try:
            item.save(destination)
            saved.append(destination.name)
        except OSError:
            app.logger.exception("Upload failed for %s", destination.name)
            return jsonify({"error": f"Could not save {destination.name}."}), 500
    return jsonify({"status": "ok", "uploaded": saved, "count": len(saved)})


@app.route("/files/<filename>")
def serve_file(filename: str):
    try:
        path = safe_storage_path(filename)
    except ValueError:
        return jsonify({"error": "Invalid filename."}), 400
    if not path.is_file():
        return jsonify({"error": "File not found."}), 404
    # Keep active content (HTML, JS, SVG, etc.) out of the NAS site's origin.
    # Raster images, audio/video, and PDFs remain viewable inline.
    inline_extensions = IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS | {"pdf"}
    extension = path.suffix.lower().lstrip(".")
    return send_from_directory(
        str(STORAGE_DIR), path.name, conditional=True,
        as_attachment=extension not in inline_extensions,
    )


@app.route("/api/delete", methods=["POST"])
def delete_file():
    try:
        data = json_body()
        path = safe_storage_path(data.get("filename"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not path.is_file():
        return jsonify({"error": "File not found."}), 404
    try:
        path.unlink()
    except OSError:
        app.logger.exception("Delete failed for %s", path.name)
        return jsonify({"error": "Could not delete the file."}), 500
    return jsonify({"status": "ok"})


@app.route("/api/rename", methods=["POST"])
def rename_file():
    try:
        data = json_body()
        old_path = safe_storage_path(data.get("old_name"))
        requested_name = data.get("new_name")
        if not isinstance(requested_name, str):
            raise ValueError("A new filename is required.")
        new_name = secure_filename(requested_name.strip())
        if not new_name:
            raise ValueError("The new filename is not valid.")
        new_path = safe_storage_path(new_name)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not old_path.is_file():
        return jsonify({"error": "Original file not found."}), 404
    if old_path == new_path:
        return jsonify({"error": "The new name is the same as the current name."}), 400
    if new_path.exists() or new_path.is_symlink():
        return jsonify({"error": "A file with that name already exists."}), 409
    try:
        old_path.rename(new_path)
    except OSError:
        app.logger.exception("Rename failed for %s", old_path.name)
        return jsonify({"error": "Could not rename the file."}), 500
    return jsonify({"status": "ok", "filename": new_path.name})


@app.route("/api/save-text", methods=["POST"])
def save_text():
    try:
        data = json_body()
        path = safe_storage_path(data.get("filename"))
        content = data.get("content")
        if not isinstance(content, str):
            raise ValueError("Text content must be a string.")
        if len(content.encode("utf-8")) > 10 * 1024 * 1024:
            return jsonify({"error": "Text editor files are limited to 10 MB."}), 413
        ext = path.suffix.lower().lstrip(".")
        if ext not in TEXT_EXTS:
            return jsonify({"error": "This file type is not enabled in the text editor."}), 415
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not path.is_file():
        return jsonify({"error": "File not found."}), 404
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=STORAGE_DIR, prefix=".nas-edit-", delete=False) as temp:
            temp.write(content)
            temp_path = Path(temp.name)
        os.replace(temp_path, path)
    except OSError:
        app.logger.exception("Text save failed for %s", path.name)
        if temp_path:
            temp_path.unlink(missing_ok=True)
        return jsonify({"error": "Could not save the file."}), 500
    return jsonify({"status": "ok"})


@app.route("/api/download-zip", methods=["POST"])
def download_zip():
    try:
        data = json_body()
        filenames = data.get("filenames")
        if not isinstance(filenames, list) or not filenames:
            raise ValueError("Select at least one file.")
        if len(filenames) > 500:
            raise ValueError("You can download up to 500 files at once.")
        paths = [safe_storage_path(name) for name in filenames]
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    existing = [path for path in paths if path.is_file()]
    if not existing:
        return jsonify({"error": "None of the selected files exist."}), 404

    temp_file = tempfile.NamedTemporaryFile(prefix="simple-nas-", suffix=".zip", delete=False)
    archive_path = Path(temp_file.name)
    temp_file.close()
    try:
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in existing:
                archive.write(path, arcname=path.name)
        response = send_file(str(archive_path), mimetype="application/zip", as_attachment=True, download_name="simple-nas-files.zip")
        response.call_on_close(lambda: archive_path.unlink(missing_ok=True))
        return response
    except Exception:
        archive_path.unlink(missing_ok=True)
        app.logger.exception("ZIP archive creation failed")
        return jsonify({"error": "Could not create the ZIP archive."}), 500


@app.route("/api/edit-image", methods=["POST"])
def edit_image():
    try:
        data = json_body()
        path = safe_storage_path(data.get("filename"))
        rotation = int(data.get("rotation", 0))
        brightness = float(data.get("brightness", 1.0))
        contrast = float(data.get("contrast", 1.0))
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify({"error": f"Invalid image edit settings: {exc}"}), 400

    if path.suffix.lower().lstrip(".") not in IMAGE_EXTS:
        return jsonify({"error": "This image format is not supported by the editor."}), 415
    if not path.is_file():
        return jsonify({"error": "Image not found."}), 404
    if rotation not in {0, 90, 180, 270} or not math.isfinite(brightness) or not math.isfinite(contrast) or not (0.2 <= brightness <= 2.0) or not (0.2 <= contrast <= 2.0):
        return jsonify({"error": "Rotation or brightness/contrast value is outside the allowed range."}), 400

    output_path = unique_destination(f"{path.stem}_edited{path.suffix}")
    try:
        with Image.open(path) as original:
            if getattr(original, "is_animated", False):
                return jsonify({"error": "Animated images are not supported by the editor. The original was left unchanged."}), 415
            image_format = original.format or path.suffix.lstrip(".").upper()
            image = original.copy()
        if rotation:
            image = image.rotate(-rotation, expand=True)
        if brightness != 1.0:
            image = ImageEnhance.Brightness(image).enhance(brightness)
        if contrast != 1.0:
            image = ImageEnhance.Contrast(image).enhance(contrast)
        if image_format.upper() in {"JPG", "JPEG"} and image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        image.save(output_path, format=image_format)
        image.close()
    except (OSError, ValueError, UnidentifiedImageError) as exc:
        output_path.unlink(missing_ok=True)
        return jsonify({"error": f"Could not edit this image: {exc}"}), 400
    return jsonify({"status": "ok", "filename": output_path.name})


@app.route("/api/trim-video", methods=["POST"])
def trim_video():
    try:
        data = json_body()
        path = safe_storage_path(data.get("filename"))
        start = float(data.get("start", 0))
        end = float(data.get("end", 0))
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify({"error": f"Invalid trim settings: {exc}"}), 400

    if path.suffix.lower().lstrip(".") not in VIDEO_EXTS:
        return jsonify({"error": "This file is not a supported video format."}), 415
    if not path.is_file():
        return jsonify({"error": "Video not found."}), 404
    if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
        return jsonify({"error": "End time must be greater than start time, and both must be valid non-negative numbers."}), 400
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return jsonify({"error": "FFmpeg is not installed or is not on PATH. Install FFmpeg, restart the NAS app, and try again."}), 503

    output_path = unique_destination(f"{path.stem}_trimmed{path.suffix}")
    duration = end - start
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", str(start), "-i", str(path), "-t", str(duration),
        "-map", "0", "-c", "copy", str(output_path),
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False)
        if completed.returncode != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
            output_path.unlink(missing_ok=True)
            detail = (completed.stderr or "FFmpeg did not produce an output file.").strip()
            return jsonify({"error": f"Video trimming failed: {detail[-1200:]}"}), 500
    except subprocess.TimeoutExpired:
        output_path.unlink(missing_ok=True)
        return jsonify({"error": "Video trimming timed out after one hour."}), 504
    except OSError as exc:
        output_path.unlink(missing_ok=True)
        return jsonify({"error": f"Could not run FFmpeg: {exc}"}), 500
    return jsonify({"status": "ok", "filename": output_path.name})


@app.errorhandler(RequestEntityTooLarge)
def handle_large_upload(_error):
    limit_gb = MAX_UPLOAD_BYTES / (1024**3)
    return jsonify({"error": f"Upload exceeds the configured limit of {limit_gb:g} GB."}), 413


if __name__ == "__main__":
    host = os.environ.get("NAS_HOST", "0.0.0.0")
    try:
        port = int(os.environ.get("NAS_PORT", "5000"))
    except ValueError:
        raise SystemExit("NAS_PORT must be a valid port number.")

    if not NAS_PASSWORD:
        logging.warning("NAS_PASSWORD is not set. Anyone who can reach this server can manage its files.")
        logging.warning("Set NAS_USERNAME and NAS_PASSWORD before exposing Simple NAS beyond a trusted network.")

    try:
        from waitress import serve
    except ImportError:
        logging.warning("Waitress is not installed; using Flask's development server. Install requirements.txt for the production WSGI server.")
        app.run(host=host, port=port, debug=False, threaded=True)
    else:
        logging.info("Simple NAS listening on http://%s:%s", host, port)
        serve(app, host=host, port=port, threads=8, max_request_body_size=MAX_UPLOAD_BYTES)
