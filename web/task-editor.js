// Piyon Log - Piyon Planner görevi penceresi: bir görev kartına tıklayınca açılır.
// Başlık, sütun, son tarih, öncelik, "tamamlandı" ve açıklama buradan
// düzenlenir; her değişiklik hemen Planner'a yazılır (açık Planner sekmeleri de
// anında görür). Açıklama görsel editörle (WYSIWYG) yazılır ve Planner'daki gibi
// HTML olarak saklanır. Görev buradan silinebilir (onayla).
// Planner bağlantısı eski izinlerle kurulduysa pencere yalnızca okur.

const PiyonTaskEditor = (() => {
  const { el } = PiyonCards;
  const TITLE_SAVE_MS = 700;
  const PRIORITIES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

  let current = null; // açık pencere: { close }

  function option(value, label, selected) {
    const o = el("option", "", label);
    o.value = value;
    o.selected = selected;
    return o;
  }

  function field(label, control) {
    const box = el("label", "te-field");
    box.append(el("span", "te-field-label", label), control);
    return box;
  }

  /**
   * @param {string} taskId
   * @param {{onChanged?: () => void}} [opts]  pencere kapanınca, bir şey değiştiyse çağrılır
   */
  async function open(taskId, { onChanged } = {}) {
    if (current) await current.close();

    const backdrop = el("div", "te-backdrop");
    const dialog = el("div", "te-dialog");
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.appendChild(el("div", "te-loading", "Görev yükleniyor…"));
    backdrop.appendChild(dialog);
    document.body.appendChild(backdrop);

    let changed = false;
    let editor = null;
    let titleTimer = null;
    let pendingTitle = null;
    let closed = false;

    async function close() {
      if (closed) return;
      closed = true;
      document.removeEventListener("keydown", onKey, true);
      clearTimeout(titleTimer);
      if (pendingTitle !== null) await saveFields({ title: pendingTitle });
      if (editor) await editor.destroy(); // bekleyen açıklama kaydı
      backdrop.remove();
      current = null;
      if (changed && onChanged) onChanged();
    }

    function onKey(e) {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopImmediatePropagation(); // alttaki gün çekmecesi kapanmasın
        close();
      }
    }
    document.addEventListener("keydown", onKey, true);
    backdrop.addEventListener("mousedown", (e) => {
      if (e.target === backdrop) close();
    });
    current = { close };

    let data;
    try {
      data = await PiyonApi.plannerTask(taskId);
    } catch (e) {
      dialog.innerHTML = "";
      dialog.append(el("div", "pc-error", e.message), closeButton());
      return;
    }
    if (closed) return;
    let task = data.task;
    const writable = !!data.full_access;

    // --- iskelet ---
    dialog.innerHTML = "";
    const status = el("span", "te-status");
    const setStatus = (text, isError = false) => {
      status.textContent = text;
      status.classList.toggle("te-status-error", isError);
    };

    async function saveFields(fields) {
      setStatus("kaydediliyor…");
      try {
        task = { ...task, ...(await PiyonApi.updatePlannerTask(task.id, fields)) };
        changed = true;
        setStatus("Planner'a kaydedildi ✓");
        paintDone();
        return true;
      } catch (e) {
        setStatus(e.message, true);
        return false;
      }
    }

    function closeButton() {
      const b = el("button", "date-nav-btn te-close", "✕");
      b.type = "button";
      b.title = "Kapat (Esc)";
      b.addEventListener("click", close);
      return b;
    }

    // başlık satırı: tamamlandı düğmesi + başlık + kapat
    const head = el("div", "te-head");
    const doneBtn = el("button", "te-done");
    doneBtn.type = "button";
    const paintDone = () => {
      doneBtn.textContent = task.done ? "✓" : "";
      doneBtn.title = task.done ? "Tamamlanmadı olarak işaretle" : "Tamamlandı olarak işaretle";
      dialog.classList.toggle("te-is-done", !!task.done);
      if (columnSelect) columnSelect.value = task.status;
    };
    doneBtn.addEventListener("click", () => saveFields({ done: !task.done }));

    const title = el("input", "te-title");
    title.value = task.title;
    title.maxLength = 300;
    title.placeholder = "Görev başlığı";
    title.addEventListener("input", () => {
      pendingTitle = title.value;
      clearTimeout(titleTimer);
      titleTimer = setTimeout(async () => {
        const value = pendingTitle;
        pendingTitle = null;
        if (value !== null && value.trim() && value !== task.title) await saveFields({ title: value });
      }, TITLE_SAVE_MS);
    });
    head.append(doneBtn, title, closeButton());

    // sütun, tarih, öncelik
    const meta = el("div", "te-meta");
    const columnSelect = el("select", "te-select");
    const columns = data.columns.includes(task.status) ? data.columns : [...data.columns, task.status];
    columns.forEach((c) => columnSelect.appendChild(option(c, c, c === task.status)));
    columnSelect.addEventListener("change", () => saveFields({ status: columnSelect.value }));

    const dateWrap = el("span", "te-date");
    const dateInput = el("input", "te-input");
    dateInput.type = "date";
    dateInput.value = task.due_date || "";
    dateInput.addEventListener("change", () => saveFields({ due_date: dateInput.value || null }));
    const clearDate = el("button", "te-clear", "tarihsiz");
    clearDate.type = "button";
    clearDate.title = "Son tarihi kaldır";
    clearDate.addEventListener("click", async () => {
      if (!dateInput.value) return;
      dateInput.value = "";
      await saveFields({ due_date: null });
    });
    dateWrap.append(dateInput, clearDate);

    const prioritySelect = el("select", "te-select");
    const priority = Number(task.priority) || 5;
    PRIORITIES.forEach((p) => prioritySelect.appendChild(option(p, String(p), p === priority)));
    prioritySelect.addEventListener("change", () => saveFields({ priority: Number(prioritySelect.value) }));

    meta.append(field("Sütun", columnSelect), field("Son tarih", dateWrap), field("Öncelik", prioritySelect));

    // açıklama
    const body = el("div", "te-body");
    body.appendChild(el("div", "te-field-label", "Açıklama"));

    // alt çubuk
    const foot = el("div", "te-foot");
    foot.appendChild(status);
    if (writable) {
      const del = el("button", "pill-btn te-delete", "Görevi sil");
      del.type = "button";
      del.addEventListener("click", async () => {
        if (!confirm(`"${task.title}" Piyon Planner'dan da silinsin mi?`)) return;
        try {
          await PiyonApi.deletePlannerTask(task.id);
        } catch (e) {
          setStatus(e.message, true);
          return;
        }
        changed = true;
        editor = null; // silinen görevin açıklaması kaydedilmesin
        pendingTitle = null;
        close();
      });
      foot.appendChild(del);
    }

    dialog.append(head, meta, body, foot);

    if (writable) {
      editor = PiyonEditor.create({
        value: task.description || "",
        format: "html",
        preview: true,
        emptyText: "Açıklama yok — yazmak için tıkla",
        placeholder: "Açıklama… (başlık, liste, yapılacaklar, tablo, bağlantı)",
        minHeight: "220px",
        onSave: async (html) => {
          task = { ...task, ...(await PiyonApi.updatePlannerTask(task.id, { description: html })) };
          changed = true;
        },
      });
      body.appendChild(editor.element);
    } else {
      [doneBtn, title, columnSelect, dateInput, clearDate, prioritySelect].forEach((c) => (c.disabled = true));
      const view = el("div", "md-body te-readonly");
      view.innerHTML = task.description ? PiyonHtml.sanitize(task.description) : "<p class='md-empty'>Açıklama yok.</p>";
      body.appendChild(view);
      setStatus("Düzenlemek için Planner'a yeniden bağlan: Ayarlar → Piyon Planner.", true);
    }
    paintDone();
    if (!writable) return;
    if (!task.title) title.focus();
  }

  return { open };
})();
