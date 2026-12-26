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

    // 7. Interactive Landing Page Adaptive Mini-Demo
    initLandingPlayground();
  });

  function initLandingPlayground() {
    const box = document.getElementById("qpDemoBox");
    if (!box) return;

    const QUESTIONS = [
      {
        diff: "medium",
        topic: "Python Types",
        text: "What does `type(5 / 2)` return in Python 3?",
        options: ["int", "float", "double", "str"],
        answer: 1,
        note: "Single-slash division `/` always produces a float in Python 3 (use `//` for floor division)."
      },
      {
        diff: "hard",
        topic: "Functions & Scope",
        text: "Why should mutable defaults like `def f(x=[]):` be avoided?",
        options: ["It causes a SyntaxError", "The same list instance is reused across calls", "It disables recursion", "It converts x to a tuple"],
        answer: 1,
        note: "Default arguments are evaluated once when the function is defined, not on every call."
      },
      {
        diff: "easy",
        topic: "SQL Basics",
        text: "Which SQL clause filters grouped aggregate results?",
        options: ["WHERE", "HAVING", "ORDER BY", "DISTINCT"],
        answer: 1,
        note: "`WHERE` filters rows before grouping; `HAVING` filters groups after `GROUP BY`."
      }
    ];

    let idx = 0;
    let conf = "medium";
    let streak = 0;
    let difficulty = "Medium";
    let stats = { cc: 0, cu: 0, ic: 0, iu: 0 };

    function render() {
      const q = QUESTIONS[idx % QUESTIONS.length];
      const badgeCls = difficulty === "Hard" ? "badge-soft-danger" : difficulty === "Easy" ? "badge-soft-success" : "badge-soft-warning";
      box.innerHTML = `
        <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3">
          <div class="d-flex align-items-center gap-2">
            <span class="badge badge-soft-indigo"><i class="bi bi-cpu me-1"></i>${q.topic}</span>
            <span class="badge ${badgeCls}">Adaptive Tier: ${difficulty}</span>
          </div>
          <span class="small text-muted fw-semibold">Preview Q${(idx % QUESTIONS.length) + 1} / ${QUESTIONS.length}</span>
        </div>
        <h5 class="fw-bold mb-3">${q.text}</h5>
        <div class="p-3 rounded-3 bg-light border mb-3">
          <div class="small fw-semibold text-muted mb-2">1. Choose your confidence first:</div>
          <div class="d-flex flex-wrap gap-2">
            ${["low", "medium", "high"].map(lvl => `
              <button type="button" class="qp-conf-chip ${conf === lvl ? "active-" + lvl : ""}" data-demo-conf="${lvl}">
                ${lvl === "low" ? "Low Confidence" : lvl === "medium" ? "Medium Confidence" : "High Confidence"}
              </button>
            `).join("")}
          </div>
        </div>
        <div class="small fw-semibold text-muted mb-2">2. Pick an answer:</div>
        <div id="demoOpts">
          ${q.options.map((opt, i) => `
            <button type="button" class="qp-option-btn" data-demo-opt="${i}">
              <span class="badge bg-light text-dark border">${String.fromCharCode(65 + i)}</span>
              <span>${opt}</span>
            </button>
          `).join("")}
        </div>
        <div id="demoFeedback" class="mt-3"></div>
      `;

      box.querySelectorAll("[data-demo-conf]").forEach(btn => {
        btn.addEventListener("click", () => { conf = btn.dataset.demoConf; render(); });
      });

      box.querySelectorAll("[data-demo-opt]").forEach(btn => {
        btn.addEventListener("click", () => {
          const picked = parseInt(btn.dataset.demoOpt, 10);
          const correct = picked === q.answer;
          box.querySelectorAll("[data-demo-opt]").forEach(b => b.disabled = true);
          btn.classList.add("selected");

          if (correct) {
            streak = Math.max(1, streak + 1);
            if (streak >= 1 && difficulty === "Medium") difficulty = "Hard";
            else if (difficulty === "Easy") difficulty = "Medium";
            if (conf === "high") stats.cc++; else stats.cu++;
          } else {
            streak = 0;
            if (difficulty === "Hard") difficulty = "Medium";
            else if (difficulty === "Medium") difficulty = "Easy";
            if (conf === "high") stats.ic++; else stats.iu++;
          }

          const quad = correct
            ? (conf === "high" ? "Correct & Confident (Mastered)" : "Correct & Uncertain (Needs Boost)")
            : (conf === "high" ? "Wrong & Confident (Blind Spot!)" : "Wrong & Uncertain (Good Awareness)");

          document.getElementById("demoCC").textContent = stats.cc;
          document.getElementById("demoCU").textContent = stats.cu;
          document.getElementById("demoIC").textContent = stats.ic;
          document.getElementById("demoIU").textContent = stats.iu;
          document.getElementById("demoTier").textContent = difficulty;

          document.getElementById("demoFeedback").innerHTML = `
            <div class="alert ${correct ? "alert-success" : "alert-danger"} border-0 rounded-3 small mb-0">
              <div class="d-flex flex-wrap justify-content-between align-items-center gap-2">
                <div>
                  <strong>${correct ? "Spot on!" : "Not quite."}</strong> — Quadrant: <strong>${quad}</strong>
                  <div class="mt-1">${q.note}</div>
                </div>
                <button type="button" class="btn btn-sm btn-primary" id="demoNextBtn">Try Next <i class="bi bi-arrow-right ms-1"></i></button>
              </div>
            </div>
          `;
          document.getElementById("demoNextBtn").addEventListener("click", () => { idx++; conf = "medium"; render(); });
        });
      });
    }

    render();
  }
})();
