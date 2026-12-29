(() => {
  const $ = (id) => document.getElementById(id);
  const STORAGE_KEY = "interview.sessionId";

  const views = { setup: $("view-setup"), chat: $("view-chat"), eval: $("view-eval"), dashboard: $("view-dashboard") };
  const transcriptEl = $("transcript");
  const input = $("c-input");
  const sendBtn = $("send-btn");

  let sessionId = localStorage.getItem(STORAGE_KEY);
  let busy = false;
  // Bumped on every navigation; async work checks it so a slow response can't switch the screen later.
  let navToken = 0;
  const nav = () => ++navToken;
  const stale = (token) => token !== navToken;
  // On touch keyboards Enter must insert a new line; there is no Shift key.
  const touchKeyboard = window.matchMedia("(pointer: coarse)").matches;

  function show(name) {
    for (const [key, el] of Object.entries(views)) el.hidden = key !== name;
    $("bar-actions").hidden = name !== "chat";
    $("bar-nav").hidden = name === "chat";
    $("brand-role").hidden = name !== "chat";
    const current = { "nav-new": name === "setup", "nav-dashboard": name === "dashboard" || name === "eval" };
    for (const [id, on] of Object.entries(current)) {
      if (on) $(id).setAttribute("aria-current", "page");
      else $(id).removeAttribute("aria-current");
    }
    window.scrollTo(0, 0);
  }

  async function api(path, options = {}) {
    let res;
    try {
      res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
    } catch {
      const err = new Error("The server couldn't be reached. Check your connection and try again.");
      err.status = 0;
      throw err;
    }
    let data = null;
    try { data = await res.json(); } catch { /* empty body */ }
    if (!res.ok) {
      const detail = data && data.detail;
      const message = Array.isArray(detail)
        ? detail.map((d) => d.msg).join(" ")
        : detail || `Request failed (${res.status}).`;
      const err = new Error(message);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  // Strip stray markdown emphasis the model may add.
  const clean = (text) => String(text ?? "").replace(/\*\*(.+?)\*\*/g, "$1").replace(/(^|\s)\*(\S.+?)\*/g, "$1$2");

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v);
    }
    for (const child of [].concat(children)) if (child != null) node.append(child);
    return node;
  }

  /* ---------- Setup ---------- */

  let roles = {};

  // Keeps the current choice if it is still offered; a single option is chosen automatically.
  function fillSelect(select, options, placeholder) {
    const entries = Object.entries(options);
    const previous = select.value;
    select.replaceChildren(
      el("option", { value: "", text: placeholder }),
      ...entries.map(([value, label]) => el("option", { value, text: label })),
    );
    if (previous in options) select.value = previous;
    else select.value = entries.length === 1 ? entries[0][0] : "";
  }

  // Levels and locations depend on the role.
  function syncRoleFields() {
    const role = roles[$("f-role").value];
    fillSelect($("f-level"), role ? role.levels : {}, role ? "Choose a level" : "Choose a role first");
    fillSelect($("f-location"), role ? role.locations : {}, role ? "Choose a location" : "Choose a role first");
    for (const id of ["f-level", "f-location"]) {
      $(id).disabled = !role;
      $(id).dispatchEvent(new Event("change"));
    }
  }

  async function loadConfig() {
    roles = (await api("/api/config")).roles;
    fillSelect($("f-role"), Object.fromEntries(Object.entries(roles).map(([k, r]) => [k, r.title])), "Choose a role");
    $("f-role").disabled = false;
    syncRoleFields();
  }

  $("f-role").addEventListener("change", syncRoleFields);

  function setupError(message) {
    const box = $("setup-error");
    box.textContent = message;
    box.hidden = !message;
  }

  function clearSetupErrors() {
    setupError("");
    for (const f of $("setup-form").querySelectorAll("[aria-invalid]")) f.removeAttribute("aria-invalid");
  }

  // A field marked invalid clears as soon as it is corrected.
  for (const id of ["f-name", "f-role", "f-level", "f-location", "f-cv"]) {
    const field = $(id);
    const recheck = () => {
      if (field.getAttribute("aria-invalid") !== "true") return;
      const ok = id === "f-cv" ? field.value.trim().length >= 40 : field.value.trim() !== "";
      if (ok) field.removeAttribute("aria-invalid");
      if (!$("setup-form").querySelector('[aria-invalid="true"]')) setupError("");
    };
    field.addEventListener("input", recheck);
    field.addEventListener("change", recheck);
  }

  $("setup-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = {
      name: $("f-name"), role: $("f-role"), level: $("f-level"), location: $("f-location"), cv: $("f-cv"),
    };
    const values = Object.fromEntries(Object.entries(fields).map(([k, f]) => [k, f.value.trim()]));

    const problems = [];
    for (const f of Object.values(fields)) f.removeAttribute("aria-invalid");
    if (!values.name) { problems.push("your name"); fields.name.setAttribute("aria-invalid", "true"); }
    if (!values.role) { problems.push("a role"); fields.role.setAttribute("aria-invalid", "true"); }
    else {
      if (!values.level) { problems.push("an experience level"); fields.level.setAttribute("aria-invalid", "true"); }
      if (!values.location) { problems.push("a location"); fields.location.setAttribute("aria-invalid", "true"); }
    }
    if (values.cv.length < 40) { problems.push("your CV text (at least a few lines)"); fields.cv.setAttribute("aria-invalid", "true"); }
    if (problems.length) {
      setupError(`Add ${problems.join(", ")} to start.`);
      form.querySelector('[aria-invalid="true"]').focus();
      return;
    }
    setupError("");

    const btn = $("start-btn");
    const token = nav();
    btn.disabled = true;
    btn.setAttribute("aria-busy", "true");
    btn.textContent = "Preparing your interview…";
    try {
      const data = await api("/api/sessions", { method: "POST", body: JSON.stringify(values) });
      sessionId = data.sessionId;
      localStorage.setItem(STORAGE_KEY, sessionId);
      if (stale(token)) return;
      transcriptEl.replaceChildren();
      addMessage("interviewer", data.reply);
      $("brand-role").textContent = data.role;
      enterChat();
    } catch (err) {
      setupError(`The interview could not start. ${err.message} Try again.`);
    } finally {
      btn.disabled = false;
      btn.removeAttribute("aria-busy");
      btn.textContent = "Start interview";
    }
  });

  /* ---------- Chat ---------- */

  // Scroll so the newest message sits above the sticky answer box, not behind it.
  function scrollToLatest(smooth = true) {
    if (views.chat.hidden) return;
    requestAnimationFrame(() => {
      window.scrollTo({ top: document.documentElement.scrollHeight, behavior: smooth ? "smooth" : "auto" });
    });
  }

  function addMessage(role, text, target = transcriptEl) {
    const isCandidate = role === "candidate";
    const node = el("div", { class: `msg ${isCandidate ? "msg-candidate" : "msg-interviewer"}` }, [
      el("div", { class: "msg-who", text: isCandidate ? "You" : "Interviewer" }),
      el("div", { class: "msg-text", text: clean(text) }),
    ]);
    target.append(node);
    if (target === transcriptEl) scrollToLatest();
    return node;
  }

  // Every way into the chat (new interview, resume, reopen) starts from a usable state.
  function enterChat() {
    setBusy(false);
    input.disabled = false;
    input.value = "";
    autoGrow();
    $("end-confirm").hidden = true;
    $("end-btn").hidden = false;
    show("chat");
    scrollToLatest(false);
    input.focus({ preventScroll: true });
  }

  function addTyping() {
    const node = el("div", { class: "msg msg-interviewer", role: "status" }, [
      el("div", { class: "msg-who", text: "Interviewer" }),
      el("div", { class: "typing", "aria-hidden": "true" }, [el("span"), el("span"), el("span")]),
      el("span", { class: "visually-hidden", text: "The interviewer is typing" }),
    ]);
    transcriptEl.append(node);
    scrollToLatest();
    return node;
  }

  function setBusy(value) {
    busy = value;
    sendBtn.disabled = value;
    $("end-btn").disabled = value;
    $("end-yes").disabled = value;
  }

  function autoGrow() {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 224)}px`;
  }

  async function exchange({ text, end = false }) {
    const chatSession = sessionId;
    setBusy(true);
    const mine = text ? addMessage("candidate", text) : null;
    const typing = addTyping();
    try {
      const data = end
        ? await api(`/api/sessions/${chatSession}/end`, { method: "POST" })
        : await api(`/api/sessions/${chatSession}/messages`, { method: "POST", body: JSON.stringify({ text }) });
      typing.remove();
      if (chatSession !== sessionId) return;
      const reply = addMessage("interviewer", data.reply);
      if (data.ended) {
        reply.classList.add("msg-closing");
        input.disabled = true;
        sendBtn.disabled = true;
        const token = navToken;
        setTimeout(() => { if (!stale(token)) openEvaluation(chatSession); }, 1400);
        return;
      }
      setBusy(false);
      input.focus({ preventScroll: true });
    } catch (err) {
      typing.remove();
      if (mine) mine.remove();
      setBusy(false);
      const retry = el("button", { type: "button", class: "btn btn-quiet", text: "Try again" });
      const box = el("div", { class: "msg-error", role: "alert" }, [
        el("span", { text: `The interviewer didn't respond, so your ${end ? "request" : "answer"} wasn't saved. ${err.message}` }),
        retry,
      ]);
      retry.addEventListener("click", () => { box.remove(); exchange({ text, end }); });
      transcriptEl.append(box);
      scrollToLatest();
      // Give the unsent answer back, unless something new was typed meanwhile.
      if (!end && text && !input.value.trim()) { input.value = text; autoGrow(); }
    }
  }

  $("composer").addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text || busy) return;
    input.value = "";
    autoGrow();
    exchange({ text });
  });

  input.addEventListener("input", autoGrow);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && !touchKeyboard) {
      event.preventDefault();
      $("composer").requestSubmit();
    }
  });

  const confirmBox = $("end-confirm");
  $("end-btn").addEventListener("click", () => { $("end-btn").hidden = true; confirmBox.hidden = false; $("end-no").focus(); });
  $("end-no").addEventListener("click", () => { confirmBox.hidden = true; $("end-btn").hidden = false; input.focus({ preventScroll: true }); });
  $("end-yes").addEventListener("click", () => {
    confirmBox.hidden = true;
    $("end-btn").hidden = false;
    exchange({ end: true });
  });

  /* ---------- Evaluation ---------- */

  // Scores may arrive as numbers or numeric strings ("8"); anything else is shown as a dash.
  const num = (v) => {
    const n = typeof v === "string" && v.trim() !== "" ? Number(v) : v;
    return typeof n === "number" && Number.isFinite(n) ? n : null;
  };
  const fmt = (v) => {
    const n = num(v);
    return n === null ? "–" : Number.isInteger(n) ? String(n) : n.toFixed(1);
  };

  function list(title, items, cls) {
    const arr = (items || []).filter(Boolean);
    return el("div", { class: cls || "" }, [
      el("h3", { text: title }),
      arr.length
        ? el("ul", {}, arr.map((item) => el("li", { text: clean(item) })))
        : el("p", { class: "empty", text: "None noted." }),
    ]);
  }

  function prose(title, text) {
    if (!text) return null;
    return el("div", {}, [el("h3", { text: title }), el("p", { text: clean(text) })]);
  }

  function renderEvaluation(data, transcript, { fromDashboard = false } = {}) {
    const root = $("eval");
    root.replaceChildren();
    const s = data.scoring;
    const ended = data.endedAt ? new Date(data.endedAt) : null;

    root.append(el("div", { class: "eval-head" }, [
      el("h1", { text: "Interview evaluation" }),
      el("p", {
        class: "eval-meta",
        text: [s?.candidateName || data.candidateName, data.role, data.experienceLevel, data.workLocation,
          ended ? ended.toLocaleDateString(undefined, { dateStyle: "medium" }) : null].filter(Boolean).join(" · "),
      }),
    ]));

    if (!s) {
      root.append(el("p", { class: "eval-note", text: "The interviewer's scores couldn't be read as structured data, so the raw output is shown below. The full transcript is stored." }));
      root.append(el("pre", { class: "raw", text: data.rawOutput || "" }));
    } else {
      const avg = data.averages || {};
      const level = s.levelExpectation ? s.levelExpectation.replace(/\s+of$/i, "") : "–";
      root.append(el("dl", { class: "summary" }, [
        el("div", {}, [el("dt", { text: "Overall score" }), el("dd", {}, [fmt(avg.overall), el("small", { text: " / 10" })])]),
        el("div", {}, [el("dt", { text: "CV grade" }), el("dd", { text: s.cvScore || "–" })]),
        el("div", {}, [el("dt", { text: "Against level expectations" }), el("dd", { text: level })]),
        el("div", {}, [el("dt", { text: "Innovation quotient" }), el("dd", {}, [fmt(s.innovationQuotient), el("small", { text: " / 10" })])]),
      ]));

      const cats = [
        ["Technical knowledge", avg.technicalKnowledge],
        ["Problem solving", avg.problemSolving],
        ["Cultural fit", avg.culturalFit],
        ["Communication", avg.communication],
      ].filter(([, v]) => num(v) !== null);
      if (cats.length) {
        root.append(el("section", { class: "section" }, [
          el("h2", { text: "Scores by category" }),
          el("div", { class: "cats" }, cats.map(([label, v]) => el("div", { class: "cat" }, [
            el("span", { text: label }),
            el("div", { class: "cat-track", role: "img", "aria-label": `${label}: ${fmt(v)} out of 10` }, [
              (() => { const f = el("div", { class: "cat-fill" }); f.style.width = `${Math.max(0, Math.min(10, num(v))) * 10}%`; return f; })(),
            ]),
            el("span", { class: "cat-val", text: fmt(v) }),
          ]))),
        ]));
      }

      const labels = {
        technicalKnowledge: "Technical knowledge",
        problemSolving: "Problem solving",
        culturalFit: "Cultural fit",
        communication: "Communication",
      };
      const questions = s.questionScores || [];
      if (questions.length) {
        root.append(el("section", { class: "section" }, [
          el("h2", { text: "By question" }),
          el("div", { class: "questions" }, questions.map((q, i) => {
            const chips = [];
            const feedback = [];
            for (const [key, label] of Object.entries(labels)) {
              if (num(q[`${key}Score`]) !== null) {
                chips.push(el("span", { class: "chip" }, [`${label} `, el("b", { text: fmt(q[`${key}Score`]) })]));
              }
              if (q[`${key}Feedback`]) feedback.push(el("dt", { text: label }), el("dd", { text: clean(q[`${key}Feedback`]) }));
            }
            return el("article", { class: "q" }, [
              el("div", { class: "q-top" }, [
                el("span", { class: "q-num", text: String(q.questionNumber ?? i + 1) }),
                el("p", { class: "q-text", text: clean(q.question) }),
              ]),
              chips.length ? el("div", { class: "q-scores" }, chips) : null,
              q.evaluation ? el("p", { class: "q-eval", text: clean(q.evaluation) }) : null,
              feedback.length ? el("details", {}, [el("summary", { text: "Feedback by category" }), el("dl", {}, feedback)]) : null,
            ]);
          })),
        ]));
      }

      root.append(el("section", { class: "section" }, [
        el("h2", { text: "Highlights" }),
        el("div", { class: "lists" }, [
          list("Key strengths", s.keyStrengths),
          list("Areas for improvement", s.areasForImprovement),
          list("Green flags", s.greenFlags, "flag-green"),
          list("Red flags", s.redFlags, "flag-red"),
        ]),
      ]));

      root.append(el("section", { class: "section" }, [
        el("h2", { text: "Notes" }),
        el("div", { class: "prose" }, [
          prose("Communication", s.communicationSkills),
          prose("Innovation", s.innovationAssessment),
          prose("CV grade", s.scoreExplanations?.cvScore),
          prose("Development plan", s.developmentPlan),
          prose("Second interview", s.secondInterviewRecommendations),
          prose("Interviewer notes", s.interviewerNotes),
        ]),
      ]));
    }

    if (transcript?.length) {
      const body = el("div", { class: "transcript" });
      for (const m of transcript) addMessage(m.role, m.content, body);
      root.append(el("details", { class: "transcript-details" }, [
        el("summary", { text: `Full transcript (${transcript.length} messages)` }),
        body,
      ]));
    }

    const again = el("button", { type: "button", class: "btn btn-quiet", text: "Start a new interview" });
    again.addEventListener("click", startOver);
    const back = el("a", { href: "#dashboard", class: "btn btn-quiet btn-link", text: "All attempts" });
    root.append(el("div", { class: "eval-actions" }, fromDashboard ? [back, again] : [again, back]));
  }

  function startOver() {
    nav();
    localStorage.removeItem(STORAGE_KEY);
    sessionId = null;
    $("setup-form").reset();
    syncRoleFields();
    clearSetupErrors();
    if (location.hash) history.pushState(null, "", location.pathname + location.search);
    show("setup");
    $("f-name").focus({ preventScroll: true });
  }

  // "New interview": go back to an interview still in progress, otherwise start a fresh one.
  async function newInterview() {
    const token = nav();
    if (location.hash) history.pushState(null, "", location.pathname + location.search);
    if (!sessionId) return startOver();
    try {
      const session = await api(`/api/sessions/${sessionId}`);
      if (stale(token)) return;
      if (session.status === "ended") return startOver();
      return resume(token);
    } catch {
      if (!stale(token)) startOver();
    }
  }

  async function openEvaluation(id = sessionId, opts = {}) {
    const token = nav();
    show("eval");
    const root = $("eval");
    root.replaceChildren(el("p", { class: "loading", text: "Loading your evaluation…" }));
    try {
      const [data, transcript] = await Promise.all([
        api(`/api/sessions/${id}/evaluation`),
        api(`/api/sessions/${id}/transcript`),
      ]);
      if (stale(token)) return;
      renderEvaluation(data, transcript, opts);
    } catch (err) {
      if (stale(token)) return;
      const retry = el("button", { type: "button", class: "btn btn-quiet", text: "Try again" });
      retry.addEventListener("click", () => openEvaluation(id, opts));
      root.replaceChildren(el("div", { class: "msg-error", role: "alert" }, [
        el("span", { text: `The evaluation couldn't load. ${err.message}` }), retry,
      ]));
    }
  }

  /* ---------- Resume after reload ---------- */

  async function resume(token = nav()) {
    if (!sessionId) return show("setup");
    const id = sessionId;
    try {
      const session = await api(`/api/sessions/${id}`);
      if (stale(token)) return;
      if (session.status === "ended") return openEvaluation(id);
      const transcript = await api(`/api/sessions/${id}/transcript`);
      if (stale(token)) return;
      transcriptEl.replaceChildren();
      for (const m of transcript) addMessage(m.role, m.content);
      $("brand-role").textContent = session.role;
      enterChat();
    } catch (err) {
      if (stale(token)) return;
      // Only forget the session if it is really gone; a network blip shouldn't lose it.
      if (err.status === 404) {
        localStorage.removeItem(STORAGE_KEY);
        sessionId = null;
        show("setup");
      } else {
        show("setup");
        setupError(`Your interview in progress couldn't be reopened. ${err.message}`);
      }
    }
  }


  /* ---------- Dashboard ---------- */

  const dateFmt = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

  function scoreCell(value) {
    value = num(value);
    if (value === null) return el("span", { class: "muted", text: "–" });
    const band = value < 5 ? "score-low" : value >= 7.5 ? "score-high" : "score-mid";
    const fill = el("div", { class: "score-fill" });
    fill.style.width = `${Math.max(0, Math.min(10, value)) * 10}%`;
    return el("span", { class: `score ${band}` }, [
      fmt(value),
      el("span", { class: "score-track", "aria-hidden": "true" }, [fill]),
    ]);
  }

  function dashError(message) {
    const box = $("dash-error");
    box.textContent = message;
    box.hidden = !message;
  }

  function attemptRow(a) {
    const view = el("a", { href: `#attempt/${a.sessionId}`, class: "btn btn-quiet btn-link", text: a.status === "ended" ? "View" : "Open" });
    if (a.status !== "ended") {
      view.addEventListener("click", (event) => {
        event.preventDefault();
        localStorage.setItem(STORAGE_KEY, a.sessionId);
        sessionId = a.sessionId;
        history.pushState(null, "", location.pathname + location.search);
        resume();
      });
    }
    const del = el("button", { type: "button", class: "btn btn-quiet", text: "Delete" });
    const actions = el("span", { class: "row-actions" }, [view, del]);
    del.addEventListener("click", () => {
      const yes = el("button", { type: "button", class: "btn btn-danger", text: "Delete" });
      const no = el("button", { type: "button", class: "btn btn-quiet", text: "Cancel" });
      actions.replaceChildren(el("span", { class: "row-confirm", text: "Delete this attempt?" }), yes, no);
      no.focus();
      no.addEventListener("click", () => actions.replaceChildren(view, del));
      yes.addEventListener("click", async () => {
        yes.disabled = true;
        try {
          await api(`/api/sessions/${a.sessionId}`, { method: "DELETE" });
          if (a.sessionId === sessionId) { localStorage.removeItem(STORAGE_KEY); sessionId = null; }
          loadDashboard();
        } catch (err) {
          dashError(`The attempt couldn't be deleted. ${err.message}`);
          actions.replaceChildren(view, del);
        }
      });
    });

    const level = a.levelExpectation ? a.levelExpectation.replace(/\s+of$/i, "") : null;
    return el("tr", {}, [
      el("td", { class: "col-who" }, [
        el("div", { class: "who-name", text: a.candidateName }),
        el("div", { class: "who-meta", text: a.role }),
        el("div", { class: "who-meta", text: `${a.experienceLevel} · ${a.workLocation}` }),
      ]),
      el("td", { class: "num col-date", text: dateFmt.format(new Date(a.startedAt)) }),
      el("td", {}, [el("span", {
        class: `status status-${a.status}`,
        text: a.status === "ended" ? (a.scored ? "Scored" : "Ended, not scored") : "In progress",
      })]),
      el("td", {}, [scoreCell(a.overall)]),
      el("td", { class: "num col-cv", text: a.cvScore || "–" }),
      el("td", { class: "col-level", text: level || "–" }),
      el("td", { class: "col-actions" }, [actions]),
    ]);
  }

  async function loadDashboard() {
    const token = nav();
    show("dashboard");
    dashError("");
    const body = $("dash-body");
    body.replaceChildren(el("p", { class: "loading", text: "Loading attempts…" }));
    try {
      const rows = await api("/api/sessions");
      if (stale(token)) return;
      const scored = rows.filter((r) => num(r.overall) !== null);
      const mean = scored.length ? scored.reduce((sum, r) => sum + num(r.overall), 0) / scored.length : null;
      $("dash-count").textContent = rows.length
        ? `${rows.length} ${rows.length === 1 ? "attempt" : "attempts"}` + (mean != null ? ` · average overall score ${fmt(Math.round(mean * 10) / 10)} / 10` : "")
        : "";
      $("dash-reset").hidden = rows.length === 0;
      if (!rows.length) {
        const start = el("a", { href: "#", class: "btn btn-primary btn-link", text: "Start an interview" });
        start.addEventListener("click", (event) => { event.preventDefault(); newInterview(); });
        body.replaceChildren(el("div", { class: "dash-empty" }, [
          el("p", { text: "No attempts yet. Each interview appears here as soon as it starts, and its scores appear when it ends." }),
          start,
        ]));
        return;
      }
      const head = ["Candidate", "Started", "Status", "Overall", "CV grade", "Level fit", ""];
      const headCls = ["col-who", "col-date", "", "", "col-cv", "col-level", ""];
      body.replaceChildren(el("div", { class: "table-wrap" }, [
        el("table", { class: "attempts" }, [
          el("thead", {}, [el("tr", {}, head.map((h, i) => el("th", { scope: "col", class: headCls[i], text: h })))]),
          el("tbody", {}, rows.map(attemptRow)),
        ]),
      ]));
    } catch (err) {
      if (stale(token)) return;
      body.replaceChildren();
      dashError(`The attempts couldn't load. ${err.message}`);
    }
  }

  $("reset-btn").addEventListener("click", () => { $("reset-btn").hidden = true; $("reset-confirm").hidden = false; $("reset-no").focus(); });
  $("reset-no").addEventListener("click", () => { $("reset-confirm").hidden = true; $("reset-btn").hidden = false; });
  $("reset-yes").addEventListener("click", async () => {
    $("reset-yes").disabled = true;
    try {
      await api("/api/sessions", { method: "DELETE" });
      localStorage.removeItem(STORAGE_KEY);
      sessionId = null;
    } catch (err) {
      dashError(`The simulation couldn't be reset. ${err.message}`);
    } finally {
      $("reset-yes").disabled = false;
      $("reset-confirm").hidden = true;
      $("reset-btn").hidden = false;
      loadDashboard();
    }
  });

  /* ---------- Routing ---------- */

  function route() {
    const hash = location.hash.replace(/^#/, "");
    if (hash === "dashboard") return loadDashboard();
    if (hash.startsWith("attempt/")) return openEvaluation(hash.slice(8), { fromDashboard: true });
    return resume();
  }

  window.addEventListener("hashchange", route);
  $("nav-new").addEventListener("click", (event) => {
    event.preventDefault();
    newInterview();
  });
  if (touchKeyboard) $("composer-hint").hidden = true;

  loadConfig().catch(() => setupError("Couldn't reach the server. Check that the backend is running, then reload."));
  route();
})();
