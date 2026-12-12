document.querySelectorAll(".workstation-nav a").forEach(link => {
  if (new URL(link.href).pathname === location.pathname) link.setAttribute("aria-current", "page");
});
