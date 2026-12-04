// AgriTech Frontend Interactions: Icons, Navigation Drawers, Sticky Header, Theme Persistence, Scroll Reveal

document.addEventListener("DOMContentLoaded", () => {
  // Initialize Lucide icons when available
  if (typeof lucide !== "undefined" && typeof lucide.createIcons === "function") {
    lucide.createIcons();
  }

  // Authenticated Workspace Sidebar Drawer
  const sidebar = document.getElementById("app-sidebar");
  const menuBtn = document.getElementById("mobile-menu-btn");
  if (menuBtn && sidebar) {
    menuBtn.addEventListener("click", () => sidebar.classList.toggle("open"));
    document.addEventListener("click", (e) => {
      if (window.innerWidth <= 768 && sidebar.classList.contains("open") && !sidebar.contains(e.target) && !menuBtn.contains(e.target)) {
        sidebar.classList.remove("open");
      }
    });
  }

  // Public Mobile Drawer & Sticky Scroll Effect
  const pubToggle = document.getElementById("public-mobile-toggle");
  const pubDrawer = document.getElementById("public-mobile-drawer");
  if (pubToggle && pubDrawer) {
    pubToggle.addEventListener("click", () => pubDrawer.classList.toggle("open"));
  }

  const pubHeader = document.getElementById("public-header");
  if (pubHeader) {
    const onScroll = () => {
      if (window.scrollY > 12) pubHeader.classList.add("is-scrolled");
      else pubHeader.classList.remove("is-scrolled");
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  // Theme Switching with Backend + LocalStorage Persistence
  const themeBtn = document.getElementById("theme-toggle-btn");
  if (themeBtn) {
    themeBtn.addEventListener("click", async () => {
      const current = document.documentElement.getAttribute("data-theme") || "light";
      const next = current === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("agritech_theme", next);
      const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
      try {
        await fetch("/auth/preferences", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
          body: JSON.stringify({ theme: next }),
        });
      } catch (_) {}
    });
  }

  // Genuine Stat Count-Up & Lightweight Scroll Reveal
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!reducedMotion) {
    document.querySelectorAll("[data-countup]").forEach((el) => {
      const target = Number(el.getAttribute("data-countup"));
      if (!Number.isFinite(target) || target <= 0) return;
      let frame = 0;
      const frames = 16;
      const step = () => {
        frame += 1;
        el.textContent = String(Math.round((target * frame) / frames));
        if (frame < frames) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });

    const revealEls = document.querySelectorAll(".reveal-on-scroll");
    if (revealEls.length > 0 && "IntersectionObserver" in window) {
      const observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add("is-visible");
              observer.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.08 }
      );
      revealEls.forEach((el) => observer.observe(el));
    } else {
      revealEls.forEach((el) => el.classList.add("is-visible"));
    }
  } else {
    document.querySelectorAll(".reveal-on-scroll").forEach((el) => el.classList.add("is-visible"));
  }
});
