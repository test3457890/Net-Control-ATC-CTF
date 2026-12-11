// Flight plan management, ATC panel, and the radio check.
// Everything is built with DOM calls rather than innerHTML, because plan fields
// carry competitor supplied text and the admin portal is the highest privilege
// in the system.
(function () {
  const $ = (id) => document.getElementById(id);

  function cell(row, text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    row.appendChild(td);
    return td;
  }

  async function post(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    return response.json();
  }

  async function setStatus(planId, status) {
    let reason = "";
    if (status === "rejected") {
      reason = prompt("Reason for rejecting " + planId + "?") || "";
    }
    await post("/api/flightplans/" + encodeURIComponent(planId) + "/status", {
      status: status,
      reason: reason,
    });
    refresh();
  }

  function drawPlans(plans) {
    const table = $("plans");
    if (!table) return;
    table.replaceChildren();

    const header = document.createElement("tr");
    for (const label of ["Plan", "Team", "Aircraft", "Route", "Altitude", "Status", ""]) {
      const th = document.createElement("th");
      th.textContent = label;
      header.appendChild(th);
    }
    table.appendChild(header);

    if (!plans.length) {
      const row = document.createElement("tr");
      const td = cell(row, "No flight plans filed yet.");
      td.colSpan = 7;
      table.appendChild(row);
      return;
    }

    for (const plan of plans) {
      const row = document.createElement("tr");
      cell(row, plan.plan_id);
      cell(row, plan.team || "-");
      cell(row, plan.callsign + " " + plan.aircraft_type);
      cell(row, plan.departure + " to " + plan.destination);
      cell(row, plan.cruise_altitude_ft + " ft");
      cell(row, plan.status + (plan.reject_reason ? " (" + plan.reject_reason + ")" : ""),
           "status-" + plan.status);

      const actions = document.createElement("td");
      const available = {
        pending: ["accepted", "rejected"],
        accepted: ["active", "closed"],
        active: ["closed"],
        rejected: ["pending"],
        closed: [],
      }[plan.status] || [];
      for (const next of available) {
        const button = document.createElement("button");
        button.className = "btn";
        button.textContent = next;
        button.addEventListener("click", () => setStatus(plan.plan_id, next));
        actions.appendChild(button);
      }
      row.appendChild(actions);
      table.appendChild(row);
    }
  }

  function drawAtc(state) {
    const atc = state.atc || {};
    const sim = state.simulator || {};
    const set = (id, text) => { const e = $(id); if (e) e.textContent = text; };

    set("atc-backend", atc.backend || "not running");
    set("atc-vocab", (atc.vocabulary_size || 0) + " phrases");
    set("atc-replies", atc.replies != null ? atc.replies : "--");
    const refusals = atc.refusals || {};
    const total = Object.values(refusals).reduce((a, b) => a + b, 0);
    set("atc-refusals", total ? total + " (" + Object.keys(refusals).join(", ") + ")" : "0");

    set("sim-status", (sim.adapter || "none") + " / " + (sim.status || "unknown"));
    const s = sim.state || {};
    set(
      "sim-state",
      sim.status === "connected"
        ? s.altitude_ft + " ft, " + s.heading_deg + " deg, " + s.groundspeed_kt + " kt"
        : "no data"
    );
  }

  async function refresh() {
    try {
      const state = await (await fetch("/api/atc/state")).json();
      if (state.error) return;
      drawPlans(state.plans || []);
      drawAtc(state);
    } catch (e) {
      /* the portal keeps working if one poll fails */
    }
  }

  const send = $("atc-send");
  if (send) {
    send.addEventListener("click", async () => {
      const box = $("atc-heard");
      const heard = box.value.trim();
      if (!heard) return;
      const out = $("atc-result");
      const reply = await post("/api/atc/say", { heard: heard });
      if (reply.allowed) {
        out.style.color = "#7dd3a0";
        out.textContent = "[" + reply.intent + "] " + reply.text;
        box.value = "";
      } else {
        out.style.color = "#ff8f7a";
        out.textContent = "refused (" + reply.reason + "): " + (reply.detail || "");
      }
      refresh();
    });
  }

  const radio = $("run-radiotest");
  if (radio) {
    radio.addEventListener("click", async () => {
      const list = $("radiotest");
      list.replaceChildren();
      const waiting = document.createElement("li");
      waiting.textContent = "running...";
      list.appendChild(waiting);

      const report = await (await fetch("/api/admin/radiotest")).json();
      list.replaceChildren();
      for (const check of report.checks || []) {
        const item = document.createElement("li");
        item.className = check.status === "fail" ? "refused" : "sent";
        item.textContent = check.status.toUpperCase() + "  " + check.name + ": " + check.detail;
        list.appendChild(item);
        if (check.remedy) {
          const hint = document.createElement("li");
          hint.textContent = "        " + check.remedy;
          list.appendChild(hint);
        }
      }
    });
  }

  refresh();
  setInterval(refresh, 3000);
})();
