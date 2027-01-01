const $ = (id) => document.getElementById(id);

function showNotice(text, isError) {
  const el = $("notice");
  el.textContent = text;
  el.classList.remove("hidden");
  el.style.borderColor = isError ? "rgba(239,68,68,0.4)" : "rgba(56,189,248,0.25)";
}

async function api(path, options) {
  const res = await fetch(path, options);
  if (res.status === 401) {
    window.location.href = "/login";
    throw new Error("Authentication required");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || "Request failed");
  }
  return data;
}

function switchTab(name) {
  document.querySelectorAll(".tab").forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === name));
  ["library", "agent", "calendar", "review"].forEach((tab) => {
    $("tab-" + tab).classList.toggle("hidden", tab !== name);
  });
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

async function loadStatus() {
  const status = await api("/api/org/status");
  $("modeBadge").textContent = status.mock ? "Mock / offline AI" : `${status.provider} · ${status.spend.model}`;
  $("spendBadge").textContent = `AI spend $${Number(status.spend.spent_usd).toFixed(4)} / $${status.spend.cap_usd}`;
}

function sourcePill(media) {
  if (media.analysis_source === "live") return '<span class="pill live">Live</span>';
  if (media.analysis_status === "ready") return '<span class="pill pre">Pre-analysed</span>';
  return '<span class="pill">Pending</span>';
}

async function loadLibrary() {
  const lib = await api("/api/org/library");
  $("banner").textContent = `${lib.label}. Google Drive and social publishing are not connected.`;
  const events = {};
  (lib.media || []).filter((m) => m.folder === "raw_data").forEach((m) => {
    const key = `${m.event_name || "Unsorted"}|${m.event_date || ""}`;
    events[key] = events[key] || [];
    events[key].push(m);
  });
  const root = $("eventList");
  root.innerHTML = "";
  Object.entries(events).forEach(([key, clips]) => {
    const [name, date] = key.split("|");
    const card = document.createElement("div");
    card.className = "event";
    card.innerHTML = `<strong>${name}</strong><div class="muted">${date || "No date in folder name"}</div>`;
    clips.forEach((clip) => {
      const row = document.createElement("div");
      row.className = "clip";
      row.innerHTML = `${sourcePill(clip)} ${clip.filename}<div class="muted">${(clip.analysis && clip.analysis.summary) || "Not analysed yet"}</div>`;
      row.addEventListener("click", () => showClip(clip.id));
      card.appendChild(row);
    });
    root.appendChild(card);
  });
}

async function showClip(id) {
  const clip = await api(`/api/org/library/${id}`);
  const analysis = clip.analysis || {};
  const detail = $("clipDetail");
  detail.classList.remove("hidden");
  const segments = (analysis.segments || []).map((s) => `<li>${s.start}s–${s.end}s: ${s.title || ""} ${s.description || ""}</li>`).join("");
  detail.innerHTML = `
    <h3>${clip.filename}</h3>
    <p>${sourcePill(clip)} ${clip.event_name || ""} ${clip.event_date || ""}</p>
    <video controls src="/api/org/library/${id}/file"></video>
    <p>${analysis.summary || ""}</p>
    <p class="muted">Suggested uses: ${(analysis.suggested_uses || []).join(", ") || "—"}</p>
    <p class="muted">Keep audio: ${analysis.keep_audio ? "yes" : "no"}</p>
    <ul>${segments}</ul>
  `;
}

function renderSteps(run) {
  const list = $("stepList");
  list.innerHTML = "";
  (run.steps || []).forEach((step) => {
    const li = document.createElement("li");
    li.innerHTML = `<div class="kind">${step.kind}${step.live ? " · Live" : ""}</div><div>${step.text || step.name || ""}</div>`;
    list.appendChild(li);
  });
  if (run.error) showNotice(run.error, true);
}

async function loadCalendar() {
  const cal = await api("/api/org/calendar");
  const grid = $("calendarGrid");
  grid.innerHTML = "";
  (cal.items || []).forEach((item) => {
    const card = document.createElement("div");
    card.className = "cal-item";
    card.innerHTML = `
      <strong>${item.date} · ${item.format}</strong>
      <div>${item.event_name || ""}</div>
      <div class="muted">Clip: ${item.media_id || "—"}</div>
      <p>${item.caption || ""}</p>
      <p class="muted">${item.reason || ""}</p>
      <span class="pill">${item.status || "planned"}</span>
    `;
    grid.appendChild(card);
  });
}

