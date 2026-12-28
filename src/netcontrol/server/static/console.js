// The console polls. At this scale that is fine, and it means the panel
// recovers on its own if the browser sleeps or the network blips.
(function () {
  const $ = (id) => document.getElementById(id);
  let held = false;

  function report(text) {
    if ($("console-feedback").textContent !== text) $("console-feedback").textContent = text;
  }

  async function post(path, body) {
    try {
      const response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      });
      const data = await response.json();
      if (response.status === 403) report("Your sign-in has expired. Reload this page to sign in again.");
      else if (!response.ok) report(data.error || "The station could not complete that action.");
      else if (data.queued === false) report("The message queue is full. Nothing was added.");
      else report("");
    } catch (e) {
      report("The station did not respond. Nothing was changed.");
    }
    refresh();
  }

  function bind(id, path, body) {
    const element = $(id);
    if (element) element.addEventListener("click", () => post(path, body));
  }

  bind("arm", "/api/arm");
  bind("disarm", "/api/disarm");
  bind("identify", "/api/identify");
  bind("clear", "/api/clear");
  bind("net-open", "/api/net", { action: "open" });
  bind("net-close", "/api/net", { action: "close" });
  bind("net-standings", "/api/net", { action: "standings" });

  $("hold").addEventListener("click", () => {
    held = !held;
    post("/api/hold", { on: held });
  });

  $("stop").addEventListener("click", () => {
    if (confirm("Emergency stop. This unkeys now and drops everything queued.")) {
      post("/api/stop", { reason: "console" });
    }
  });

  function say() {
    const box = $("say-text");
    const text = box.value.trim();
    if (!text) return;
    box.value = "";
    post("/api/say", { text: text });
  }
  $("say").addEventListener("click", say);
  $("say-text").addEventListener("keydown", (e) => { if (e.key === "Enter") say(); });

  function caption(state) {
    if (state.keyed) return "transmitting";
    if (state.interlock.stopped) return "emergency stop latched";
    if (!state.interlock.enabled) return "transmit disabled in the station file";
    if (!state.interlock.armed) return "not armed";
    if (state.interlock.held) return "net on hold";
    return "standing by";
  }

  async function refresh() {
    let state;
    try {
      state = await (await fetch("/api/state")).json();
    } catch (e) {
      $("lamp-caption").textContent = "console lost contact with the station";
      return;
    }
    if (state.error) {
      // Leaving the last reading on screen would look like a working console.
      $("lamp").className = "lamp";
      $("lamp-caption").textContent = "signed out";
      report("Your sign-in has expired. Reload this page to sign in again.");
      return;
    }

    $("lamp").className = "lamp" + (state.keyed ? " on" : "");
    $("lamp-caption").textContent = caption(state);
    held = state.interlock.held;
    $("hold").className = "btn" + (held ? " active" : "");

    const due = state.identification.seconds_until_due;
    const clock = $("id-clock");
    if (due === null) {
      clock.textContent = "no call sign";
      clock.className = "value warn";
    } else {
      clock.textContent = Math.round(due) + " s";
      clock.className = "value" + (due <= 0 ? " bad" : due < 60 ? " warn" : "");
    }

    $("queue").textContent = state.queue_depth + (state.deferred ? " (+" + state.deferred + ")" : "");
    $("duty").textContent = state.interlock.duty_used_s + " / " + state.interlock.duty_limit_s + " s";
    $("dropped").textContent = state.dropped;

    // Built with DOM calls rather than innerHTML. Message text can contain
    // anything a participant typed, and putting that through innerHTML is a
    // stored cross site scripting hole aimed straight at the operator, who is
    // the one account that can key a transmitter.
    const list = $("traffic");
    list.replaceChildren();
    for (const r of state.recent) {
      const item = document.createElement("li");
      item.className = r.sent ? "sent" : "refused";
      const mark = r.sent ? "SENT" : "REF ";
      const why = r.sent ? r.seconds + " s" : r.refused_reason;
      item.textContent = mark + "  " + why + "  |  " + (r.text || "");
      list.appendChild(item);
    }
  }

  refresh();
  setInterval(refresh, 700);
})();
