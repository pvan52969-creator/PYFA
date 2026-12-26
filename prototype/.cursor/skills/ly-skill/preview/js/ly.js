(function () {
  const sidebar = document.getElementById("ly-sidebar");
  const app = document.querySelector(".ly-app");
  document.getElementById("ly-collapse")?.addEventListener("click", () => {
    sidebar?.classList.toggle("is-collapsed");
    if (!app) return;
    if (sidebar?.classList.contains("is-collapsed")) {
      app.setAttribute("data-layout", "layout-3");
    } else {
      app.setAttribute("data-layout", "layout-2");
    }
  });

  const root = document.documentElement;
  // 换用新 key，避免旧 ui-theme=teal/azure 把藏青盖掉
  try { localStorage.removeItem("ui-theme"); } catch (e) { /* ignore */ }
  const THEME_KEY = "ly-ui-theme";
  const saved = localStorage.getItem(THEME_KEY);
  if (saved && saved !== "navy") root.setAttribute("data-theme", saved);
  else root.removeAttribute("data-theme");

  const themePop = document.querySelector(".ly-theme-pop");
  const themeTrigger = document.querySelector(".ly-theme-trigger");
  themeTrigger?.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = themePop?.hasAttribute("hidden");
    if (open) themePop.removeAttribute("hidden");
    else themePop.setAttribute("hidden", "");
    themeTrigger.setAttribute("aria-expanded", open ? "true" : "false");
  });
  document.querySelectorAll("[data-theme-set]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-theme-set");
      // navy = 默认藏青，去掉属性；其余主题挂 data-theme
      if (!id || id === "navy") {
        root.removeAttribute("data-theme");
        localStorage.setItem(THEME_KEY, "navy");
      } else {
        root.setAttribute("data-theme", id);
        localStorage.setItem(THEME_KEY, id);
      }
      themePop?.setAttribute("hidden", "");
      themeTrigger?.setAttribute("aria-expanded", "false");
    });
  });

  function closeOnOutside(triggerSel, popSel) {
    document.addEventListener("click", (e) => {
      document.querySelectorAll(popSel).forEach((pop) => {
        const wrap = pop.parentElement;
        if (!wrap || wrap.contains(e.target)) return;
        pop.setAttribute("hidden", "");
        wrap.querySelector(triggerSel)?.setAttribute("aria-expanded", "false");
      });
    });
  }

  document.querySelectorAll(".ly-search-filter").forEach((btn) => {
    const pop = btn.parentElement?.querySelector(".ly-search-scope-pop");
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = pop?.hasAttribute("hidden");
      if (open) pop.removeAttribute("hidden");
      else pop.setAttribute("hidden", "");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
    pop?.querySelectorAll(".ly-search-scope-opt").forEach((opt) => {
      opt.addEventListener("click", () => {
        pop.querySelectorAll(".ly-search-scope-opt").forEach((n) => n.classList.remove("is-current"));
        opt.classList.add("is-current");
        const label = btn.querySelector(".ly-search-filter-label");
        if (label) label.textContent = opt.textContent.trim();
        pop.setAttribute("hidden", "");
        btn.setAttribute("aria-expanded", "false");
      });
    });
  });
  closeOnOutside(".ly-search-filter", ".ly-search-scope-pop");

  document.querySelectorAll(".ly-search-advanced").forEach((wrap) => {
    const trigger = wrap.querySelector(".ly-search-advanced-trigger");
    const pop = wrap.querySelector(".ly-search-pop");
    trigger?.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = pop?.hasAttribute("hidden");
      if (open) pop.removeAttribute("hidden");
      else pop.setAttribute("hidden", "");
    });
    wrap.querySelectorAll(".ly-search-pop-close").forEach((btn) => {
      btn.addEventListener("click", () => pop?.setAttribute("hidden", ""));
    });
  });
  closeOnOutside(".ly-search-advanced-trigger", ".ly-search-pop");

  document.querySelectorAll(".ly-th-sort").forEach((btn) => {
    btn.addEventListener("click", () => {
      const row = btn.closest("tr");
      row?.querySelectorAll(".ly-th-sort").forEach((other) => {
        if (other !== btn) other.setAttribute("data-sort", "none");
      });
      const cur = btn.getAttribute("data-sort") || "none";
      const next = cur === "none" ? "asc" : cur === "asc" ? "desc" : "none";
      btn.setAttribute("data-sort", next);
    });
  });
  document.querySelectorAll(".ly-th-filter").forEach((btn) => {
    const cell = btn.parentElement;
    const pop = cell?.querySelector(".ly-th-pop");
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = pop?.hasAttribute("hidden");
      if (open) pop.removeAttribute("hidden");
      else pop.setAttribute("hidden", "");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
    pop?.querySelectorAll(".ly-th-pop-opt").forEach((opt) => {
      opt.addEventListener("click", () => {
        pop.querySelectorAll(".ly-th-pop-opt").forEach((n) => n.classList.remove("is-current"));
        opt.classList.add("is-current");
        pop.setAttribute("hidden", "");
        btn.setAttribute("aria-expanded", "false");
      });
    });
  });
  closeOnOutside(".ly-th-filter", ".ly-th-pop");

  document.querySelectorAll(".ly-steps").forEach((steps) => {
    const body = steps.parentElement;
    const all = [...steps.querySelectorAll(".ly-step")];
    const panels = [...(body?.querySelectorAll(".ly-step-panel") || [])];
    function showStep(index) {
      const i = Math.max(0, Math.min(index, all.length - 1));
      all.forEach((s, n) => {
        s.classList.toggle("is-current", n === i);
        s.classList.toggle("is-done", n < i);
        const mark = s.querySelector(".ly-step-index");
        if (mark) mark.textContent = n < i ? "✓" : String(n + 1);
      });
      panels.forEach((p, n) => {
        if (n === i) p.removeAttribute("hidden");
        else p.setAttribute("hidden", "");
      });
    }
    // 供「前往修改」等跳步按钮复用：步骤序号从 0 起（1=师资安排）
    steps._lyShowStep = showStep;
    const start = Math.max(0, all.findIndex((s) => s.classList.contains("is-current")));
    showStep(start < 0 ? 0 : start);
    steps.addEventListener("click", (e) => {
      const step = e.target.closest(".ly-step");
      if (!step) return;
      showStep(all.indexOf(step));
    });
  });

  // 主表「展开安排」：切换下一行 ly-table-detail-row 显隐
  document.querySelectorAll(".ly-row-expand").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tr = btn.closest("tr");
      const detail = tr?.nextElementSibling;
      if (!detail || !detail.classList.contains("ly-table-detail-row")) return;
      const open = detail.hasAttribute("hidden");
      if (open) detail.removeAttribute("hidden");
      else detail.setAttribute("hidden", "");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      btn.setAttribute("aria-label", open ? "收起安排" : "展开安排");
    });
  });

  // 「前往修改」：切到师资安排步骤（data-goto-step 为 0-based 索引）
  document.addEventListener("click", (e) => {
    const go = e.target.closest("[data-goto-step]");
    if (!go) return;
    const idx = Number(go.getAttribute("data-goto-step"));
    if (Number.isNaN(idx)) return;
    const steps = document.querySelector(".ly-steps");
    if (steps && typeof steps._lyShowStep === "function") steps._lyShowStep(idx);
  });

  // 树：caret 只展开；点行单选并展开下级（MIGRATE §10.4）
  document.querySelectorAll(".ly-tree").forEach((tree) => {
    tree.addEventListener("click", (e) => {
      if (e.target.closest(".ly-tree-more")) {
        e.preventDefault();
        return;
      }
      const caret = e.target.closest("[data-tree-toggle], .ly-tree-caret");
      if (caret) {
        const node = caret.closest(".ly-tree-node");
        if (node) {
          e.preventDefault();
          node.classList.toggle("is-open");
        }
        return;
      }
      const item = e.target.closest(".ly-tree-item");
      if (!item || !tree.contains(item)) return;
      tree.querySelectorAll(".ly-tree-item").forEach((n) => n.classList.remove("is-current"));
      item.classList.add("is-current");
      const node = item.closest(".ly-tree-node");
      if (node && tree.contains(node) && node.querySelector(":scope > .ly-tree-item") === item) {
        node.classList.add("is-open");
        node.querySelectorAll(".ly-tree-node").forEach((n) => n.classList.add("is-open"));
      }
    });
  });

  document.querySelectorAll(".ly-card-tabs").forEach((bar) => {
    bar.addEventListener("click", (e) => {
      const item = e.target.closest(".ly-card-tab");
      if (!item) return;
      bar.querySelectorAll(".ly-card-tab").forEach((n) => n.classList.remove("is-current"));
      item.classList.add("is-current");
    });
  });
})();