async function loadReview() {
  const data = await api("/api/org/content");
  const root = $("reviewList");
  root.innerHTML = "";
  (data.items || []).forEach((item) => {
    const card = document.createElement("div");
    card.className = "review-card";
    const media = item.preview_kind === "image"
      ? `<img alt="${item.headline || "Static post"}" src="${item.preview_url}">`
      : `<video controls src="${item.preview_url}"></video>`;
    card.innerHTML = `
      <strong>${item.format} · ${item.status}</strong>
      ${item.preview_url ? media : ""}
      <p>${item.headline || ""}</p>
      <p class="muted">${item.caption || ""}</p>
      <p class="muted">${item.reason || ""}</p>
      <div class="review-actions">
        <button data-approve="${item.id}">Approve</button>
        <button data-schedule="${item.id}">Mark scheduled</button>
      </div>
      <textarea data-comment="${item.id}" rows="2" placeholder="Reject with a short comment, e.g. Use a different clip."></textarea>
      <button data-reject="${item.id}">Reject and revise</button>
    `;
    root.appendChild(card);
  });
  root.querySelectorAll("[data-approve]").forEach((btn) => btn.addEventListener("click", async () => {
    await api(`/api/org/content/${btn.dataset.approve}/approve`, { method: "POST" });
    await refreshAll();
  }));
  root.querySelectorAll("[data-schedule]").forEach((btn) => btn.addEventListener("click", async () => {
    try {
      const result = await api(`/api/org/content/${btn.dataset.schedule}/schedule`, { method: "POST" });
      showNotice(result.schedule_label || "Scheduled in app — not published to social media");
      await refreshAll();
    } catch (err) {
      showNotice(err.message, true);
    }
  }));
  root.querySelectorAll("[data-reject]").forEach((btn) => btn.addEventListener("click", async () => {
    const comment = root.querySelector(`[data-comment="${btn.dataset.reject}"]`).value;
    try {
      const result = await api(`/api/org/content/${btn.dataset.reject}/reject`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment }),
      });
      renderSteps(result.run || { steps: [] });
      switchTab("agent");
      if (result.run && result.run.id) await pollRun(result.run.id);
      await refreshAll();
    } catch (err) {
      showNotice(err.message, true);
    }
  }));
}

async function refreshAll() {
  await loadStatus();
  await loadLibrary();
  const run = await api("/api/org/agent/latest");
  renderSteps(run);
  await loadCalendar();
  await loadReview();
}

async function pollRun(runId) {
  for (let i = 0; i < 240; i += 1) {
    const run = await api(`/api/org/agent/${runId}`);
    renderSteps(run);
    if (run.status && run.status !== "running") return run;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error("The agent run is still going. Refresh to keep watching the steps.");
}

$("runAgentBtn").addEventListener("click", async () => {
  $("runAgentBtn").disabled = true;
  switchTab("agent");
  try {
    const run = await api("/api/org/agent/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ goal: $("goalInput").value }),
    });
    renderSteps(run);
    await pollRun(run.id);
    await refreshAll();
    switchTab("calendar");
  } catch (err) {
    showNotice(err.message, true);
  } finally {
    $("runAgentBtn").disabled = false;
  }
});

$("uploadBtn").addEventListener("click", async () => {
  const file = $("liveUpload").files[0];
  if (!file) return showNotice("Choose a short clip first.", true);
  const body = new FormData();
  body.append("file", file);
  body.append("event_folder", "Live Upload 2026-12-31");
  try {
    const result = await api("/api/org/library/upload", { method: "POST", body });
    showNotice(result.message || "Upload complete.");
    await loadLibrary();
    if (result.id) showClip(result.id);
  } catch (err) {
    showNotice(err.message, true);
  }
});

$("voiceBtn").addEventListener("click", async () => {
  $("voiceBtn").disabled = true;
  try {
    const result = await api("/api/org/voice", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: $("voiceInput").value }),
    });
    $("voiceLabel").textContent = result.label || "Voiceover ready.";
    if (!result.ok || !result.url) {
      showNotice(result.label || "Voiceover failed.", true);
      return;
    }
    const player = $("voicePlayer");
    player.src = result.url;
    player.classList.remove("hidden");
    await player.play();
  } catch (err) {
    showNotice(err.message, true);
  } finally {
    $("voiceBtn").disabled = false;
  }
});

async function playVoice(result) {
  $("voiceLabel").textContent = result.label || "Voiceover ready.";
  if (!result.ok || !result.url) {
    showNotice(result.label || "Voiceover failed.", true);
    return;
  }
  const player = $("voicePlayer");
  player.src = result.url;
  player.classList.remove("hidden");
  await player.play();
}

$("cloneBtn").addEventListener("click", async () => {
  if (!$("voiceConsent").checked) {
    showNotice("Tick the consent checkbox before cloning a voice.", true);
    return;
  }
  $("cloneBtn").disabled = true;
  try {
    const file = $("voiceClip").files[0];
    if (file) {
      const body = new FormData();
      body.append("text", $("voiceInput").value);
      body.append("consent", "true");
      body.append("clip", file);
      await playVoice(await api("/api/org/voice/clone", { method: "POST", body }));
    } else {
      const lib = await api("/api/org/library");
      const clip = (lib.media || []).find((m) => m.folder === "raw_data" && m.media_type === "video" && m.analysis);
      if (!clip) throw new Error("Upload a short reference clip or analyse a library clip first.");
      await playVoice(await api("/api/org/voice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: $("voiceInput").value, consent: true, clone: true, media_id: clip.id }),
      }));
    }
  } catch (err) {
    showNotice(err.message, true);
  } finally {
    $("cloneBtn").disabled = false;
  }
});

$("existingVoiceBtn").addEventListener("click", async () => {
  $("existingVoiceBtn").disabled = true;
  try {
    await playVoice(await api("/api/org/voice", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: $("voiceInput").value, use_existing_voice: true }),
    }));
  } catch (err) {
    showNotice(err.message, true);
  } finally {
    $("existingVoiceBtn").disabled = false;
  }
});

$("resetBtn").addEventListener("click", async () => {
  await api("/api/org/reset", { method: "POST" });
  showNotice("Demo reset. Stored analysis was kept.");
  await refreshAll();
});

refreshAll().catch((err) => showNotice(err.message, true));
