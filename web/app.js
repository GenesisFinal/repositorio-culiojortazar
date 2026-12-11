(() => {
  const MONTH_NAMES = {
    1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril",
    5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto",
    9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre"
  };

  const MONTH_SHORT = {
    1: "Ene", 2: "Feb", 3: "Mar", 4: "Abr",
    5: "May", 6: "Jun", 7: "Jul", 8: "Ago",
    9: "Sep", 10: "Oct", 11: "Nov", 12: "Dic"
  };

  const DAYS_IN_MONTH = {
    1: 31, 2: 29, 3: 31, 4: 30, 5: 31, 6: 30,
    7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31
  };

  const EDITORIAL_ORDER = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3];

  let catalog = null;
  let currentMonth = 4;
  let currentDay = 1;
  let activeAxis = "Todas";
  let searchQuery = "";

  // DOM refs
  const tabBtns = document.querySelectorAll(".tab-btn");
  const panelEfem = document.getElementById("panelEfemerides");
  const panelSeries = document.getElementById("panelSeries");
  const panelUpcoming = document.getElementById("panelProximamente");
  const selectMonth = document.getElementById("selectMonth");
  const selectDay = document.getElementById("selectDay");
  const btnToday = document.getElementById("btnToday");
  const btnRandom = document.getElementById("btnRandom");
  const efemResult = document.getElementById("efemResult");
  const monthPills = document.getElementById("monthPills");
  const daysGrid = document.getElementById("daysGrid");
  const axisFilters = document.getElementById("axisFilters");
  const seriesSearch = document.getElementById("seriesSearch");
  const seriesGrid = document.getElementById("seriesGrid");
  const upcomingGrid = document.getElementById("upcomingGrid");
  const seriesModal = document.getElementById("seriesModal");
  const modalBody = document.getElementById("modalBody");
  const modalClose = document.getElementById("modalClose");
  const btnSharePage = document.getElementById("btnSharePage");
  const btnBookmarkPage = document.getElementById("btnBookmarkPage");
  const shareModal = document.getElementById("shareModal");
  const shareModalClose = document.getElementById("shareModalClose");
  const shareModalTitle = document.getElementById("shareModalTitle");
  const shareUrlInput = document.getElementById("shareUrlInput");
  const btnCopyShareUrl = document.getElementById("btnCopyShareUrl");
  const shareXLink = document.getElementById("shareXLink");
  const shareWaLink = document.getElementById("shareWaLink");
  const toastEl = document.getElementById("toast");
  let toastTimer = null;

  function showToast(msg, duration = 3400) {
    toastEl.textContent = msg;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.hidden = true;
    }, duration);
  }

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
    const encodedUrl = encodeURIComponent(url);
    const encodedText = encodeURIComponent(`${shareText} `);
    shareXLink.href = `https://x.com/intent/tweet?text=${encodedText}&url=${encodedUrl}`;
    shareWaLink.href = `https://wa.me/?text=${encodeURIComponent(`${shareText} ${url}`)}`;
    shareModal.hidden = false;
  }

  function closeShareModal() {
    shareModal.hidden = true;
  }

  function handleBookmark() {
    const ua = navigator.userAgent || "";
    const isMobile = /Android|iPhone|iPad|iPod/i.test(ua);
    const isMac = /Mac|iPhone|iPad/i.test(navigator.platform || ua);
    if (isMobile) {
      showToast("Tocá el menú de tu navegador → «Agregar a favoritos» o «Agregar a pantalla de inicio».", 4800);
    } else if (isMac) {
      showToast("Presioná ⌘ + D para guardar este repositorio en tus favoritos.", 4200);
    } else {
      showToast("Presioná Ctrl + D para guardar este repositorio en tus favoritos.", 4200);
    }
  }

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

  function formatUpdatedDate(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      return d.toLocaleDateString("es-AR", {
        day: "2-digit",
        month: "short",
        year: "numeric"
      });
    } catch {
      return iso.slice(0, 10);
    }
  }

  function switchTab(tabName) {
    tabBtns.forEach((btn) => {
      const isTarget = btn.dataset.tab === tabName;
      btn.classList.toggle("active", isTarget);
      btn.setAttribute("aria-selected", String(isTarget));
    });
    panelEfem.hidden = tabName !== "efemerides";
    panelSeries.hidden = tabName !== "series";
    panelUpcoming.hidden = tabName !== "proximamente";
  }

  // ---- EFEMÉRIDES ----
  function populateMonthSelect() {
    selectMonth.innerHTML = EDITORIAL_ORDER.map(
      (m) => `<option value="${m}">${MONTH_NAMES[m]}</option>`
    ).join("");
  }

  function populateDaySelect(month) {
    const maxDay = DAYS_IN_MONTH[month];
    if (currentDay > maxDay) currentDay = maxDay;
    let html = "";
    for (let d = 1; d <= maxDay; d++) {
      const key = `${pad2(month)}-${pad2(d)}`;
      const hasEntry = catalog && catalog.efemerides && catalog.efemerides[key];
      const mark = hasEntry ? "" : " (próximamente)";
      html += `<option value="${d}">${d}${mark}</option>`;
    }
    selectDay.innerHTML = html;
    selectDay.value = String(currentDay);
  }

  function renderMonthPills() {
    monthPills.innerHTML = EDITORIAL_ORDER.map((m) => {
      let count = 0;
      const maxD = DAYS_IN_MONTH[m];
      for (let d = 1; d <= maxD; d++) {
        if (catalog.efemerides[`${pad2(m)}-${pad2(d)}`]) count++;
      }
      const active = m === currentMonth ? "active" : "";
      return `<button type="button" class="month-pill ${active}" data-month="${m}">
        ${MONTH_SHORT[m]}<span class="m-count">${count}</span>
      </button>`;
    }).join("");

    monthPills.querySelectorAll(".month-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectDate(Number(btn.dataset.month), 1);
      });
    });
  }

  function renderDaysGrid() {
    const maxD = DAYS_IN_MONTH[currentMonth];
    let html = "";
    for (let d = 1; d <= maxD; d++) {
      const key = `${pad2(currentMonth)}-${pad2(d)}`;
      const available = Boolean(catalog.efemerides[key]);
      const selected = d === currentDay ? "selected" : "";
      const cls = available ? "available" : "unavailable";
      html += `<button type="button" class="day-btn ${cls} ${selected}" data-day="${d}" title="${d} de ${MONTH_NAMES[currentMonth]}">${d}</button>`;
    }
    daysGrid.innerHTML = html;
    daysGrid.querySelectorAll(".day-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectDate(currentMonth, Number(btn.dataset.day));
      });
    });
  }

  function shiftDate(delta) {
    // Construye secuencia ordenada 1-Abr -> 31-Mar (366 días con 29-Feb si existe)
    const seq = [];
    for (const m of EDITORIAL_ORDER) {
      const maxD = m === 2 && !catalog.efemerides["02-29"] ? 28 : DAYS_IN_MONTH[m];
      for (let d = 1; d <= maxD; d++) seq.push([m, d]);
    }
    const idx = seq.findIndex(([m, d]) => m === currentMonth && d === currentDay);
    if (idx === -1) return;
    const nextIdx = (idx + delta + seq.length) % seq.length;
    selectDate(seq[nextIdx][0], seq[nextIdx][1]);
  }

  function renderEfemResult() {
    const key = `${pad2(currentMonth)}-${pad2(currentDay)}`;
    const entry = catalog.efemerides[key];

    if (!entry) {
      efemResult.innerHTML = `
        <div class="efem-missing">
          <span class="efem-date-tag">${currentDay} de ${MONTH_NAMES[currentMonth]}</span>
          <h3>Todavía no se publicó la efeméride de esta fecha</h3>
          <p class="muted">El ciclo anual va del 1 de abril al 31 de marzo y se actualiza automáticamente a medida que salen las entregas en Substack.</p>
          <div style="margin-top: 14px; display: flex; justify-content: center; gap: 10px; flex-wrap: wrap;">
            <button type="button" class="btn btn-primary" id="btnJumpLatest">Ir a la última publicada</button>
            <button type="button" class="btn btn-secondary" id="btnJumpPrev">← Día anterior</button>
            <button type="button" class="btn btn-secondary" id="btnJumpNext">Día siguiente →</button>
          </div>
        </div>
      `;
      document.getElementById("btnJumpLatest").addEventListener("click", jumpToLatestEfem);
      document.getElementById("btnJumpPrev").addEventListener("click", () => shiftDate(-1));
      document.getElementById("btnJumpNext").addEventListener("click", () => shiftDate(1));
      return;
    }

    const imgHtml = entry.cover_image
      ? `<img class="efem-cover" src="${escapeHtml(entry.cover_image)}" alt="${escapeHtml(entry.title)}" loading="lazy" />`
      : `<div class="efem-cover-placeholder">${currentDay} ${MONTH_SHORT[currentMonth]}</div>`;

    efemResult.innerHTML = `
      <div class="efem-result-inner">
        ${imgHtml}
        <div>
          <span class="efem-date-tag">${currentDay} de ${MONTH_NAMES[currentMonth]}</span>
          <h3 class="efem-result-title">${escapeHtml(entry.title)}</h3>
          <p class="efem-result-sub">${escapeHtml(entry.subtitle || "Repaso histórico, cultural, científico y deportivo del día en El Substack de Culio Jortázar.")}</p>
          <div class="efem-result-actions">
            <a class="btn btn-primary" href="${escapeHtml(entry.url)}" target="_blank" rel="noopener">
              Leer efemérides en Substack ↗
            </a>
            <button type="button" class="btn btn-secondary" id="btnShareEfem" title="Compartir esta efeméride">
              🔗 Compartir
            </button>
            <div class="efem-nav-arrows">
              <button type="button" class="btn btn-outline" id="btnPrevDay" title="Día anterior">← Anterior</button>
              <button type="button" class="btn btn-outline" id="btnNextDay" title="Día siguiente">Siguiente →</button>
            </div>
          </div>
        </div>
      </div>
    `;

    document.getElementById("btnShareEfem").addEventListener("click", () => {
      shareItem({
        title: entry.title,
        text: `${entry.title} — El Substack de Culio Jortázar`,
        url: entry.url
      });
    });
    document.getElementById("btnPrevDay").addEventListener("click", () => shiftDate(-1));
    document.getElementById("btnNextDay").addEventListener("click", () => shiftDate(1));
  }

  function selectDate(month, day, updateHash = false) {
    currentMonth = month;
    currentDay = Math.min(day, DAYS_IN_MONTH[month]);
    selectMonth.value = String(currentMonth);
    populateDaySelect(currentMonth);
    renderMonthPills();
    renderDaysGrid();
    renderEfemResult();
    if (updateHash) {
      history.replaceState(null, "", `#efemeride=${pad2(currentMonth)}-${pad2(currentDay)}`);
    }
  }

  function jumpToLatestEfem() {
    const entries = Object.values(catalog.efemerides);
    if (!entries.length) return;
    entries.sort((a, b) => (b.post_date || "").localeCompare(a.post_date || ""));
    selectDate(entries[0].month, entries[0].day);
  }

  function jumpToToday() {
    const now = new Date();
    const m = now.getMonth() + 1;
    const d = now.getDate();
    const key = `${pad2(m)}-${pad2(d)}`;
    if (catalog.efemerides[key]) {
      selectDate(m, d, true);
    } else {
      selectDate(m, d, true);
    }
  }

  function jumpToRandom() {
    const entries = Object.values(catalog.efemerides);
    if (!entries.length) return;
    const pick = entries[Math.floor(Math.random() * entries.length)];
    selectDate(pick.month, pick.day, true);
  }

  // ---- SERIES ----
  function renderAxisFilters() {
    const axes = ["Todas", ...(catalog.ejes_tematicos || [])];
    axisFilters.innerHTML = axes
      .map((ax) => {
        const active = ax === activeAxis ? "active" : "";
        return `<button type="button" class="axis-pill ${active}" data-axis="${escapeHtml(ax)}">${escapeHtml(ax)}</button>`;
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
    const q = searchQuery.trim().toLowerCase();
    const filtered = catalog.series.filter((s) => {
      if (activeAxis !== "Todas" && s.eje_tematico !== activeAxis) return false;
      if (!q) return true;
      const inSeries =
        s.titulo.toLowerCase().includes(q) ||
        s.descripcion.toLowerCase().includes(q) ||
        s.eje_tematico.toLowerCase().includes(q) ||
        s.por_que_es_interesante.toLowerCase().includes(q);
      if (inSeries) return true;
      return s.articulos.some(
        (a) =>
          a.title.toLowerCase().includes(q) ||
          (a.subtitle || "").toLowerCase().includes(q)
      );
    });

    if (!filtered.length) {
      seriesGrid.innerHTML = `<div class="empty-state">No se encontraron series ni artículos para «${escapeHtml(searchQuery)}».</div>`;
      return;
    }

    seriesGrid.innerHTML = filtered
      .map((s) => {
        const thumb = s.miniatura
          ? `<img class="series-thumb" src="${escapeHtml(s.miniatura)}" alt="${escapeHtml(s.titulo)}" loading="lazy" />`
          : `<div class="efem-cover-placeholder" style="height:100%;border-radius:0;">${escapeHtml(s.titulo.slice(0, 20))}</div>`;
        const plural = s.cantidad_articulos === 1 ? "artículo" : "artículos";
        return `
          <article class="series-card" data-series-id="${escapeHtml(s.id)}" tabindex="0" role="button" aria-label="Abrir serie ${escapeHtml(s.titulo)}">
            <div class="series-thumb-wrap">
              ${thumb}
              <span class="series-count-badge">${s.cantidad_articulos} ${plural}</span>
            </div>
            <div class="series-card-body">
              <span class="series-axis">${escapeHtml(s.eje_tematico)}</span>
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
    const s = catalog.series.find((x) => x.id === seriesId);
    if (!s) return;

    const plural = s.cantidad_articulos === 1 ? "artículo" : "artículos";
    const heroImg = s.miniatura
      ? `<img class="modal-hero-img" src="${escapeHtml(s.miniatura)}" alt="${escapeHtml(s.titulo)}" />`
      : "";

    const articlesHtml = s.articulos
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

    modalBody.innerHTML = `
      ${heroImg}
      <div class="modal-content-pad">
        <div class="modal-meta-row">
          <span class="efem-date-tag" style="margin:0;">${escapeHtml(s.eje_tematico)}</span>
          <span class="tab-badge">${s.cantidad_articulos} ${plural}</span>
          <button type="button" class="btn btn-outline btn-sm" id="btnShareSeries" style="margin-left:auto;">🔗 Compartir serie</button>
        </div>
        <h2 class="modal-title" id="modalTitle">${escapeHtml(s.titulo)}</h2>

        <p class="modal-section-label">De qué se trata</p>
        <p class="modal-desc">${escapeHtml(s.descripcion)}</p>

        <div class="why-box">
          <p class="modal-section-label">Por qué vale la pena leerla</p>
          <p>${escapeHtml(s.por_que_es_interesante)}</p>
        </div>

        <p class="modal-section-label">Entregas de la serie en orden de lectura (${s.cantidad_articulos})</p>
        <ul class="article-list">
          ${articlesHtml}
        </ul>
      </div>
    `;

    document.getElementById("btnShareSeries").addEventListener("click", () => {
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

  // ---- LO QUE VIENE ----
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
              <a class="btn btn-outline btn-sm" href="https://culiojortazar.substack.com/subscribe" target="_blank" rel="noopener">
                ✉️ Avisarme gratis cuando salga
              </a>
            </div>
          </article>
        `;
      })
      .join("");
  }

  // ---- DEEP LINKS & INIT ----
  function applyInitialHash() {
    const hash = location.hash || "";
    if (hash === "#proximamente") {
      switchTab("proximamente");
      return;
    }
    if (hash.startsWith("#serie=")) {
      const id = decodeURIComponent(hash.slice("#serie=".length));
      switchTab("series");
      openSeriesModal(id);
      return;
    }
    if (hash === "#series") {
      switchTab("series");
      return;
    }
    if (hash.startsWith("#efemeride=")) {
      const [m, d] = hash.slice("#efemeride=".length).split("-").map(Number);
      if (m >= 1 && m <= 12 && d >= 1 && d <= 31) {
        switchTab("efemerides");
        selectDate(m, d);
        return;
      }
    }
    // Por defecto: intentar hoy si existe, si no la última efeméride publicada
    const now = new Date();
    const todayKey = `${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
    if (catalog.efemerides[todayKey]) {
      selectDate(now.getMonth() + 1, now.getDate());
    } else {
      jumpToLatestEfem();
    }
  }

  async function init() {
    try {
      const resp = await fetch("catalog.json", { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      catalog = await resp.json();
    } catch (err) {
      efemResult.innerHTML = `<div class="empty-state">No se pudo cargar <code>catalog.json</code> (${escapeHtml(err.message)}).</div>`;
      return;
    }

    // Stats
    const st = catalog.stats || {};
    document.getElementById("statEfem").textContent = st.total_efemerides ?? 0;
    document.getElementById("statSeries").textContent = st.total_series ?? 0;
    document.getElementById("statArticles").textContent = st.total_articulos_series ?? 0;
    document.getElementById("badgeSeriesCount").textContent = st.total_series ?? 0;
    document.getElementById("badgeUpcomingCount").textContent = st.total_proximamente ?? 0;
    document.getElementById("statUpdated").textContent = formatUpdatedDate(catalog.updated_at);

    const efCount = st.total_efemerides ?? 0;
    const pct = Math.min(100, Math.round((efCount / 365) * 100));
    document.getElementById("cyclePct").textContent = `${efCount} / 365`;
    document.getElementById("cycleProgressFill").style.width = `${pct}%`;

    populateMonthSelect();
    renderAxisFilters();
    renderSeriesGrid();
    renderUpcoming();
    applyInitialHash();

    // Events
    tabBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        switchTab(btn.dataset.tab);
        history.replaceState(null, "", `#${btn.dataset.tab}`);
      });
    });

    selectMonth.addEventListener("change", () => {
      selectDate(Number(selectMonth.value), Number(selectDay.value), true);
    });

    selectDay.addEventListener("change", () => {
      selectDate(Number(selectMonth.value), Number(selectDay.value), true);
    });

    btnToday.addEventListener("click", jumpToToday);
    btnRandom.addEventListener("click", jumpToRandom);

    seriesSearch.addEventListener("input", (e) => {
      searchQuery = e.target.value;
      renderSeriesGrid();
    });

    btnSharePage.addEventListener("click", () => {
      shareItem({
        title: "Repositorio · El Substack de Culio Jortázar",
        text: "Explorá todas las efemérides del año y las series completas de El Substack de Culio Jortázar:",
        url: location.href
      });
    });

    btnBookmarkPage.addEventListener("click", handleBookmark);

    btnCopyShareUrl.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(shareUrlInput.value);
        showToast("¡Enlace copiado al portapapeles!");
      } catch {
        shareUrlInput.select();
        document.execCommand("copy");
        showToast("¡Enlace copiado!");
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
