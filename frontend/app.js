// Chitikedu frontend: plain JS, hash routing, no build step (hosted on AWS Amplify).
const API = window.CHITIKEDU_CONFIG.API_URL;
const app = document.getElementById("app");

const STATUS_TEXT = {
  UPLOADING: "Uploading the recording…",
  TRANSCRIBING: "Listening to every word (Amazon Transcribe)…",
  STRUCTURING: "Writing it down step by step (Strands agent on Bedrock)…",
  READY: "Ready",
  FAILED: "Something went wrong",
};

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    ...opts,
    headers: { "content-type": "application/json", ...(opts.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

// ------------------------------------------------------------------ router
let pollTimer = null;
async function route() {
  clearTimeout(pollTimer);
  const [, page, id] = location.hash.split("/");
  try {
    if (page === "new") return renderNew();
    if (page === "r" && id) return renderRecipe(id);
    return renderHome();
  } catch (e) {
    app.innerHTML = `<p class="error">${esc(e.message)}</p>`;
  }
}
window.addEventListener("hashchange", route);
route();

// ------------------------------------------------------------------ home
async function renderHome() {
  app.innerHTML = `
    <section class="hero">
      <h1>Ammamma doesn't measure.<br/>She knows <em>by feel</em>.</h1>
      <p>Record her making the dish and talking it through, in Telugu, Hindi, Tamil or English,
      mixed however she speaks. We turn it into steps a beginner can follow, with her own words,
      her "konchem", and a picture of how it should look at each stage.</p>
      <a href="#/new" class="btn">Save a family recipe</a>
    </section>
    <section><h2>Saved recipes</h2><div id="list" class="cards">Loading…</div></section>`;
  const { recipes } = await api("/recipes");
  document.getElementById("list").innerHTML = recipes.length
    ? recipes
        .map(
          (r) => `<a class="card" href="#/r/${r.recipe_id}">
            <strong>${esc(r.recipe?.title || r.dish_name || "Untitled recipe")}</strong>
            <span>${esc(r.cook_name ? "by " + r.cook_name : "")}</span>
            <span class="pill pill-${r.status}">${esc(r.status === "READY" ? "Ready" : "In progress")}</span>
          </a>`
        )
        .join("")
    : `<p class="muted">No recipes yet. The first one is the most precious.</p>`;
}

// ------------------------------------------------------------------ new
function renderNew() {
  app.innerHTML = `
    <section class="panel">
      <h1>Save a recipe</h1>
      <label>Who is cooking? <input id="cook" placeholder="e.g. Ammamma, Nanamma, Nani, Amma" /></label>
      <label>What are they making? <input id="dish" placeholder="e.g. Sakinalu, Ariselu, Gajar ka halwa" /></label>
      <label>Which language will they speak?
        <select id="lang">
          <option value="te-IN,en-IN" selected>Telugu (with some English)</option>
          <option value="hi-IN,en-IN">Hindi (with some English)</option>
          <option value="ta-IN,en-IN">Tamil (with some English)</option>
          <option value="te-IN">Only Telugu</option>
          <option value="en-IN">Only English</option>
        </select>
      </label>

      <div class="choose">
        <button class="btn" id="recBtn">● Record her voice</button>
        <span class="muted">or</span>
        <label class="btn btn-ghost">Upload a recording
          <input type="file" id="file" accept="video/*,audio/*" hidden />
        </label>
      </div>
      <p id="msg" class="muted"></p>
    </section>`;

  const msg = document.getElementById("msg");
  document.getElementById("file").onchange = (e) => e.target.files[0] && submit(e.target.files[0]);

  let recorder = null;
  document.getElementById("recBtn").onclick = async (e) => {
    const btn = e.currentTarget;
    if (recorder) {
      recorder.stop();
      btn.textContent = "Saving…";
      btn.disabled = true;
      return;
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const chunks = [];
    recorder = new MediaRecorder(stream, MediaRecorder.isTypeSupported("audio/webm") ? { mimeType: "audio/webm" } : {});
    recorder.ondataavailable = (ev) => ev.data.size && chunks.push(ev.data);
    recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      submit(new Blob(chunks, { type: recorder.mimeType.split(";")[0] || "audio/webm" }));
    };
    recorder.start(1000);
    btn.textContent = "■ Stop recording";
    msg.textContent = "Recording… let her talk naturally. Ask “entha?” or “ela telustundi?” whenever she says “konchem” or “ila”.";
  };

  async function submit(blob) {
    msg.textContent = "Uploading…";
    const type = (blob.type || "video/mp4").split(";")[0];
    const { recipe_id, upload_url } = await api("/recipes", {
      method: "POST",
      body: JSON.stringify({
        cook_name: document.getElementById("cook").value,
        dish_name: document.getElementById("dish").value,
        languages: document.getElementById("lang").value.split(","),
        content_type: type,
      }),
    });
    const put = await fetch(upload_url, { method: "PUT", headers: { "content-type": type }, body: blob });
    if (!put.ok) throw new Error("Upload failed");
    location.hash = `#/r/${recipe_id}`;
  }
}

// ------------------------------------------------------------------ recipe
async function renderRecipe(id) {
  const item = await api(`/recipes/${id}`);
  if (item.status !== "READY") {
    const steps = ["UPLOADING", "TRANSCRIBING", "STRUCTURING"];
    const at = steps.indexOf(item.status);
    app.innerHTML = `
      <section class="panel center">
        <h1>${esc(item.dish_name || "Your recipe")}</h1>
        <ol class="progress">${steps
          .map((s, i) => `<li class="${i < at ? "done" : i === at ? "now" : ""}">${STATUS_TEXT[s]}</li>`)
          .join("")}</ol>
        ${item.status === "FAILED" ? `<p class="error">${esc(item.error || "Failed")}</p>` : `<p class="muted">This takes a minute or two.</p>`}
      </section>`;
    if (item.status !== "FAILED") pollTimer = setTimeout(() => renderRecipe(id), 4000);
    return;
  }

  const r = item.recipe;
  const isVideo = (item.media_type || "").startsWith("video");
  app.innerHTML = `
    <article class="recipe">
      <header>
        <p class="eyebrow">${esc(item.cook_name ? item.cook_name + "'s" : "Family")} recipe</p>
        <h1>${esc(r.title)} ${r.title_local ? `<small>${esc(r.title_local)}</small>` : ""}</h1>
        <p>${esc(r.summary)}</p>
        <p class="meta">${[r.servings_hint, r.total_time_hint].filter(Boolean).map(esc).join(" · ")}</p>
      </header>

      ${isVideo ? `<video id="player" controls playsinline crossorigin="anonymous" src="${esc(item.media_url)}"></video>`
                : `<audio id="player" controls crossorigin="anonymous" src="${esc(item.media_url)}"></audio>`}

      <section>
        <h2>Ingredients</h2>
        <ul class="ingredients">${r.ingredients
          .map(
            (g) => `<li>
              <span class="name">${esc(g.name)}${g.local_name ? ` <i>(${esc(g.local_name)})</i>` : ""}</span>
              <span class="qty">${esc(g.quantity_as_said || "")}
                ${g.is_by_feel ? `<span class="byfeel" title="She measures this by feel">by feel</span>` : ""}
                ${g.beginner_estimate ? `<small>≈ ${esc(g.beginner_estimate)}</small>` : ""}</span>
            </li>`
          )
          .join("")}</ul>
      </section>

      <section>
        <h2>Steps</h2>
        <ol class="steps">${r.steps
          .map(
            (s) => `<li class="step">
              <div class="frame" data-t="${s.cue_seconds ?? ""}">${s.cue_seconds != null && isVideo ? "<span>loading frame…</span>" : ""}</div>
              <div>
                <p class="instr">${esc(s.instruction)}</p>
                ${s.cook_quote ? `<blockquote>“${esc(s.cook_quote)}”</blockquote>` : ""}
                ${s.sensory_cues.length ? `<ul class="cues">${s.sensory_cues.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}
                <p class="meta">${[s.heat !== "unspecified" ? s.heat + " flame" : "", s.duration_hint].filter(Boolean).map(esc).join(" · ")}
                  <button class="link" data-seek="${s.start_seconds}">▶ hear it at ${mmss(s.start_seconds)}</button></p>
              </div>
            </li>`
          )
          .join("")}</ol>
      </section>

      ${r.cook_tips.length ? `<section><h2>${esc(item.cook_name || "Family")}'s tips</h2><ul>${r.cook_tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></section>` : ""}

      ${r.questions_for_cook.length ? `
      <section class="panel">
        <h2>Ask ${esc(item.cook_name || "the cook")} next time</h2>
        <p class="muted">A microphone can't see a hand gesture. Fill in what you learn and the recipe updates.</p>
        <form id="qa">${r.questions_for_cook
          .map(
            (q, i) => `<label><strong>${esc(q.question)}</strong><small>${esc(q.why)}</small>
              <input name="a${i}" data-q="${esc(q.question)}" placeholder="Her answer…" /></label>`
          )
          .join("")}
          <button class="btn">Update recipe</button></form>
      </section>` : ""}
    </article>`;

  const player = document.getElementById("player");
  app.querySelectorAll("[data-seek]").forEach((b) =>
    b.addEventListener("click", () => {
      player.currentTime = +b.dataset.seek;
      player.play();
      player.scrollIntoView({ behavior: "smooth", block: "center" });
    })
  );
  const qa = document.getElementById("qa");
  if (qa)
    qa.onsubmit = async (e) => {
      e.preventDefault();
      const answers = [...qa.querySelectorAll("input")]
        .filter((i) => i.value.trim())
        .map((i) => ({ question: i.dataset.q, answer: i.value.trim() }));
      if (!answers.length) return;
      await api(`/recipes/${id}/answers`, { method: "POST", body: JSON.stringify({ answers }) });
      renderRecipe(id);
    };
  if (isVideo) captureFrames(item.media_url);
}

// Grab a still from the recording at each step's cue time, entirely in the browser.
async function captureFrames(src) {
  const frames = [...app.querySelectorAll(".frame[data-t]")].filter((f) => f.dataset.t !== "");
  if (!frames.length) return;
  const v = document.createElement("video");
  v.crossOrigin = "anonymous";
  v.muted = true;
  v.preload = "auto";
  v.src = src;
  await new Promise((ok, fail) => ((v.onloadeddata = ok), (v.onerror = fail))).catch(() => null);
  for (const f of frames) {
    try {
      v.currentTime = Math.min(+f.dataset.t, (v.duration || 1e9) - 0.1);
      await new Promise((ok) => (v.onseeked = ok));
      const c = document.createElement("canvas");
      c.width = 480;
      c.height = Math.round((480 * v.videoHeight) / v.videoWidth) || 270;
      c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
      f.innerHTML = `<img alt="How it should look at this step" src="${c.toDataURL("image/jpeg", 0.8)}"/><span>${mmss(+f.dataset.t)}</span>`;
    } catch {
      f.innerHTML = "";
    }
  }
}
