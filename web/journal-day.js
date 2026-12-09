// Piyon Log - gün çekmecesi: bir günün tamamı sağdan açılan panelde.
// Kayıt, yapay zekâ özeti (düzenle / yeniden oluştur), not editörü ve o
// güne tarihli Piyon Planner görevleri (+ yeni görev ekleme). ‹ › ile
// günler arasında gezilir, Esc ya da dışarı tıklamak kapatır. Kapanınca,
// bir şey değiştiyse açan tarafın onClose'u çağrılır (görünüm yenilensin).

const PiyonDay = (() => {
  const { el } = PiyonCards;
  const D = PiyonDates;

  const st = { date: null, changed: false, onClose: null, aiConfigured: true, editors: [], token: 0 };
  let ui = null;

  function build() {
    const backdrop = el("div", "drawer-backdrop");
    const panel = el("aside", "drawer");
    panel.setAttribute("role", "dialog");
    const head = el("header", "drawer-head");
    const prev = el("button", "date-nav-btn", "‹");
    const next = el("button", "date-nav-btn", "›");
    prev.title = "Önceki gün";
    next.title = "Sonraki gün";
    const titles = el("div", "drawer-titles");
    const title = el("div", "drawer-title");
    const sub = el("div", "drawer-sub");
    titles.append(title, sub);
    const close = el("button", "date-nav-btn drawer-close", "✕");
    close.title = "Kapat (Esc)";
    head.append(prev, titles, next, close);
    const body = el("div", "drawer-body");
    panel.append(head, body);
    backdrop.hidden = true;
    panel.hidden = true;
    document.body.append(backdrop, panel);

    prev.addEventListener("click", () => go(D.add(st.date, -1)));
    next.addEventListener("click", () => go(D.add(st.date, 1)));
    close.addEventListener("click", closeDrawer);
    backdrop.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !panel.hidden) closeDrawer();
    });
    return { backdrop, panel, title, sub, body };
  }

  function releaseEditors() {
    for (const e of st.editors) e.destroy();
    st.editors = [];
  }

  function context(data) {
    return {
      today: data.today,
      aiConfigured: st.aiConfigured,
      plannerConnected: data.planner.connected && !data.planner.error,
      plannerError: data.planner.error,
      reload: () => {
        st.changed = true;
        return load();
      },
      changed: () => {
        st.changed = true;
      },
      track: (editor) => st.editors.push(editor),
      openDay: go,
      goSessions: (d) => {
        closeDrawer();
        setPage("home");
        goToDate(d);
      },
      goSettings: () => {
        closeDrawer();
        setPage("settings");
      },
    };
  }

  async function load() {
    const token = ++st.token;
    let data;
    try {
      data = await PiyonApi.journalRange(st.date, st.date);
    } catch (e) {
      ui.body.innerHTML = "";
      ui.body.appendChild(el("div", "pc-error", e.message));
      return;
    }
    if (token !== st.token) return;
    const day = data.days[0];
    releaseEditors();
    ui.title.textContent = D.dayTitle(day.date, data.today);
    ui.sub.textContent = day.is_future ? "gelecek gün — plan ve görevler" : PiyonCards.statsText(day);
    const scroll = ui.body.scrollTop;
    ui.body.innerHTML = "";
    PiyonJournalParts.fullDay(ui.body, day, context(data));
    ui.body.scrollTop = scroll;
  }

  function go(date) {
    st.date = date;
    ui.body.scrollTop = 0;
    return load();
  }

  function closeDrawer() {
    if (!ui || ui.panel.hidden) return;
    releaseEditors(); // bekleyen kayıtlar yapılır
    ui.panel.hidden = true;
    ui.backdrop.hidden = true;
    st.token++;
    if (st.changed && st.onClose) st.onClose();
  }

  return {
    /**
     * @param {string} date
     * @param {{onClose?: () => void, aiConfigured?: boolean}} opts
     */
    open(date, opts = {}) {
      if (!ui) ui = build();
      st.onClose = opts.onClose || null;
      st.aiConfigured = opts.aiConfigured !== false;
      st.changed = false;
      ui.panel.hidden = false;
      ui.backdrop.hidden = false;
      return go(date);
    },
    close: closeDrawer,
  };
})();
