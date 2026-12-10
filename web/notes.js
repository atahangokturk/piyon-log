// Piyon Log - "Notlar" sayfası: bütün notlar tek yerde.
// Solda liste (arama, Tümü / Notlar / Günlük filtresi, sabitlenenler önce)
// ve küçük ay takvimi (notes-calendar.js), sağda gelişmiş editör.
// İki tür not var:
//   serbest not  güne bağlı olmayan; başlık, sabitleme, silme
//   günlük notu  bir günün notu; takvimden bir gün seçip yazılır, Günlük
//                sayfasındaki gün notuyla aynıdır
// Kayıt otomatiktir (editor.js).

const PiyonNotes = (() => {
  const { el } = PiyonCards;
  const D = PiyonDates;
  const SEARCH_DEBOUNCE_MS = 300;
  const $ = (id) => document.getElementById(id);
  const ui = {
    search: $("notes-search"),
    create: $("notes-new"),
    filters: document.querySelectorAll("#notes-filter button"),
    list: $("notes-list"),
    main: $("notes-main"),
  };

  // noteDays: notu olan günler (takvimdeki noktalar; aramadan bağımsız)
  const st = { items: [], filter: "all", selected: null, editor: null, searchTimer: null, noteDays: new Set() };
  const calendar = PiyonNotesCalendar.create($("notes-calendar"), (day) => openDay(day));

  const key = (item) => `${item.kind}:${item.id}`;

  function itemMeta(item) {
    const when = new Date(item.updated_at);
    const updated = isNaN(when) ? "" : when.toLocaleDateString("tr-TR", { day: "numeric", month: "short" });
    return item.kind === "daily" ? `Günlük · ${D.dayTitle(item.date)}` : `Not · ${updated}`;
  }

  // --- liste ---

  function renderList() {
    ui.list.innerHTML = "";
    const items = st.items.filter((i) => st.filter === "all" || i.kind === st.filter);
    if (!items.length) {
      ui.list.appendChild(el("div", "split-empty", ui.search.value.trim() ? "Eşleşen not yok." : "Henüz not yok."));
      return;
    }
    for (const item of items) {
      const row = el("button", `split-item note-item note-${item.kind}`);
      row.type = "button";
      if (st.selected && key(item) === key(st.selected)) row.classList.add("active");
      const title = el("div", "split-item-title", `${item.pinned ? "📌 " : ""}${item.title}`);
      row.append(title, el("div", "split-item-meta", itemMeta(item)));
      if (item.preview) row.appendChild(el("div", "split-item-preview", item.preview));
      row.addEventListener("click", () => select(item));
      ui.list.appendChild(row);
    }
  }

  async function loadList() {
    const query = ui.search.value.trim();
    try {
      st.items = await PiyonApi.notes(query);
    } catch (e) {
      st.items = [];
    }
    if (!query) {
      st.noteDays = new Set(st.items.filter((i) => i.kind === "daily").map((i) => i.date));
      calendar.setMarks(st.noteDays);
    }
    renderList();
  }

  /** Takvimden seçilen günün notu: listede varsa o, yoksa yazılınca oluşacak boş bir gün notu. */
  function openDay(day) {
    const existing = st.items.find((i) => i.kind === "daily" && i.date === day);
    select(existing || { kind: "daily", id: day, date: day, title: day, preview: "", pinned: false, updated_at: "" });
  }

  function markDay(day, hasText) {
    if (hasText) st.noteDays.add(day);
    else st.noteDays.delete(day);
    calendar.setMarks(st.noteDays);
  }

  // --- editör ---

  async function closeEditor() {
    if (st.editor) {
      const editor = st.editor;
      st.editor = null;
      await editor.destroy(); // bekleyen kaydı yapar
    }
  }

  function showEmpty() {
    ui.main.innerHTML = "";
    const box = el("div", "split-placeholder");
    box.append(
      el("div", "split-placeholder-title", "Notların burada"),
      el(
        "div",
        "",
        "Soldan bir not seç, yeni bir not başlat ya da takvimden bir gün seçip o güne yaz. Günlüğe yazdığın gün notları da burada; aramak için yukarıdaki kutuyu kullan."
      )
    );
    ui.main.appendChild(box);
  }

  async function select(item) {
    await closeEditor();
    st.selected = item;
    calendar.setSelected(item.kind === "daily" ? item.date : null);
    renderList();
    let note;
    try {
      note = await PiyonApi.note(item.kind, item.id);
    } catch (e) {
      ui.main.innerHTML = "";
      ui.main.appendChild(el("div", "pc-error", e.message));
      return;
    }
    if (!note) {
      showEmpty();
      return;
    }
    renderEditor(item, note);
  }

  function refreshItem(item, changes) {
    Object.assign(item, changes, { updated_at: new Date().toISOString() });
    renderList();
  }

  function renderEditor(item, note) {
    ui.main.innerHTML = "";
    const head = el("div", "note-head");

    if (item.kind === "free") {
      const title = el("input", "note-title");
      title.value = note.title || "";
      title.placeholder = "Başlık";
      title.maxLength = 200;
      let timer = null;
      title.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(async () => {
          await PiyonApi.updateNote(item.id, { title: title.value });
          refreshItem(item, { title: title.value.trim() || "Başlıksız not" });
        }, 600);
      });
      const pin = el("button", "pill-btn", note.pinned ? "📌 Sabitlendi" : "Sabitle");
      pin.type = "button";
      pin.addEventListener("click", async () => {
        const pinned = !item.pinned;
        await PiyonApi.updateNote(item.id, { pinned });
        item.pinned = pinned;
        pin.textContent = pinned ? "📌 Sabitlendi" : "Sabitle";
        loadList();
      });
      const del = el("button", "pill-btn note-delete", "Sil");
      del.type = "button";
      del.addEventListener("click", async () => {
        if (!confirm("Bu not silinsin mi? Geri alınamaz.")) return;
        st.editor = null;
        await PiyonApi.deleteNote(item.id);
        st.selected = null;
        showEmpty();
        loadList();
      });
      head.append(title, pin, del);
    } else {
      head.append(el("div", "note-title note-title-static", D.dayTitle(item.date, todayStr())));
      const open = el("button", "pill-btn", "Günlükte aç →");
      open.type = "button";
      open.addEventListener("click", () => PiyonJournal.openFor(item.date));
      head.appendChild(open);
    }

    const editor = PiyonEditor.create({
      value: note.content || "",
      height: "calc(100vh - 190px)",
      placeholder:
        item.kind === "daily"
          ? "Bu güne not yaz… (ne oldu, ne düşündün, ne yapacaksın)"
          : "Yazmaya başla… (başlık, liste, yapılacaklar, tablo, bağlantı)",
      onSave: async (text) => {
        if (item.kind === "free") {
          await PiyonApi.updateNote(item.id, { content: text });
          refreshItem(item, { preview: PiyonMarkdown.plain(text, 120) });
          return;
        }
        await PiyonApi.saveJournalNote(item.date, text);
        markDay(item.date, !!text.trim());
        if (st.items.includes(item)) {
          refreshItem(item, { preview: PiyonMarkdown.plain(text, 120) });
          return;
        }
        // takvimden açılan yeni gün notu: listeye girsin, sonraki kayıtlar listedeki öğeyi güncellesin
        await loadList();
        const listed = st.items.find((i) => key(i) === key(item));
        if (listed) item = st.selected = listed;
      },
    });
    st.editor = editor;
    ui.main.append(head, editor.element);
  }

  async function createNote() {
    await closeEditor();
    const note = await PiyonApi.createNote("", "");
    await loadList();
    const item = st.items.find((i) => i.kind === "free" && i.id === note.id);
    if (item) await select(item);
    const title = ui.main.querySelector(".note-title");
    if (title) title.focus();
  }

  // --- olaylar ---

  ui.search.addEventListener("input", () => {
    clearTimeout(st.searchTimer);
    st.searchTimer = setTimeout(loadList, SEARCH_DEBOUNCE_MS);
  });
  ui.create.addEventListener("click", () => createNote().catch((e) => alert(e.message)));
  ui.filters.forEach((b) =>
    b.addEventListener("click", () => {
      st.filter = b.dataset.filter;
      ui.filters.forEach((x) => x.classList.toggle("active", x === b));
      renderList();
    })
  );

  return {
    /** Sayfa her açıldığında çağrılır. */
    async load() {
      await loadList();
      if (st.selected) {
        const again = st.items.find((i) => key(i) === key(st.selected));
        if (again && !st.editor) await select(again);
        else if (!again) {
          await closeEditor();
          st.selected = null;
          showEmpty();
        }
      } else {
        showEmpty();
      }
    },
    /** Sayfadan çıkarken: bekleyen kaydı yap, editörü bırak. */
    leave: closeEditor,
  };
})();
