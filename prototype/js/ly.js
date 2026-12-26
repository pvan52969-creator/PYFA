(function () {
  // 仅在考务 ly 壳存在时初始化，避免影响培养方案 / 开课 / 排课旧壳
  const app = document.getElementById("ly-exam-app");
  if (!app) return;

  const sidebar = document.getElementById("ly-sidebar");
  const collapseBtn = document.getElementById("ly-collapse");

  /** 同步收起态与 layout-3，侧栏宽跟 DESIGN 240 / 64 */
  function setCollapsed(collapsed) {
    if (!sidebar) return;
    sidebar.classList.toggle("is-collapsed", collapsed);
    app.setAttribute("data-layout", collapsed ? "layout-3" : "layout-2");
    if (collapseBtn) collapseBtn.textContent = collapsed ? "展开" : "收起";
  }

  collapseBtn?.addEventListener("click", () => {
    setCollapsed(!sidebar?.classList.contains("is-collapsed"));
  });

  /** 视口 ≤1200 自动收为 64，>1200 自动展开为 240 */
  function syncNavBreakpoint() {
    setCollapsed(window.innerWidth <= 1200);
  }
  window.addEventListener("resize", syncNavBreakpoint);
  syncNavBreakpoint();

  const root = document.documentElement;
  const THEME_KEY = "ui-theme";
  const ALLOWED = new Set(["teal", "violet", "amber", "rose"]);
  const saved = localStorage.getItem(THEME_KEY);
  // 默认学校藏青：去掉 data-theme；只接受规范内主题 id
  if (saved && ALLOWED.has(saved)) root.setAttribute("data-theme", saved);
  else root.removeAttribute("data-theme");

  const themePop = app.querySelector(".ly-theme-pop");
  const themeTrigger = app.querySelector(".ly-theme-trigger");
  themeTrigger?.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = themePop?.hasAttribute("hidden");
    if (open) themePop.removeAttribute("hidden");
    else themePop.setAttribute("hidden", "");
    themeTrigger.setAttribute("aria-expanded", open ? "true" : "false");
  });
  app.querySelectorAll("[data-theme-set]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-theme-set");
      // azure 槽位现为学校藏青默认肤，去掉属性；其余主题只改主色变量
      if (!id || id === "azure") {
        root.removeAttribute("data-theme");
        localStorage.setItem(THEME_KEY, "azure");
      } else if (ALLOWED.has(id)) {
        root.setAttribute("data-theme", id);
        localStorage.setItem(THEME_KEY, id);
      }
      themePop?.setAttribute("hidden", "");
      themeTrigger?.setAttribute("aria-expanded", "false");
    });
  });

  function closeOnOutside(triggerSel, popSel) {
    document.addEventListener("click", (e) => {
      app.querySelectorAll(popSel).forEach((pop) => {
        const wrap = pop.parentElement;
        if (!wrap || wrap.contains(e.target)) return;
        pop.setAttribute("hidden", "");
        wrap.querySelector(triggerSel)?.setAttribute("aria-expanded", "false");
      });
    });
  }

  app.querySelectorAll(".ly-search-filter").forEach((btn) => {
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

  app.querySelectorAll(".ly-search-advanced").forEach((wrap) => {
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
})();
