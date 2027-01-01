document.getElementById("set-channel").addEventListener("click", async () => {
  const key = document.getElementById("channel").value;
  const out = document.getElementById("channel-result");
  let data;
  try {
    const response = await fetch("/api/admin/channel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel: key }),
    });
    data = await response.json();
  } catch {
    data = { error: "The station did not respond. The channel was not changed." };
  }
  if (data.error) {
    out.style.color = "#ff5a4a";
    out.textContent = data.error + (data.detail ? " " + data.detail : "");
  } else {
    out.style.color = "#7dd3a0";
    out.textContent = "Now on " + data.detail;
  }
});
