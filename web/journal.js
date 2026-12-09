// Piyon Log - "Günlük" sayfası: geçmiş, bugün ve gelecek tek yerde.
// Bu dosya sadece yönetir: hangi görünüm (Akış / Hafta / Ay), hangi
// tarih aralığı, veriyi çekmek, toplu özet. Çizim journal-views.js'te,
// ortak kartlar journal-parts.js ve cards.js'te, gün ayrıntısı
// journal-day.js'tedir. app.js'ten sonra yüklenir.

const PiyonJournal = (() => {
  const D = PiyonDates;
  const VIEW_KEY = "piyon-log-journal-view";
  const VIEWS = ["flow", "week", "month"];
  const OLD_VIEWS = { columns: "flow" }; // eski sürümlerde kaydedilmiş görünüm adları
  const $ = (id) => document.getElementById(id);
  const ui = {
    page: $("page-journal"),
    viewButtons: document.querySelectorAll("#jr-views button"),
    prev: $("jr-prev"),
    next: $("jr-next"),
    today: $("jr-today"),
    label: $("jr-label"),
    batch: $("jr-batch"),
    batchStatus: $("jr-batch-status"),
    view: $("jr-view"),
  };

  const st = {
    view: savedView(),
    anchor: todayStr(),
    data: null,
    plan: null,
    planStart: null,
    overview: null,
    aiConfigured: true,
    diarySources: 0, // günlük yazısı için seçili yazı kaynağı sayısı
    editors: [],
    rendered: null, // son çizilen görünüm + tarih (kaydırma konumu için)
    batchRunning: false,
    pendingOpen: null,
    token: 0,
  };

  function savedView() {
    try {
      const v = localStorage.getItem(VIEW_KEY);
      const view = OLD_VIEWS[v] || v;
      return VIEWS.includes(view) ? view : "flow";
    } catch (e) {
      return "flow";
    }
  }

  // --- aralık ve başlık ---

  function rangeFor(view, anchor) {
    if (view === "week") return { start: D.mondayOf(anchor), end: D.sundayOf(anchor) };
    if (view === "month") return { start: D.monthStart(anchor), end: D.monthEnd(anchor) };
    return { start: D.add(anchor, -7), end: D.add(anchor, 7) };
  }

  /** Gelecek planı hangi günden başlasın? (Bitmiş aralıklarda plan yok.) */
  function planStartFor(view, anchor, today) {
    if (view === "flow") return D.add(anchor, 7) >= today ? D.max(anchor, today) : null;
    if (view === "week") return D.sundayOf(anchor) >= today ? D.max(D.mondayOf(anchor), today) : null;
    return null;
  }

  function labelFor(view, anchor, today) {
    if (view === "week") return D.rangeTitle(D.mondayOf(anchor), D.sundayOf(anchor));
    if (view === "month") return D.monthTitle(anchor);
    return anchor === today ? `Bugün · ${D.dayTitle(anchor)}` : D.dayTitle(anchor);
  }

  function shift(direction) {
    if (st.view === "month") st.anchor = D.addMonths(st.anchor, direction);
    else st.anchor = D.add(st.anchor, direction * (st.view === "week" ? 7 : 1));
    load();
  }

  function setView(view, anchor) {
    st.view = view;
    if (anchor) st.anchor = anchor;
    try {
      localStorage.setItem(VIEW_KEY, view);
    } catch (e) {
      // sessizce geç
    }
    load();
  }

  // --- veri ---

  const quiet = (promise) => promise.catch(() => null);

  async function load() {
    const token = ++st.token;
    const today = todayStr();
    const { start, end } = rangeFor(st.view, st.anchor);
    st.planStart = planStartFor(st.view, st.anchor, today);
    ui.label.textContent = labelFor(st.view, st.anchor, today);
    ui.viewButtons.forEach((b) => b.classList.toggle("active", b.dataset.view === st.view));

    const wantOverview = st.view === "flow" && st.anchor === today;
    let results;
    try {
      results = await Promise.all([
        PiyonApi.journalRange(start, end),
        quiet(PiyonApi.aiConfig()),
        st.planStart ? quiet(PiyonApi.plan(st.planStart)) : null,
        wantOverview ? quiet(PiyonApi.plannerOverview()) : null,
      ]);
    } catch (e) {
      if (token !== st.token) return;
      ui.view.innerHTML = "";
      ui.view.appendChild(PiyonCards.hint(e.message));
      return;
    }
    if (token !== st.token) return; // bu arada başka bir aralık istendi
    const [data, cfg, plan, overview] = results;
    if (cfg) {
      st.aiConfigured = cfg.configured;
      st.diarySources = (cfg.message_sources || []).length;
    }
    st.data = data;
    st.plan = plan;
    st.overview = overview;
    render();

    if (st.pendingOpen) {
      openDay(st.pendingOpen);
      st.pendingOpen = null;
    }
  }

  function openDay(date) {
    PiyonDay.open(date, { onClose: load, aiConfigured: st.aiConfigured, diarySources: st.diarySources });
  }

  function context() {
    const byDate = new Map(st.data.days.map((d) => [d.date, d]));
    const planner = st.data.planner;
    return {
      data: st.data,
      today: st.data.today,
      anchor: st.anchor,
      day: (date) => byDate.get(date),
      plan: st.plan,
      planStart: st.planStart,
      overview: st.overview && !st.overview.error ? st.overview : null,
      aiConfigured: st.aiConfigured,
      diarySources: st.diarySources,
      plannerConnected: planner.connected && !planner.error,
      plannerError: planner.error,
      reload: load,
      track: (editor) => st.editors.push(editor),
      openDay,
      setView,
      goSessions: (date) => {
        setPage("home");
        goToDate(date);
      },
      goSettings: () => setPage("settings"),
    };
  }

  // --- çizim ---

  function render() {
    // Aynı görünüm yeniden çizilirken (ör. bir özet yazıldı) kaydırma yeri
    // korunur; görünüm ya da tarih değiştiyse görünümün işaretlediği yere
    // (data-focus: Akış'ta seçili gün) gidilir.
    const key = `${st.view}|${st.anchor}`;
    const keep = key === st.rendered ? ui.view.scrollTop : null;
    for (const e of st.editors) e.destroy();
    st.editors = [];

    ui.view.innerHTML = "";
    ui.view.className = `jr-view jr-view-${st.view}`;
    PiyonJournalViews[st.view](ui.view, context());

    if (keep !== null) {
      ui.view.scrollTop = keep;
    } else {
      const focus = ui.view.querySelector("[data-focus]");
      ui.view.scrollTop = focus ? focus.getBoundingClientRect().top - ui.view.getBoundingClientRect().top + ui.view.scrollTop - 4 : 0;
    }
    st.rendered = key;
    renderBatchButton();
  }

  // --- toplu özet ---

  const missingDays = () =>
    st.data ? st.data.days.filter((d) => !d.is_future && !d.is_today && d.total_seconds > 0 && !d.ai) : [];

  function renderBatchButton() {
    if (st.batchRunning) return;
    const n = missingDays().length;
    ui.batch.hidden = n === 0 || !st.aiConfigured;
    ui.batch.textContent = `✦ Eksik ${n} günü özetle`;
  }

  async function runBatch() {
    if (st.batchRunning) return;
    const queue = missingDays().map((d) => d.date);
    st.batchRunning = true;
    ui.batch.disabled = true;
    let done = 0;
    let failed = null;
    for (const date of queue) {
      ui.batch.textContent = `özetleniyor… ${done + 1}/${queue.length}`;
      ui.batchStatus.textContent = D.dayTitle(date);
      try {
        await PiyonApi.generateReport("day", date);
        done++;
      } catch (e) {
        failed = `${D.dayTitle(date)} özetlenemedi: ${e.message}`;
        break;
      }
    }
    st.batchRunning = false;
    ui.batch.disabled = false;
    ui.batchStatus.textContent = failed || (done ? `${done} gün özetlendi.` : "");
    load();
  }

  // --- olaylar ---

  ui.viewButtons.forEach((b) => b.addEventListener("click", () => setView(b.dataset.view)));
  ui.prev.addEventListener("click", () => shift(-1));
  ui.next.addEventListener("click", () => shift(1));
  ui.today.addEventListener("click", () => {
    st.anchor = todayStr();
    load();
  });
  ui.batch.addEventListener("click", runBatch);

  return {
    /** Sayfa her açıldığında çağrılır (bkz. app.js renderBaseView). */
    load,
    /** Başka bir sayfadan belirli bir güne gelmek için: günü çekmecede açar. */
    openFor(date) {
      st.anchor = date;
      st.pendingOpen = date;
      setPage("journal");
    },
  };
})();
