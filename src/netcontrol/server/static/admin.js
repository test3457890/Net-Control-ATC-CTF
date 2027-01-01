// Flight plan management, ATC panel, and the radio check.
// Everything is built with DOM calls rather than innerHTML, because plan fields
// carry competitor supplied text and the admin portal is the highest privilege
// in the system.
(function () {
  const $ = (id) => document.getElementById(id);
  let plansSnapshot;
  let planSaving = false;
  let refreshing = false;
  let planRevision = 0;
  const actionLabel = { accepted: "Accept", rejected: "Reject", active: "Mark active", closed: "Close", pending: "Reopen" };

  function cell(row, text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    row.appendChild(td);
    return td;
  }

  async function read(path, options) {
    const response = await fetch(path, options);
    if (response.status === 401 || response.status === 403) throw new Error("Sign in again to continue.");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "The station could not complete that action.");
    return data;
  }

  function post(path, body) {
    return read(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
  }

  async function setStatus(planId, status) {
    if (planSaving) return;
    let reason = "";
    if (status === "rejected") {
      reason = prompt("Reason for rejecting " + planId + "?");
      if (reason === null) return;
    }
    const out = $("plan-result");
    planSaving = true;
    planRevision++;
    out.textContent = "Saving flight plan…";
    try {
      await post("/api/flightplans/" + encodeURIComponent(planId) + "/status", {status, reason});
      out.textContent = planId + " is now " + status + ".";
    } catch (error) {
      out.textContent = "Could not update " + planId + ". " + error.message;
    } finally {
      planSaving = false;
      planRevision++;
    }
    refresh();
  }

  function drawPlans(plans) {
    const table = $("plans");
    if (!table) return;
    const snapshot = JSON.stringify(plans);
    if (snapshot === plansSnapshot) return;
    plansSnapshot = snapshot;
    const focused = table.contains(document.activeElement) ? document.activeElement : null;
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
      if (focused) $("plan-region").focus();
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
      const buttons = document.createElement("div");
      buttons.className = "plan-actions";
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
        button.textContent = actionLabel[next];
        button.setAttribute("aria-label", actionLabel[next] + " " + plan.plan_id);
        button.dataset.plan = plan.plan_id;
        button.dataset.action = next;
        button.addEventListener("click", () => setStatus(plan.plan_id, next));
        buttons.appendChild(button);
      }
      actions.appendChild(buttons);
      row.appendChild(actions);
      table.appendChild(row);
    }
    if (focused) {
      const buttons = [...table.querySelectorAll("button")];
      const same = buttons.find(button => button.dataset.plan === focused.dataset.plan &&
        button.dataset.action === focused.dataset.action);
      (same || buttons.find(button => button.dataset.plan === focused.dataset.plan) || $("plan-region")).focus();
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
    const label = $("sim-label");
    if (label && label.textContent !== (sim.label || "No simulator connected")) {
      label.textContent = sim.label || "No simulator connected";
    }
    if (label) label.className = "sim-label " + (sim.source || "none") + " " + (sim.status || "");
    const s = sim.state || {};
    set(
      "sim-state",
      sim.status === "connected"
        ? (sim.source === "synthetic" ? "Synthetic: " : "") + s.altitude_ft + " ft, " + s.heading_deg + " deg, " + s.groundspeed_kt + " kt"
        : "no data"
    );
  }

  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    const revision = planRevision;
    try {
      const state = await read("/api/atc/state");
      if (!planSaving && revision === planRevision) drawPlans(state.plans || []);
      drawAtc(state);
      $("portal-connection").textContent = "";
    } catch (error) {
      $("portal-connection").textContent = "Unable to refresh flight plans and simulator status. " + error.message;
    } finally {
      refreshing = false;
    }
  }

  const send = $("atc-send");
  if (send) {
    send.addEventListener("click", async () => {
      const box = $("atc-heard");
      const heard = box.value.trim();
      if (!heard) return;
      const out = $("atc-result");
      send.disabled = true;
      try {
        const reply = await post("/api/atc/say", { heard: heard });
        out.className = "caption " + (reply.allowed ? "sent" : "refused");
        out.textContent = reply.allowed ? reply.text : (reply.detail || reply.reason);
        if (reply.allowed && box.value.trim() === heard) box.value = "";
      } catch (error) {
        out.className = "caption refused";
        out.textContent = error.message;
      } finally {
        send.disabled = false;
      }
      refresh();
    });
  }

  const radio = $("run-radiotest");
  if (radio) {
    radio.addEventListener("click", async () => {
      const list = $("radiotest");
      const status = $("radio-status");
      list.replaceChildren();
      status.textContent = "Running radio check…";
      radio.disabled = true;
      try {
        const report = await read("/api/admin/radiotest");
        status.textContent = report.passed ? "Radio check passed." : "Radio check completed. Review the findings.";
        for (const check of report.checks || []) {
          const item = document.createElement("li");
          item.className = check.status === "fail" ? "refused" : "sent";
          item.textContent = check.status.toUpperCase() + "  " + check.name + ": " + check.detail;
          list.appendChild(item);
          if (check.remedy) {
            const hint = document.createElement("li");
            hint.textContent = check.remedy;
            list.appendChild(hint);
          }
        }
      } catch (error) {
        status.textContent = "Radio check failed. " + error.message;
      } finally {
        radio.disabled = false;
      }
    });
  }

  const practiceReset = $("practice-reset");
  if (practiceReset) {
    practiceReset.addEventListener("click", async () => {
      const password = $("practice-admin-password");
      const out = $("practice-feedback");
      if (!password.value) {
        out.textContent = "Enter the Administrator password to reset the scores.";
        password.focus();
        return;
      }
      practiceReset.disabled = true;
      try {
        // Not read(): a 403 here means a wrong password, not a lost session.
        const response = await fetch("/api/scenario", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "reset", admin_password: password.value }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "The scores were not reset.");
        out.textContent = "Scores reset. Every crew starts at zero. Ask crews to reload their page and check in.";
      } catch (error) {
        out.textContent = error.message;
      } finally {
        password.value = "";
        practiceReset.disabled = false;
      }
    });
  }

  refresh();
  setInterval(refresh, 3000);
})();
