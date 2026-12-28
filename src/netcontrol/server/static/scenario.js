(() => {
  const get = (id) => document.getElementById(id);
  const controls = get("scenario-controls");
  const display = get("scenario-display");
  const history = get("scenario-history");
  const status = get("scenario-state");
  if (!history || !status) return;

  const buttons = [...(controls?.querySelectorAll("[data-scenario-action]") || [])];
  const states = {
    ready: ["start"],
    running: ["pause", "stop"],
    paused: ["resume", "stop"],
    complete: ["stop", "reset"],
    stopped: ["reset"],
  };
  let previousCues = "";
  let previousCards = "";
  let latestBoard = 0;
  let commandPending = false;

  function showScenario(run) {
    const words = {
      ready: controls ? "ready. Select Start when the crew is in position" : "ready. Waiting for the instructor to start",
      complete: "complete. All cues released, answers still accepted",
      stopped: "stopped. Scoring has ended",
      disabled: "not in use",
    };
    status.textContent = [
      words[run.status] || run.status, `${run.elapsed}s`,
      `cue ${run.cues.length} of ${run.total_cues}`, run.waiting, run.telemetry,
    ].filter(Boolean).join(" · ");
    for (const button of buttons) {
      button.disabled = commandPending || !states[run.status]?.includes(button.dataset.scenarioAction);
    }
    if (controls) get("scenario-source").disabled = commandPending || run.status !== "ready";
    const reset = get("scenario-reset-confirm");
    if (reset) {
      reset.hidden = !["complete", "stopped"].includes(run.status);
      if (reset.hidden) get("scenario-admin-password").value = "";
    }
    const signature = JSON.stringify([run.run_id, run.cues]);
    if (signature !== previousCues) {
      previousCues = signature;
      history.replaceChildren(...run.cues.map((cue) => {
        const item = document.createElement("li");
        item.textContent = `${cue.title}. ${cue.message}`;
        return item;
      }));
      const signal = get("scenario-signal");
      if (signal) {
        const text = run.cues.at(-1)?.signal || "";
        signal.hidden = !text;
        signal.textContent = text;
      }
    }
  }

  function showBoard(data) {
    const run = data.scenario;
    showScenario(run);
    const runId = get("scenario-run-id");
    if (!runId) return;
    if (runId.value !== run.run_id) {
      runId.value = run.run_id;
      get("answer").value = "";
    }
    const cards = data.board.filter((card) => card.available && !card.solved);
    get("file-message").disabled = !cards.length || !["running", "complete"].includes(run.status);
    const progress = data.progress;
    if (progress && get("progress-text")) {
      get("progress-text").textContent =
        `${progress.solved} of ${progress.tasks} tasks complete · ${progress.score} of ${progress.possible} points`;
      get("progress-bar").value = progress.solved;
    }
    const signature = JSON.stringify(cards);
    if (signature === previousCards) return;
    previousCards = signature;
    const selector = get("challenge");
    const selected = selector.value;
    selector.replaceChildren(...cards.map((card) => new Option(`${card.title} (${card.points} points)`, card.id)));
    if (cards.some((card) => card.id === selected)) selector.value = selected;
    const tasking = get("scenario-tasking");
    if (tasking) {
      tasking.replaceChildren(...cards.map((card) => {
        const item = document.createElement("li");
        const title = document.createElement("strong");
        title.textContent = card.title;
        const prompt = document.createElement("div");
        prompt.textContent = card.prompt;
        item.append(title, prompt);
        return item;
      }));
    }
  }

  async function refresh() {
    const request = ++latestBoard;
    try {
      const endpoint = display ? `/api/board?team=${encodeURIComponent(display.dataset.team)}` : "/api/scenario";
      const response = await fetch(endpoint);
      if (!response.ok) throw new Error("Unable to read exercise state.");
      const data = await response.json();
      if (request !== latestBoard || commandPending) return;
      if (display) showBoard(data);
      else showScenario(data);
    } catch {
      status.textContent = "Exercise connection unavailable. Reconnecting…";
      if (get("file-message")) get("file-message").disabled = true;
    }
  }

  controls?.addEventListener("click", async (event) => {
    const action = event.target.dataset.scenarioAction;
    if (!action || commandPending) return;
    const password = get("scenario-admin-password");
    const feedback = get("scenario-feedback");
    if (action === "reset" && !password.value) {
      feedback.textContent = "Enter the Administrator password to reset the rehearsal.";
      password.focus();
      return;
    }
    const payload = {action, source: get("scenario-source").value};
    if (action === "reset") {
      payload.admin_password = password.value;
      password.value = "";
    }
    commandPending = true;
    for (const button of buttons) button.disabled = true;
    feedback.textContent = "";
    try {
      const response = await fetch("/api/scenario", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Exercise action failed.");
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      commandPending = false;
      await refresh();
    }
  });

  refresh();
  setInterval(refresh, 1500);
})();
