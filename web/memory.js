// Piyon Log - "Hafıza" sayfası: Piyon Log'un seni tanımak için tuttuğu
// kısa bilgiler (kim olduğun, projelerin, çalışma biçimin, hedeflerin).
// Yapay zekâ bunları özetlerden ve sohbetlerden kendisi öğrenir; burada
// görür, ekler, düzeltir ya da silersin. Senin yazdığın ya da düzelttiğin
// bilgiyi ("sen yazdın") yapay zekâ değiştirmez. Her özet ve sohbet bu
// bilgilerle başlar.

const PiyonMemory = (() => {
  const { el } = PiyonCards;
  const $ = (id) => document.getElementById(id);
  const ui = {
    auto: $("memory-auto"),
    category: $("memory-category"),
    text: $("memory-text"),
    add: $("memory-add"),
    error: $("memory-error"),
    groups: $("memory-groups"),
    count: $("memory-count"),
    tidy: $("memory-tidy"),
    tidyStatus: $("memory-tidy-status"),
  };

  const st = { categories: {}, facts: [] };

  function sourceLabel(source) {
    if (source === "elle") return "sen yazdın";
    if (!source) return "";
    if (source.startsWith("sohbet")) return "sohbetten öğrendi";
    if (source === "toparlama") return "toparlandı";
    const m = source.match(/^ozet:(day|week|month):(\d{4}-\d{2}-\d{2})$/);
    if (m) {
      const kind = { day: "gün", week: "hafta", month: "ay" }[m[1]];
      return `${PiyonDates.shortDate(m[2])} ${kind} özetinden öğrendi`;
    }
    return "kendisi öğrendi";
  }

  function showError(message) {
    ui.error.hidden = !message;
    ui.error.textContent = message || "";
  }

  async function act(fn) {
    showError("");
    try {
      const data = await fn();
      apply(data);
      return true;
    } catch (e) {
      showError(e.message);
      return false;
    }
  }

  // --- kartlar ---

  function categorySelect(value) {
    const select = el("select", "ai-input");
    for (const [id, label] of Object.entries(st.categories)) select.appendChild(new Option(label, id));
    select.value = value;
    return select;
  }

  function factRow(fact) {
    const row = el("div", `memory-fact${fact.source === "elle" ? " memory-fact-user" : ""}`);
    const text = el("div", "memory-text", fact.content);
    const meta = el("div", "memory-meta", sourceLabel(fact.source));
    const actions = el("div", "memory-actions");

    const edit = PiyonCards.linkButton("düzenle", () => {
      const input = el("textarea", "ai-input memory-edit");
      input.value = fact.content;
      input.rows = 2;
      const select = categorySelect(fact.category);
      const save = el("button", "pill-btn pill-btn-accent", "Kaydet");
      const cancel = el("button", "pill-btn", "Vazgeç");
      save.type = cancel.type = "button";
      const form = el("div", "memory-edit-row");
      form.append(select, input, save, cancel);
      row.replaceChildren(form);
      input.focus();
      save.addEventListener("click", () => act(() => PiyonApi.updateMemory(fact.id, select.value, input.value)));
      cancel.addEventListener("click", render);
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          save.click();
        } else if (e.key === "Escape") {
          render();
        }
      });
    });
    const del = PiyonCards.linkButton("sil", () => {
      if (confirm(`Bu bilgi hafızadan silinsin mi?\n\n${fact.content}`)) act(() => PiyonApi.deleteMemory(fact.id));
    });
    actions.append(edit, del);
    row.append(text, meta, actions);
    return row;
  }

  function render() {
    ui.groups.innerHTML = "";
    ui.count.textContent = st.facts.length ? `${st.facts.length} bilgi` : "";
    if (!st.facts.length) {
      ui.groups.appendChild(
        PiyonCards.hint("Hafıza boş. Birkaç gün özetledikçe ya da sohbet ettikçe Piyon Log seni tanımaya başlar; istersen yukarıdan kendin de ekleyebilirsin.")
      );
      return;
    }
    for (const [id, label] of Object.entries(st.categories)) {
      const facts = st.facts.filter((f) => f.category === id);
      if (!facts.length) continue;
      const card = el("section", "panel-card memory-group");
      card.appendChild(el("div", "panel-card-header", `${label} (${facts.length})`));
      for (const f of facts) card.appendChild(factRow(f));
      ui.groups.appendChild(card);
    }
  }

  function apply(data) {
    st.categories = data.categories || st.categories;
    st.facts = data.facts || [];
    if (!ui.category.options.length) {
      for (const [id, label] of Object.entries(st.categories)) ui.category.appendChild(new Option(label, id));
    }
    render();
  }

  // --- olaylar ---

  async function add() {
    const content = ui.text.value.trim();
    if (!content) return;
    const before = st.facts.length;
    if (await act(() => PiyonApi.addMemory(ui.category.value, content))) {
      ui.text.value = "";
      const added = st.facts.length - before;
      if (added > 1) PiyonCards.toast(`${added} madde olarak hafızaya eklendi.`);
    }
  }

  async function tidy() {
    const learned = st.facts.filter((f) => f.source !== "elle").length;
    const question =
      `Yapay zekânın öğrendiği ${learned} bilgi tekrarsız ve çelişkisiz bir listeye toparlansın mı?\n\n` +
      "Aynı şeyi söyleyen maddeler birleşir, geçici olaylar atılır. Senin yazdığın bilgiler aynen kalır.";
    if (!learned || !confirm(question)) return;
    const label = ui.tidy.textContent;
    ui.tidy.disabled = true;
    ui.tidy.textContent = "toparlanıyor…";
    let result = null;
    if (await act(async () => (result = await PiyonApi.tidyMemory()))) {
      ui.tidyStatus.textContent = `Toparlandı: ${result.tidy.before} bilgi → ${result.tidy.after}.`;
    }
    ui.tidy.disabled = false;
    ui.tidy.textContent = label;
  }

  ui.tidy.addEventListener("click", tidy);
  ui.add.addEventListener("click", add);
  ui.text.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      add();
    }
  });
  ui.auto.addEventListener("change", async () => {
    try {
      await PiyonApi.saveAiOptions({ auto_memory: ui.auto.checked });
    } catch (e) {
      showError(e.message);
      ui.auto.checked = !ui.auto.checked;
    }
  });

  return {
    /** Sayfa her açıldığında çağrılır. */
    async load() {
      showError("");
      try {
        const [data, cfg] = await Promise.all([PiyonApi.memory(), PiyonApi.aiConfig()]);
        ui.auto.checked = !!cfg.auto_memory;
        apply(data);
      } catch (e) {
        showError(e.message);
      }
    },
  };
})();
