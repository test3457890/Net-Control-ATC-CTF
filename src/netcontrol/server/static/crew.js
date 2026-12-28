// Simulated radio playback, hints and repeats for the crew page.
(() => {
  const main = document.getElementById("workspace");
  const list = document.getElementById("radio-clips");
  const kinds = [
    ["checkin", "Check in"], ["task", "New tasking"], ["again", "Say again"], ["hint", "Hint"],
    ["solved", "Result"], ["rejected", "Result"], ["locked", "Result"], ["first", "All stations"],
    ["net-open", "Net opening"], ["net-close", "Net closing"], ["standings", "Standings"], ["atc", "ATC"],
    ["time", "Time remaining"],
  ];
  let shown = "";

  function describe(clip) {
    const kind = kinds.find(([prefix]) => clip.label === prefix || clip.label.startsWith(prefix + "-"));
    return `${kind ? kind[1] : "Net control"} \u00b7 ${new Date(clip.at).toLocaleTimeString()} \u00b7 ${Math.round(clip.seconds)} s`;
  }

  function draw(clips) {
    const signature = clips.map((clip) => clip.id).join();
    if (signature === shown) return;
    shown = signature;
    const existing = new Map([...list.children].map((item) => [item.dataset.clip, item]));
    const wanted = clips.toReversed().map((clip) => existing.get(String(clip.id)) || row(clip));
    // Move nothing that is already in place, so a message being played carries on.
    for (const item of [...list.children]) if (!wanted.includes(item)) item.remove();
    wanted.forEach((item, index) => {
      if (list.children[index] !== item) list.insertBefore(item, list.children[index] || null);
    });
  }

  function row(clip) {
    const item = document.createElement("li");
    item.dataset.clip = clip.id;
    const label = document.createElement("div");
    label.textContent = describe(clip);
    const player = document.createElement("audio");
    player.controls = true;
    player.preload = "none";
    player.src = `/audio/${clip.id}.wav`;
    player.setAttribute("aria-label", label.textContent);
    player.addEventListener("play", () => {
      for (const other of list.querySelectorAll("audio")) if (other !== player) other.pause();
    });
    item.append(label, player);
    return item;
  }

  async function refresh() {
    const notice = document.getElementById("radio-notice");
    let text;
    try {
      const response = await fetch("/api/audio");
      if (!response.ok) throw new Error();
      const data = await response.json();
      text = data.notice;
      draw(data.clips);
      // A notice already explains the silence, so do not say both.
      document.getElementById("radio-empty").hidden = data.clips.length > 0 || Boolean(text);
    } catch {
      text = "Radio connection unavailable. Reconnecting\u2026";
    }
    if (notice.textContent !== text) notice.textContent = text;
  }

  async function post(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: {"Content-Type": "application/json", "Accept": "application/json"},
      body: JSON.stringify({team: main.dataset.team, run_id: main.dataset.run, ...body}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Net control could not do that.");
    return data;
  }

  main.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-hint], [data-say-again]");
    if (!button) return;
    const feedback = button.closest("li").querySelector(".task-feedback");
    button.disabled = true;
    try {
      if (button.dataset.sayAgain) {
        await post("/say-again", {challenge: button.dataset.sayAgain});
        feedback.textContent = list ? "Net control will repeat it. Listen in Simulated radio." : "Net control will repeat it.";
        button.disabled = false;
      } else {
        const hint = await post("/hint", {challenge: button.dataset.challenge, index: Number(button.dataset.hint)});
        if (!hint.granted) throw new Error("That hint is not available. Reload the page and try again.");
        const text = document.createElement("p");
        text.className = "caption";
        text.textContent = `Hint: ${hint.text}`;
        button.replaceWith(text);
        feedback.textContent = hint.cost ? `${hint.cost} points deducted.` : "";
      }
    } catch (error) {
      button.disabled = false;
      feedback.textContent = error.message;
    }
  });

  if (list) {
    refresh();
    setInterval(refresh, 2500);
  }
})();
