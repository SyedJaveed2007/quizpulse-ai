// QuizPulse AI — Lightweight Interactive UI Layer
(function () {
  // 1. Theme Toggle (persistent Dark / Light mode)
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("qp-theme", theme);
    document.querySelectorAll("[data-theme-icon]").forEach(icon => {
      icon.className = theme === "dark" ? "bi bi-sun-fill text-warning" : "bi bi-moon-stars-fill";
    });
  }

  window.toggleQpTheme = function () {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(cur === "dark" ? "light" : "dark");
  };

  // Sync icons on DOM ready
  document.addEventListener("DOMContentLoaded", () => {
    const saved = localStorage.getItem("qp-theme") || "light";
    applyTheme(saved);

    // 2. Spotlight cursor-tracking glow on cards
    document.querySelectorAll(".qp-spotlight").forEach(card => {
      card.addEventListener("mousemove", e => {
        const rect = card.getBoundingClientRect();
        card.style.setProperty("--mx", `${e.clientX - rect.left}px`);
        card.style.setProperty("--my", `${e.clientY - rect.top}px`);
      });
    });

    // 3. Scroll reveal animations
    const reveals = document.querySelectorAll(".reveal");
    if (reveals.length && "IntersectionObserver" in window) {
      const obs = new IntersectionObserver(entries => {
        entries.forEach(entry => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            obs.unobserve(entry.target);
          }
        });
      }, { threshold: 0.12 });
      reveals.forEach(el => obs.observe(el));
    } else {
      reveals.forEach(el => el.classList.add("is-visible"));
    }

    // 4. Smooth KPI count-up animation
    document.querySelectorAll("[data-count-to]").forEach(el => {
      const raw = el.getAttribute("data-count-to");
      const target = parseFloat(raw);
      if (isNaN(target)) return;
      const suffix = el.getAttribute("data-count-suffix") || "";
      const decimals = raw.includes(".") ? 1 : 0;
      const duration = 700;
      const start = performance.now();
      function frame(now) {
        const p = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - p, 3);
        const val = target * eased;
        el.textContent = (decimals ? val.toFixed(1) : Math.round(val)) + suffix;
        if (p < 1) requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    });

    // 5. Command Palette (Ctrl+K) inside dashboard shell
    const cmdModalEl = document.getElementById("qpCmdModal");
    if (cmdModalEl && window.bootstrap) {
      const cmdModal = new bootstrap.Modal(cmdModalEl);
      const searchInput = document.getElementById("qpCmdInput");
      document.addEventListener("keydown", e => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
          e.preventDefault();
          cmdModal.toggle();
          setTimeout(() => searchInput?.focus(), 180);
        }
      });
      cmdModalEl.addEventListener("shown.bs.modal", () => searchInput?.focus());
      searchInput?.addEventListener("input", () => {
        const q = searchInput.value.toLowerCase().trim();
        document.querySelectorAll("#qpCmdList .qp-cmd-item").forEach(item => {
          item.classList.toggle("d-none", !item.textContent.toLowerCase().includes(q));
        });
      });
    }

    // 6. Password visibility toggle buttons
    document.querySelectorAll("[data-toggle-pw]").forEach(btn => {
      btn.addEventListener("click", () => {
        const target = document.getElementById(btn.getAttribute("data-toggle-pw"));
        if (!target) return;
        const isPw = target.type === "password";
        target.type = isPw ? "text" : "password";
        btn.innerHTML = isPw ? '<i class="bi bi-eye-slash"></i>' : '<i class="bi bi-eye"></i>';
      });
    });
  });
})();
