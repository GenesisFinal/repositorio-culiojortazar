(() => {
  const MONTH_NAMES = {
    1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril",
    5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto",
    9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre"
  };

  const CALENDAR_URL = "https://genesisfinal.github.io/calendario-efemerides/";

  let catalog = null;
  let activeAxis = "Todas";
  let searchQuery = "";
  let toastTimer = null;

  // DOM refs
  const $ = (id) => document.getElementById(id);
  const btnTheme = $("btnTheme");
  const tabBtns = document.querySelectorAll(".tab-btn");
  const panelSeries = $("panelSeries");
  const panelUpcoming = $("panelProximamente");
  const axisFilters = $("axisFilters");
  const seriesSearch = $("seriesSearch");
  const btnClearSearch = $("btnClearSearch");
  const resultsCounter = $("resultsCounter");
  const seriesGrid = $("seriesGrid");
  const upcomingGrid = $("upcomingGrid");
  const seriesModal = $("seriesModal");
  const modalBody = $("modalBody");
  const modalClose = $("modalClose");
  const btnSharePage = $("btnSharePage");
  const shareModal = $("shareModal");
  const shareModalClose = $("shareModalClose");
  const shareModalTitle = $("shareModalTitle");
  const shareUrlInput = $("shareUrlInput");
  const btnCopyShareUrl = $("btnCopyShareUrl");
  const shareXLink = $("shareXLink");
  const shareWaLink = $("shareWaLink");
  const toastEl = $("toast");

  function pad2(n) {
    return String(n).padStart(2, "0");
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function normalize(str) {
    return String(str || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();
  }

  function showToast(msg, duration = 2800) {
    toastEl.textContent = msg;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.hidden = true;
    }, duration);
  }

  // THEME (idéntico al Calendario de Efemérides)
  function initTheme() {
    let saved = null;
    try {
      saved = localStorage.getItem("repo_theme");
    } catch (_) {}
    applyTheme(saved === "dark" ? "dark" : "light");
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    btnTheme.textContent = theme === "dark" ? "☀️" : "🌙";
    btnTheme.title = theme === "dark" ? "Cambiar a modo claro (Substack)" : "Cambiar a modo oscuro (X.com)";
    try {
      localStorage.setItem("repo_theme", theme);
    } catch (_) {}
  }

  function formatDateShort(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso.length === 10 ? `${iso}T12:00:00` : iso);
      return d.toLocaleDateString("es-AR", {
        day: "2-digit",
        month: "short",
        year: "numeric"
      });
    } catch (_) {
      return String(iso).slice(0, 10);
    }
  }

  function formatReleaseDate(isoDate) {
    if (!isoDate) return "Próximamente";
    const [y, m, d] = isoDate.split("-").map(Number);
    if (!y || !m || !d) return isoDate;
    return `${d} de ${MONTH_NAMES[m].toLowerCase()} de ${y}`;
  }

  function daysUntil(isoDate) {
    if (!isoDate) return null;
    const target = new Date(`${isoDate}T00:00:00`);
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    return Math.round((target - today) / 86400000);
  }

  // SHARE
  async function shareItem({ title, text, url }) {
    const shareText = text || title;
    if (navigator.share) {
      try {
        await navigator.share({ title, text: shareText, url });
        return;
      } catch (e) {
        if (e && e.name === "AbortError") return;
      }
    }
    shareModalTitle.textContent = title || "Compartir enlace";
    shareUrlInput.value = url;
    shareXLink.href = `https://x.com/intent/tweet?text=${encodeURIComponent(`${shareText} `)}&url=${encodeURIComponent(url)}`;
    shareWaLink.href = `https://wa.me/?text=${encodeURIComponent(`${shareText} ${url}`)}`;
    shareModal.hidden = false;
  }

  function closeShareModal() {
    shareModal.hidden = true;
  }

  // TABS
  function switchTab(tabName) {
    tabBtns.forEach((btn) => {
      const isTarget = btn.dataset.tab === tabName;
      btn.classList.toggle("active", isTarget);
      btn.setAttribute("aria-selected", String(isTarget));
    });
    panelSeries.hidden = tabName !== "series";
    panelUpcoming.hidden = tabName !== "proximamente";
  }

  // SERIES FILTERS & GRID
  function renderAxisFilters() {
    const seriesList = catalog.series || [];
    const counts = { Todas: seriesList.length };
    for (const s of seriesList) {
      counts[s.eje_tematico] = (counts[s.eje_tematico] || 0) + 1;
    }
    const axes = ["Todas", ...(catalog.ejes_tematicos || [])];
    axisFilters.innerHTML = axes
      .map((ax) => {
        const active = ax === activeAxis ? "active" : "";
        return `<button type="button" class="axis-pill ${active}" data-axis="${escapeHtml(ax)}" aria-pressed="${ax === activeAxis}">
          <span>${escapeHtml(ax)}</span>
          <span class="pill-count">${counts[ax] || 0}</span>
        </button>`;
      })
      .join("");

    axisFilters.querySelectorAll(".axis-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeAxis = btn.dataset.axis;
        renderAxisFilters();
        renderSeriesGrid();
      });
    });
  }

  function renderSeriesGrid() {
    const nq = normalize(searchQuery.trim());
    const tokens = nq ? nq.split(/\s+/).filter(Boolean) : [];

    const filtered = (catalog.series || []).filter((s) => {
      if (activeAxis !== "Todas" && s.eje_tematico !== activeAxis) return false;
      if (!tokens.length) return true;
      const hay = normalize([
        s.titulo,
        s.descripcion,
        s.eje_tematico,
        s.por_que_es_interesante,
        ...(s.articulos || []).map((a) => `${a.title} ${a.subtitle || ""}`)
      ].join(" "));
      return tokens.every((t) => hay.includes(t));
    });

    const totalArts = filtered.reduce((acc, s) => acc + (s.cantidad_articulos || 0), 0);
    resultsCounter.textContent = `${filtered.length} ${filtered.length === 1 ? "serie" : "series"} · ${totalArts} ${totalArts === 1 ? "artículo" : "artículos"}`;

    if (!filtered.length) {
      seriesGrid.innerHTML = `<div class="empty-state">No se encontraron series ni artículos para «${escapeHtml(searchQuery)}».</div>`;
      return;
    }

    seriesGrid.innerHTML = filtered
      .map((s) => {
        const thumb = s.miniatura
          ? `<img class="series-thumb" src="${escapeHtml(s.miniatura)}" alt="${escapeHtml(s.titulo)}" loading="lazy" />`
          : `<div class="series-thumb-placeholder">${escapeHtml(s.titulo)}</div>`;
        const plural = s.cantidad_articulos === 1 ? "artículo" : "artículos";
        return `
          <article class="series-card" data-series-id="${escapeHtml(s.id)}" tabindex="0" role="button" aria-label="Abrir serie ${escapeHtml(s.titulo)}">
            <div class="series-thumb-wrap">
              ${thumb}
              <span class="series-count-badge">${s.cantidad_articulos} ${plural}</span>
            </div>
            <div class="series-card-body">
              <div class="series-meta-row">
                <span class="badge-axis">${escapeHtml(s.eje_tematico)}</span>
                ${s.ultima_actualizacion ? `<span class="badge-date">${escapeHtml(formatDateShort(s.ultima_actualizacion))}</span>` : ""}
              </div>
              <h3 class="series-card-title">${escapeHtml(s.titulo)}</h3>
              <p class="series-card-desc">${escapeHtml(s.descripcion)}</p>
              <div class="series-card-footer">
                <span>Ver descripción y ${s.cantidad_articulos} ${plural}</span>
                <span>→</span>
              </div>
            </div>
          </article>
        `;
      })
      .join("");

    seriesGrid.querySelectorAll(".series-card").forEach((card) => {
      const open = () => openSeriesModal(card.dataset.seriesId);
      card.addEventListener("click", open);
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
    });
  }

  function openSeriesModal(seriesId) {
    const s = (catalog.series || []).find((x) => x.id === seriesId);
    if (!s) return;

    const plural = s.cantidad_articulos === 1 ? "artículo" : "artículos";
    const heroImg = s.miniatura
      ? `<img class="modal-hero-img" src="${escapeHtml(s.miniatura)}" alt="${escapeHtml(s.titulo)}" />`
      : "";

    const articlesHtml = (s.articulos || [])
      .map(
        (a, idx) => `
        <li class="article-row">
          <a class="article-item" href="${escapeHtml(a.url)}" target="_blank" rel="noopener">
            <span class="article-num">${pad2(a.orden)}</span>
            <div class="article-info">
              <div class="article-title">${escapeHtml(a.title)}</div>
              ${a.subtitle ? `<div class="article-sub">${escapeHtml(a.subtitle)}</div>` : ""}
            </div>
            <span class="article-arrow">Leer ↗</span>
          </a>
          <button type="button" class="article-share-btn" data-art-idx="${idx}" title="Compartir este artículo" aria-label="Compartir ${escapeHtml(a.title)}">🔗</button>
        </li>
      `
      )
      .join("");

    const isSingle = s.cantidad_articulos === 1;
    const shareLabel = isSingle ? "🔗 Compartir artículo" : "🔗 Compartir serie";
    const whyLabel = isSingle ? "Por qué vale la pena leerlo" : "Por qué vale la pena leerla";
    const listLabel = isSingle
      ? "Artículo completo"
      : `Entregas de la serie en orden de lectura (${s.cantidad_articulos})`;

    modalBody.innerHTML = `
      ${heroImg}
      <div class="modal-content-pad">
        <div class="modal-meta-row">
          <span class="badge-axis">${escapeHtml(s.eje_tematico)}</span>
          <span class="tab-badge">${s.cantidad_articulos} ${plural}</span>
          <button type="button" class="btn btn-secondary btn-sm" id="btnShareSeries" style="margin-left:auto;">${shareLabel}</button>
        </div>
        <h2 class="modal-title" id="modalTitle">${escapeHtml(s.titulo)}</h2>

        <p class="modal-section-label">De qué se trata</p>
        <p class="modal-desc">${escapeHtml(s.descripcion)}</p>

        <div class="why-box">
          <p class="modal-section-label">${whyLabel}</p>
          <p>${escapeHtml(s.por_que_es_interesante)}</p>
        </div>

        <p class="modal-section-label">${listLabel}</p>
        <ul class="article-list">
          ${articlesHtml}
        </ul>
      </div>
    `;

    $("btnShareSeries").addEventListener("click", () => {
      const seriesUrl = `${location.origin}${location.pathname}#serie=${encodeURIComponent(s.id)}`;
      shareItem({
        title: s.titulo,
        text: `Serie «${s.titulo}» (${s.cantidad_articulos} ${plural}) en El Substack de Culio Jortázar`,
        url: seriesUrl
      });
    });

    modalBody.querySelectorAll(".article-share-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const art = s.articulos[Number(btn.dataset.artIdx)];
        if (!art) return;
        shareItem({
          title: art.title,
          text: `${art.title} — El Substack de Culio Jortázar`,
          url: art.url
        });
      });
    });

    seriesModal.hidden = false;
    document.body.style.overflow = "hidden";
    history.replaceState(null, "", `#serie=${encodeURIComponent(s.id)}`);
  }

  function closeSeriesModal() {
    seriesModal.hidden = true;
    document.body.style.overflow = "";
    if (location.hash.startsWith("#serie=")) {
      history.replaceState(null, "", "#series");
    }
  }

  // UPCOMING
  function renderUpcoming() {
    const list = catalog.proximamente || [];
    if (!list.length) {
      upcomingGrid.innerHTML = `
        <div class="empty-state">
          No hay estrenos pendientes anunciados por ahora. Suscribite gratis para enterarte primero cuando se programe la próxima serie.
        </div>
      `;
      return;
    }

    upcomingGrid.innerHTML = list
      .map((item) => {
        const diff = daysUntil(item.fecha_estreno);
        let countdown = "Programado";
        if (diff === 0) countdown = "Estrena hoy";
        else if (diff === 1) countdown = "Estrena mañana";
        else if (diff > 1) countdown = `Faltan ${diff} días`;
        else if (diff < 0) countdown = "Muy pronto";

        const dateLabel = item.fecha_fin
          ? `${formatReleaseDate(item.fecha_estreno)} al ${formatReleaseDate(item.fecha_fin)}`
          : formatReleaseDate(item.fecha_estreno);

        const plural = item.entregas_previstas === 1 ? "entrega" : "entregas";
        return `
          <article class="upcoming-card">
            <div class="upcoming-top-row">
              <span class="upcoming-date-badge">📅 ${escapeHtml(dateLabel)}</span>
              <span class="upcoming-countdown">${escapeHtml(countdown)}</span>
            </div>
            <div class="upcoming-meta">${escapeHtml(item.tipo)} · ${escapeHtml(item.eje_tematico)} · ${item.entregas_previstas} ${plural}</div>
            <h3 class="upcoming-title">${escapeHtml(item.titulo)}</h3>
            <p class="upcoming-desc">${escapeHtml(item.adelanto)}</p>
            <div class="upcoming-footer">
              <a class="btn btn-secondary btn-sm" href="https://culiojortazar.substack.com/subscribe" target="_blank" rel="noopener">
                ✉️ Avisarme gratis cuando salga
              </a>
            </div>
          </article>
        `;
      })
      .join("");
  }

  // DEEP LINKS & LEGACY REDIRECT
  function applyInitialHash() {
    const hash = location.hash || "";
    if (hash.startsWith("#efemeride=")) {
      const mmdd = hash.slice("#efemeride=".length);
      if (/^\d{2}-\d{2}$/.test(mmdd)) {
        window.location.replace(`${CALENDAR_URL}#fecha=${mmdd}`);
        return true;
      }
    }
    if (hash === "#efemerides") {
      window.location.replace(CALENDAR_URL);
      return true;
    }
    if (hash === "#proximamente") {
      switchTab("proximamente");
      return false;
    }
    if (hash.startsWith("#serie=")) {
      const id = decodeURIComponent(hash.slice("#serie=".length));
      switchTab("series");
      openSeriesModal(id);
      return false;
    }
    switchTab("series");
    return false;
  }

  async function init() {
    initTheme();
    btnTheme.addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      applyTheme(cur === "dark" ? "light" : "dark");
    });

    try {
      const resp = await fetch("catalog.json", { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      catalog = await resp.json();
    } catch (err) {
      seriesGrid.innerHTML = `<div class="empty-state">No se pudo cargar <code>catalog.json</code> (${escapeHtml(err.message)}).</div>`;
      return;
    }

    if (applyInitialHash()) return;

    const st = catalog.stats || {};
    $("statSeries").textContent = st.total_series ?? 0;
    $("statArticles").textContent = st.total_articulos_series ?? 0;
    $("statUpcoming").textContent = st.total_proximamente ?? 0;
    $("badgeSeriesCount").textContent = st.total_series ?? 0;
    $("badgeUpcomingCount").textContent = st.total_proximamente ?? 0;
    $("statUpdated").textContent = formatDateShort(catalog.updated_at);

    renderAxisFilters();
    renderSeriesGrid();
    renderUpcoming();

    // Events
    tabBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        switchTab(btn.dataset.tab);
        history.replaceState(null, "", `#${btn.dataset.tab}`);
      });
    });

    seriesSearch.addEventListener("input", () => {
      searchQuery = seriesSearch.value;
      btnClearSearch.hidden = !searchQuery;
      renderSeriesGrid();
    });

    btnClearSearch.addEventListener("click", () => {
      searchQuery = "";
      seriesSearch.value = "";
      btnClearSearch.hidden = true;
      renderSeriesGrid();
    });

    btnSharePage.addEventListener("click", () => {
      shareItem({
        title: "Repositorio de Artículos · El Substack de Culio Jortázar",
        text: "Explorá todas las series y artículos de El Substack de Culio Jortázar:",
        url: location.href
      });
    });

    btnCopyShareUrl.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(shareUrlInput.value);
        showToast("Enlace copiado al portapapeles.");
      } catch {
        shareUrlInput.select();
        document.execCommand("copy");
        showToast("Enlace copiado.");
      }
      closeShareModal();
    });

    shareModalClose.addEventListener("click", closeShareModal);
    shareModal.addEventListener("click", (e) => {
      if (e.target === shareModal) closeShareModal();
    });

    modalClose.addEventListener("click", closeSeriesModal);
    seriesModal.addEventListener("click", (e) => {
      if (e.target === seriesModal) closeSeriesModal();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!shareModal.hidden) closeShareModal();
        else if (!seriesModal.hidden) closeSeriesModal();
      }
    });
  }

  init();
})();
