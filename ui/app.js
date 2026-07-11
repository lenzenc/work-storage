function apiBase() {
  return document.getElementById("apiBase").value.replace(/\/$/, "");
}

function actorId() {
  return document.getElementById("actorId").value;
}

async function apiFetch(path, options = {}) {
  const headers = Object.assign({ "X-Actor-Id": actorId() }, options.headers || {});
  const resp = await fetch(apiBase() + path, Object.assign({}, options, { headers }));
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`${resp.status} ${resp.statusText}: ${text}`);
  }
  return resp;
}

function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

async function uploadDocument() {
  const household = document.getElementById("uHousehold").value.trim();
  const title = document.getElementById("uTitle").value.trim();
  const docType = document.getElementById("uDocType").value.trim();
  const fileInput = document.getElementById("uFile");
  if (!fileInput.files.length) {
    alert("Choose a file first.");
    return;
  }
  const form = new FormData();
  form.append("title", title);
  form.append("doc_type", docType);
  form.append("file", fileInput.files[0]);

  try {
    const resp = await apiFetch(`/households/${encodeURIComponent(household)}/documents`, {
      method: "POST",
      body: form,
    });
    const doc = await resp.json();
    alert(`Uploaded. document_id=${doc.id}, version 1, sha256=${doc.versions[0].sha256.slice(0, 16)}...`);
    document.getElementById("lHousehold").value = household;
    await loadDocuments();
  } catch (err) {
    alert(`Upload failed: ${err.message}`);
  }
}

async function uploadVersion(documentId, inputEl) {
  if (!inputEl.files.length) {
    alert("Choose a file first.");
    return;
  }
  const form = new FormData();
  form.append("file", inputEl.files[0]);
  try {
    const resp = await apiFetch(`/documents/${documentId}/versions`, { method: "POST", body: form });
    const version = await resp.json();
    alert(`Uploaded v${version.version_no}.`);
    await loadDocuments();
  } catch (err) {
    alert(`Upload failed: ${err.message}`);
  }
}

async function loadDocuments() {
  const household = document.getElementById("lHousehold").value.trim();
  const out = document.getElementById("documentsOut");
  out.innerHTML = "Loading...";
  try {
    const resp = await apiFetch(`/households/${encodeURIComponent(household)}/documents`);
    const docs = await resp.json();
    if (!docs.length) {
      out.innerHTML = "<p class='hint'>No documents for this household yet.</p>";
      return;
    }

    const sections = await Promise.all(
      docs.map(async (d) => {
        const detailResp = await apiFetch(`/documents/${d.id}`);
        const detail = await detailResp.json();
        const rows = detail.versions
          .map(
            (v) => `
          <tr>
            <td>v${v.version_no}${v.version_no === detail.current_version_no ? " <span class='badge ok'>current</span>" : ""}</td>
            <td>${v.filename}</td>
            <td>${fmtBytes(v.size_bytes)}</td>
            <td>${v.sha256.slice(0, 12)}&hellip;</td>
            <td>${new Date(v.retain_until).toLocaleString()}</td>
            <td>${v.uploaded_by}</td>
            <td>
              <a href="#" onclick="downloadVersion('${detail.id}', ${v.version_no}); return false;">download</a>
              &middot;
              <a href="#" onclick="reconcileVersion('${detail.id}', ${v.version_no}); return false;">reconcile</a>
            </td>
          </tr>`
          )
          .join("");

        return `
        <fieldset>
          <legend>${detail.title} ${detail.doc_type ? `(${detail.doc_type})` : ""}</legend>
          <p class="hint">document_id=${detail.id} &middot; ${detail.version_count} version(s)</p>
          <table>
            <thead><tr><th>Version</th><th>Filename</th><th>Size</th><th>sha256</th><th>Retain until</th><th>Uploaded by</th><th></th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
          <label>Upload new version</label>
          <input type="file" id="newver-${detail.id}">
          <button onclick="uploadVersion('${detail.id}', document.getElementById('newver-${detail.id}'))">Upload new version</button>
          <div id="reconcile-${detail.id}"></div>
        </fieldset>`;
      })
    );

    out.innerHTML = sections.join("");
  } catch (err) {
    out.innerHTML = `<p class="hint">Error: ${err.message}</p>`;
  }
}

async function downloadVersion(documentId, versionNo) {
  try {
    const resp = await apiFetch(`/documents/${documentId}/versions/${versionNo}/content`);
    const blob = await resp.blob();
    const disposition = resp.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="(.+)"/);
    const filename = match ? match[1] : `version-${versionNo}`;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    alert(`Download failed: ${err.message}`);
  }
}

async function reconcileVersion(documentId, versionNo) {
  const out = document.getElementById(`reconcile-${documentId}`);
  out.innerHTML = "Reconciling...";
  try {
    const resp = await apiFetch(`/documents/${documentId}/versions/${versionNo}/reconcile?deep=true`, {
      method: "POST",
    });
    const result = await resp.json();
    const badge = result.matches ? "<span class='badge ok'>MATCH</span>" : "<span class='badge bad'>MISMATCH</span>";
    out.innerHTML = `<p>v${versionNo} reconcile: ${badge}</p><pre>${JSON.stringify(result, null, 2)}</pre>`;
  } catch (err) {
    out.innerHTML = `<p class="hint">Error: ${err.message}</p>`;
  }
}

async function loadAuditEvents() {
  const household = document.getElementById("aHousehold").value.trim();
  const out = document.getElementById("auditOut");
  out.innerHTML = "Loading...";
  try {
    const qs = household ? `?household_id=${encodeURIComponent(household)}` : "";
    const resp = await apiFetch(`/audit/events${qs}`);
    const events = await resp.json();
    if (!events.length) {
      out.innerHTML = "<p class='hint'>No audit events yet.</p>";
      return;
    }
    const rows = events
      .map(
        (e) => `
      <tr>
        <td>${e.seq}</td>
        <td>${e.event_type}</td>
        <td>${e.actor}</td>
        <td>${new Date(e.occurred_at).toLocaleString()}</td>
        <td>${e.object_sha256 ? e.object_sha256.slice(0, 10) + "&hellip;" : ""}</td>
        <td>${e.row_hash.slice(0, 10)}&hellip;</td>
      </tr>`
      )
      .join("");
    out.innerHTML = `<table>
      <thead><tr><th>seq</th><th>event_type</th><th>actor</th><th>occurred_at</th><th>object_sha256</th><th>row_hash</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;
  } catch (err) {
    out.innerHTML = `<p class="hint">Error: ${err.message}</p>`;
  }
}

async function verifyChain() {
  const out = document.getElementById("verifyOut");
  out.innerHTML = "Verifying...";
  try {
    const resp = await apiFetch("/audit/verify");
    const result = await resp.json();
    const badge = result.valid ? "<span class='badge ok'>VALID</span>" : "<span class='badge bad'>BROKEN</span>";
    out.innerHTML = `<p>${badge} &mdash; ${result.events_checked} events checked${
      result.valid ? "" : ` &mdash; first bad seq: ${result.first_bad_seq} (${result.reason})`
    }</p>`;
  } catch (err) {
    out.innerHTML = `<p class="hint">Error: ${err.message}</p>`;
  }
}
