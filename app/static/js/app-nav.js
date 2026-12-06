(() => {
  const nav = document.querySelector(".app-topnav");
  if (!nav) return;

  const links = Array.from(nav.querySelectorAll("a[data-nav]"));

  function updateActiveLink() {
    const currentPath = window.location.pathname;
    const currentHash = window.location.hash;

    links.forEach((link) => {
      const target = new URL(link.href, window.location.href);
      const isActive =
        target.pathname === currentPath &&
        (target.hash ? target.hash === currentHash : currentHash === "");
      link.classList.toggle("is-active", isActive);
      if (isActive) {
        link.setAttribute("aria-current", "page");
      } else {
        link.removeAttribute("aria-current");
      }
    });
  }

  updateActiveLink();
  window.addEventListener("hashchange", updateActiveLink);
})();
