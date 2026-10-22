/* Panel behaviour: transcribe, repair, review, caption. */
"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const BRIDGE_GAP = 0.12;
  const OUTLINE = 0.09;
  const SAVED = ["backend", "model", "language", "llm-url", "llm-model", "use-glossary", "use-homophones",
    "use-llm", "per-cue", "size", "position", "color", "uppercase", "strip", "animate", "bridge"];

  // heard: words as transcribed. items: the same words in review order, grouped by fix.
  const state = { sequence: null, heard: [], items: [], busy: false };

  /* ---------- helpers ---------- */

  function el(tag, props = {}, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  }

  function say(text, tone = "") {
    $("status").textContent = text;
    $("status").dataset.tone = tone;
  }

  function clock(seconds, digits = 3) {
    const ms = Math.round(seconds * 1000);
    const minutes = Math.floor(ms / 60000);
    const rest = ((ms % 60000) / 1000).toFixed(digits).padStart(digits ? digits + 3 : 2, "0");
    return `${String(minutes).padStart(2, "0")}:${rest}`;
  }

  const plural = (n, noun) => `${n} ${noun}${n === 1 ? "" : noun.endsWith("x") ? "es" : "s"}`;

  /** Run one long task at a time, showing elapsed time and any error in the footer. */
  async function task(label, work) {
    if (state.busy) return;
    state.busy = true;
    syncButtons();
    const started = Date.now();
    say(`${label}...`, "busy");
    const ticker = setInterval(() => {
      say(`${label}... ${Math.round((Date.now() - started) / 1000)}s`, "busy");
    }, 1000);
    try {
      const message = await work();
      clearInterval(ticker);
      say(message, "done");
    } catch (error) {
      clearInterval(ticker);
      say(error.message, "error");
      if (!VoxApi.isOnline()) showLink(false);
    } finally {
      state.busy = false;
      syncButtons();
    }
  }

  function syncButtons() {
    const hasWords = state.items.length > 0;
    $("transcribe").disabled = state.busy;
    $("repair").disabled = state.busy || !state.heard.length;
    $("add-overlay").disabled = state.busy || !hasWords;
    $("add-srt").disabled = state.busy || !hasWords;
    $("add-markers").disabled = state.busy || !keptFixes().length;
  }

  const finalWords = () => state.items.flatMap((i) => (i.fix && !i.kept ? i.fix.source : i.words));
  const keptFixes = () => state.items.filter((i) => i.fix && i.kept).map((i) => i.fix);

  /* ---------- connection and sequence ---------- */

  function showLink(on) {
    $("link").dataset.state = on ? "on" : "off";
    $("link-text").textContent = on ? "Companion on" : "Offline";
  }

  async function connect() {
    $("link-text").textContent = "Connecting";
    const health = await VoxApi.connect();
    showLink(Boolean(health));
    for (const option of $("backend").options) {
      const missing = health && health.backends[option.value] === false;
      option.disabled = missing;
      option.textContent = option.textContent.replace(" (not installed)", "") + (missing ? " (not installed)" : "");
    }
    if ($("backend").selectedOptions[0].disabled || (!health && !VoxHost.isPremiere)) $("backend").value = "mock";
    syncBackend();
    if (health && !health.ffmpeg) say("FFmpeg is not on PATH. Transcribing media and rendering need it.", "error");
    else if (!health && VoxHost.isPremiere) say("The companion is not running. Start it with: python -m companion", "error");
    if (health) $("glossary").value = JSON.stringify(await VoxApi.get("/glossary"), null, 2);
  }

  async function readSequence() {
    const sequence = await VoxHost.call("getSequence");
    state.sequence = sequence;
    $("seq-name").textContent = sequence.name;
    $("seq-meta").textContent = [
      `${sequence.width}\u00d7${sequence.height}`,
      `${Number(sequence.fps.toFixed(3))} fps`,
      sequence.track ? `voice on ${sequence.track}` : "no media audio",
      `${clock(sequence.range.start, 0)} to ${clock(sequence.range.end, 0)}`,
    ].join(", ");
    layoutMonitor();
    return sequence;
  }

  function syncBackend() {
    const speech = ["faster-whisper", "whisperx"].includes($("backend").value);
    document.querySelectorAll("[data-speech]").forEach((node) => (node.hidden = !speech));
    $("transcribe").textContent = $("backend").value === "srt" ? "Choose SRT" : "Transcribe";
  }

  /* ---------- transcribe and repair ---------- */

  function transcribe() {
    return task("Transcribing", async () => {
      const backend = $("backend").value;
      const sequence = await readSequence();
      const body = {
        backend,
        clips: sequence.clips,
        range_start: sequence.range.start,
        range_end: sequence.range.end,
        model: $("model").value,
        language: $("language").value.trim() || null,
      };
      if (backend === "srt") {
        body.srt_path = (await VoxHost.call("pickSrt")).path;
        if (!body.srt_path) return "No SRT chosen.";
      }
      const { words } = await VoxApi.post("/transcribe", body);
      if (!words.length) throw new Error("No speech found between the in and out points.");
      state.heard = words;
      setItems(words, []);
      $("skipped").hidden = true;
      showTab("words");
      return `${plural(words.length, "word")} transcribed. Next, repair them.`;
    });
  }

  function repair() {
    return task("Repairing", async () => {
      const body = {
        words: state.heard,
        script: $("script").value,
        glossary: $("use-glossary").checked,
        homophones: $("use-homophones").checked,
      };
      if ($("use-llm").checked) {
        body.llm = { model: $("llm-model").value.trim(), base_url: $("llm-url").value.trim(), api_key: $("llm-key").value };
        if (!body.llm.model) throw new Error("Enter a model name for the language model pass.");
      }
      const result = await VoxApi.post("/repair", body);
      setItems(result.words, result.fixes);
      $("skipped").hidden = !result.skipped.length;
      $("skipped").textContent = `In the script but not heard: ${result.skipped.join(" ")}`;
      showTab("fixes");
      const summary = result.fixes.length ? `${plural(result.fixes.length, "fix")}. Every timestamp kept.` : "Nothing to fix.";
      return [summary, ...result.warnings].join(" ");
    });
  }

  function setItems(words, fixes) {
    const byIndex = new Map(fixes.map((fix) => [fix.index, fix]));
    state.items = [];
    for (let i = 0; i < words.length; ) {
      const fix = byIndex.get(i);
      const count = fix ? fix.count : 1;
      state.items.push({ fix, kept: true, words: words.slice(i, i + count).map((w) => ({ ...w })) });
      i += count;
    }
    $("review").hidden = $("captions").hidden = false;
    renderReview();
  }

  /* ---------- review ---------- */

  function showTab(name) {
    for (const tab of ["fixes", "words"]) {
      $(tab).hidden = tab !== name;
      $(`tab-${tab}`).setAttribute("aria-selected", String(tab === name));
      $(`tab-${tab}`).tabIndex = tab === name ? 0 : -1;
    }
  }

  function renderReview() {
    const rows = state.items.filter((item) => item.fix).map(fixRow);
    $("fixes").replaceChildren(...(rows.length ? rows : [el("p", { className: "empty", textContent: "No fixes yet." })]));
    $("words").replaceChildren(...state.items.flatMap((item) => [...wordNodes(item)]));
    $("tab-fixes").textContent = rows.length ? `Fixes (${rows.length})` : "Fixes";
    syncButtons();
    refreshCues();
  }

  function seekButton(seconds) {
    const button = el("button", { type: "button", className: "time", textContent: clock(seconds), title: "Move the playhead here" });
    button.onclick = () => VoxHost.call("seek", seconds).catch((error) => say(error.message, "error"));
    return button;
  }

  function fixRow(item) {
    const { fix } = item;
    const reason = { script: "Script", glossary: "Glossary", homophone: "Homophone rule", llm: "Language model" }[fix.kind];
    const note = el("small", {
      className: fix.needs_review ? "check" : "",
      textContent: fix.needs_review ? `${reason}, check by ear` : reason,
    });
    const toggle = el("button", { type: "button", className: "keep", textContent: item.kept ? "Undo" : "Apply" });
    toggle.setAttribute("aria-label", `${toggle.textContent} ${fix.original} to ${fix.replacement}`);
    toggle.onclick = () => {
      item.kept = !item.kept;
      renderReview();
      const again = $("fixes").children[state.items.filter((i) => i.fix).indexOf(item)];
      again.querySelector(".keep").focus();
    };
    return el(
      "div",
      { className: item.kept ? "fix" : "fix off" },
      seekButton(fix.start),
      el("div", { className: "change" }, el("s", { textContent: fix.original }), " \u2192 ", el("b", { textContent: fix.replacement }), note),
      toggle
    );
  }

  function* wordNodes(item) {
    const words = item.fix && !item.kept ? item.fix.source : item.words;
    for (const word of words) {
      const node = el("button", { type: "button", className: "word", textContent: word.text });
      node.title = `${clock(word.start)} to ${clock(word.end)}. Click to edit.`;
      node.dataset.start = word.start;
      if (item.fix && item.kept) node.classList.add(item.fix.needs_review ? "review" : "fixed");
      if (!item.fix || item.kept) node.onclick = () => editWord(node, item, word);
      yield node;
      yield " ";
    }
  }

  /** Swap a word for a text box. Only the text can change, never the timing. */
  function editWord(node, item, word) {
    const input = el("input", { value: word.text });
    input.setAttribute("aria-label", `Edit ${word.text}`);
    let settled = false;
    const finish = (save) => {
      if (settled) return;
      settled = true;
      const text = input.value.trim();
      if (save && text) {
        word.text = text;
        if (item.fix) item.fix = { ...item.fix, replacement: item.words.map((w) => w.text).join(" ") };
      }
      renderReview();
    };
    input.onkeydown = (event) => {
      if (event.key === "Enter") finish(true);
      if (event.key === "Escape") finish(false);
    };
    input.onblur = () => finish(true);
    node.replaceWith(input);
    input.select();
  }

  /* ---------- captions ---------- */

  const cueOptions = () => ({
    words_per_cue: Math.min(8, Math.max(1, parseInt($("per-cue").value, 10) || 1)),
    max_chars: 24,
    strip_punctuation: $("strip").checked,
    uppercase: $("uppercase").checked,
    bridge_gap: $("bridge").checked ? BRIDGE_GAP : 0,
  });

  const style = () => ({
    size: Number($("size").value) / 100,
    position: Number($("position").value) / 100,
    color: $("color").value,
    outline: OUTLINE,
    animate: $("animate").checked,
  });

  /** Approximate cues for the on-screen preview. Exports always use the companion's own. */
  function previewCues() {
    const options = cueOptions();
    const cues = [];
    let open = null;
    for (const word of finalWords()) {
      let text = word.text;
      if (options.strip_punctuation) text = text.replace(/^[^\p{L}\p{N}_$@#&+]+|[^\p{L}\p{N}_%+#]+$/gu, "");
      if (options.uppercase) text = text.toUpperCase();
      if (!text) continue;
      const joins = open && open.count < options.words_per_cue && !open.closed && word.start - open.end <= 0.6 &&
        `${open.text} ${text}`.length <= options.max_chars;
      if (joins) {
        open.text += ` ${text}`;
        open.end = word.end;
        open.count += 1;
      } else {
        if (open && word.start - open.end <= options.bridge_gap) open.end = word.start;
        open = { text, start: word.start, end: word.end, count: 1 };
        cues.push(open);
      }
      open.closed = /[.!?\u2026]["')\]]*$/.test(word.text);
    }
    return cues;
  }

  const captionJob = (extra) => ({
    words: finalWords(),
    options: cueOptions(),
    name: state.sequence.name,
    out_dir: state.sequence.projectDir ? `${state.sequence.projectDir}/VoxFix` : null,
    ...extra,
  });

  const wrote = (path) => (path ? ` Saved ${path}` : " Nothing was written in this offline preview.");

  function addSrt() {
    return task("Adding captions", async () => {
      const { path } = await VoxApi.post("/captions/srt", captionJob());
      await VoxHost.call("addCaptionTrack", path);
      return `Caption track added.${wrote(path)}`;
    });
  }

  function addOverlay() {
    return task("Rendering", async () => {
      const { width, height, fps } = await readSequence();
      const job = captionJob({ style: style(), frame: { width, height, fps } });
      const { path, start } = await VoxApi.post("/captions/mov", job);
      const last = job.words[job.words.length - 1].end;
      const { track } = await VoxHost.call("addOverlay", path, start, last + 0.1);
      return `Captions placed on ${track}.${wrote(path)}`;
    });
  }

  function addMarkers() {
    return task("Marking fixes", async () => {
      const { added } = await VoxHost.call("addMarkers", keptFixes());
      return `${plural(added, "marker")} on the timeline.`;
    });
  }

  /* ---------- caption monitor ---------- */

  const player = { cues: [], playing: false, time: 0, last: 0, shown: null };

  function layoutMonitor() {
    const { width, height } = state.sequence || { width: 16, height: 9 };
    const slot = $("monitor").parentElement;
    const limit = VoxHost.isPremiere ? 200 : Math.max(180, slot.clientHeight);
    const scale = Math.min(slot.clientWidth / width, limit / height);
    $("monitor").style.width = `${width * scale}px`;
    $("monitor").style.height = `${height * scale}px`;
    player.shown = null;
    drawCaption();
  }

  function refreshCues() {
    player.cues = previewCues();
    player.shown = null;
    if (player.cues.length && !player.time) player.time = player.cues[0].start;
    drawCaption();
  }

  function drawCaption() {
    const cue = player.cues.find((c) => c.start <= player.time && player.time < c.end) || null;
    if (cue === player.shown) return;
    player.shown = cue;
    const caption = $("caption");
    caption.textContent = cue ? cue.text : "";
    if (!cue) return;
    const box = $("monitor");
    const { size, position, color, animate } = style();
    let font = Math.min(box.clientWidth, box.clientHeight) * size;
    caption.style.cssText = `top:${position * 100}%;color:${color};font-size:${font}px`;
    const room = box.clientWidth * 0.86;
    if (caption.offsetWidth > room) font *= room / caption.offsetWidth;
    caption.style.fontSize = `${font}px`;
    caption.style.textShadow = Array.from({ length: 16 }, (_, i) => {
      const angle = (i * Math.PI) / 8;
      const reach = font * OUTLINE;
      return `${(Math.cos(angle) * reach).toFixed(2)}px ${(Math.sin(angle) * reach).toFixed(2)}px 0 #000`;
    }).join(",");
    caption.classList.remove("pop");
    if (animate && player.playing) {
      void caption.offsetWidth; // restart the animation
      caption.classList.add("pop");
    }
  }

  function moveTo(seconds) {
    player.time = seconds;
    drawCaption();
    const live = player.shown;
    document.querySelectorAll(".word").forEach((node) => {
      const start = Number(node.dataset.start);
      node.classList.toggle("live", Boolean(live) && start >= live.start && start < live.end);
    });
    const head = document.querySelector(".playhead");
    if (head) head.style.left = `${(seconds / state.sequence.duration) * 100}%`;
  }

  function tick(now) {
    if (!player.playing) return;
    const words = finalWords();
    const end = VoxHost.isPremiere ? words[words.length - 1].end + 0.4 : state.sequence.duration;
    const next = player.time + (now - player.last) / 1000;
    player.last = now;
    moveTo(next < end ? next : VoxHost.isPremiere ? words[0].start : 0);
    requestAnimationFrame(tick);
  }

  function togglePlay() {
    if (!state.items.length) return;
    player.playing = !player.playing;
    player.last = performance.now();
    if (player.playing) requestAnimationFrame(tick);
  }

  /* ---------- browser preview timeline ---------- */

  function clipNode(className, text, start, end) {
    const node = el("div", { className: `clip ${className}`, textContent: text });
    const total = state.sequence.duration;
    node.style.left = `${(start / total) * 100}%`;
    node.style.width = `calc(${((end - start) / total) * 100}% - 1px)`;
    return node;
  }

  function drawTimeline() {
    const { duration, clips } = state.sequence;
    const { captions, overlay, markers } = VoxHost.timeline;
    const ruler = el("div", { className: "ruler" });
    for (let s = 0; s < duration; s += 2) {
      const mark = el("i", { textContent: clock(s, 0) });
      mark.style.left = `${(s / duration) * 100}%`;
      ruler.append(mark);
    }
    for (const fix of markers) {
      const flag = el("span", { className: fix.needs_review ? "marker review" : "marker", title: `${fix.original} > ${fix.replacement}` });
      flag.style.left = `${(fix.start / duration) * 100}%`;
      ruler.append(flag);
    }
    const lane = (name, nodes) => el("div", { className: "track" }, el("span", { textContent: name }), el("div", { className: "lane" }, ...nodes));
    const media = (className) => clips.map((c) => clipNode(className, "demo-take.mp4", c.start, c.end));
    const rows = [
      lane("V2", overlay.map((c) => clipNode("caption", c.text, c.start, c.end))),
      lane("V1", media("")),
      lane("A1", media("sound")),
    ];
    if (captions.length) rows.unshift(lane("C1", captions.map((c) => clipNode("subtitle", c.text, c.start, c.end))));
    rows[0].querySelector(".lane").append(el("div", { className: "playhead" }));
    $("timeline").replaceChildren(ruler, ...rows);
    const head = document.querySelector(".playhead");
    head.style.bottom = `${-39 * (rows.length - 1)}px`;
    moveTo(player.time);
  }

  function startPreview() {
    document.body.classList.add("preview");
    $("stage").hidden = false;
    $("stage-monitor").append($("monitor"));
    $("monitor-slot").hidden = true;
    $("script").value = VOXFIX_DEMO.script;
    Object.assign(VoxHost.timeline, { cues: () => player.cues.map((c) => ({ ...c })), onChange: drawTimeline, onSeek: moveTo });
  }

  /* ---------- wiring ---------- */

  function restore() {
    let saved = {};
    try {
      saved = JSON.parse(localStorage.getItem("voxfix-settings")) || {};
    } catch (error) {
      // Damaged settings are not worth stopping for.
    }
    for (const id of SAVED) {
      const input = $(id);
      if (saved[id] === undefined) continue;
      if (input.type === "checkbox") input.checked = saved[id];
      else input.value = saved[id];
    }
  }

  function remember() {
    const values = SAVED.map((id) => [id, $(id).type === "checkbox" ? $(id).checked : $(id).value]);
    localStorage.setItem("voxfix-settings", JSON.stringify(Object.fromEntries(values)));
  }

  $("link").onclick = connect;
  $("refresh").onclick = () => readSequence().then(() => say("Sequence read."), (error) => say(error.message, "error"));
  $("transcribe").onclick = transcribe;
  $("repair").onclick = repair;
  $("add-srt").onclick = addSrt;
  $("add-overlay").onclick = addOverlay;
  $("add-markers").onclick = addMarkers;
  $("monitor").onclick = togglePlay;
  $("monitor").title = "Click to play or pause";
  $("backend").onchange = syncBackend;
  $("use-llm").onchange = () => ($("llm-fields").hidden = !$("use-llm").checked);
  $("save-glossary").onclick = () =>
    task("Saving glossary", async () => {
      let data;
      try {
        data = JSON.parse($("glossary").value);
      } catch (error) {
        throw new Error(`The glossary is not valid JSON: ${error.message}`);
      }
      const { path } = await VoxApi.put("/glossary", data);
      return `Glossary saved to ${path}`;
    });
  for (const tab of ["fixes", "words"]) {
    $(`tab-${tab}`).onclick = () => showTab(tab);
    $(`tab-${tab}`).onkeydown = (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      const other = tab === "fixes" ? "words" : "fixes";
      showTab(other);
      $(`tab-${other}`).focus();
    };
  }
  for (const id of ["per-cue", "size", "position", "color", "uppercase", "strip", "animate", "bridge"]) {
    $(id).addEventListener("input", refreshCues);
  }
  document.addEventListener("change", remember);
  window.addEventListener("resize", layoutMonitor);

  async function start() {
    restore();
    $("use-llm").onchange();
    syncBackend();
    syncButtons();
    if (!VoxHost.isPremiere) startPreview();
    await readSequence().catch(() => {}); // no sequence open yet is fine at startup
    if (!VoxHost.isPremiere) {
      drawTimeline();
      say("Press Transcribe to load the demo take.");
    }
    await connect();
  }

  start().catch((error) => say(error.message, "error"));
})();
