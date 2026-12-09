// Piyon Log - kart tipleri.
// Günlük ve Sohbet sayfaları aynı kartları kullanır; her tipin kendi rengi
// ve simgesi vardır:
//   kayıt (▦)        o günün süresi, odağı, en çok projesi
//   yapay zekâ (✦)   gün / hafta / ay özeti
//   not (✎)          kullanıcının notu ya da gelecek gün için planı
//   görev (☐)        Piyon Planner'daki görev (bitti / gecikti / açık)
//   öneri (◆)        yapay zekânın önerdiği görev: "Planner'a ekle"
// Kartlar sadece görünüm üretir; veriyi kaydetme işi çağıranın verdiği
// fonksiyonlarla yapılır.

const PiyonCards = (() => {
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function linkButton(label, onClick, title) {
    const b = el("button", "pc-link", label);
    b.type = "button";
    if (title) b.title = title;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      onClick(b, e);
    });
    return b;
  }

  /**
   * Uzun süren bir işi düğmeye bağlar: çalışırken düğme kilitlenir, hata
   * olursa `errorEl` içinde gösterilir. İş başarılıysa true döner.
   */
  async function runWith(button, busyText, fn, errorEl) {
    const original = button.textContent;
    button.disabled = true;
    button.textContent = busyText;
    if (errorEl) errorEl.hidden = true;
    try {
      await fn();
      button.disabled = false;
      button.textContent = original;
      return true;
    } catch (e) {
      button.disabled = false;
      button.textContent = "tekrar dene";
      if (errorEl) {
        errorEl.hidden = false;
        errorEl.textContent = e.message || "Bir hata oluştu.";
      }
      return false;
    }
  }

  /** Bütün kartların iskeleti: başlık satırı (simge + etiket + eylemler) ve gövde. */
  function shell(type, label, { meta = "", onOpen = null } = {}) {
    const card = el("article", `pc pc-${type}`);
    const head = el("header", "pc-head");
    head.appendChild(el("span", "pc-label", label));
    if (meta) head.appendChild(el("span", "pc-meta", meta));
    const actions = el("span", "pc-actions");
    head.appendChild(actions);
    const body = el("div", "pc-body");
    const error = el("div", "pc-error");
    error.hidden = true;
    card.append(head, body, error);
    if (onOpen) {
      card.classList.add("pc-clickable");
      card.addEventListener("click", (e) => {
        if (e.target.closest("a, button, input, textarea, .md-editor")) return;
        onOpen();
      });
    }
    return { card, head, actions, body, error };
  }

  // --- kayıt ---

  function statsText(day) {
    if (!day.total_seconds) return day.is_future ? "henüz gelmedi" : "kayıt yok";
    const focus = Math.round((day.focus_seconds / day.total_seconds) * 100);
    return `${formatSure(day.total_seconds)} · ${day.session_count} oturum · odak %${focus}`;
  }

  function log(day, { onSessions = null } = {}) {
    const c = shell("log", "▦ Kayıt");
    const line = el("div", "pc-stats", statsText(day));
    c.body.appendChild(line);
    if (day.top_project) {
      const chip = el("span", "pc-chip", day.top_project);
      chip.style.setProperty("--chip", hashColor(day.top_project));
      c.body.appendChild(chip);
    }
    if (onSessions && day.total_seconds) c.actions.appendChild(linkButton("oturumlar →", onSessions));
    return c.card;
  }

  // --- yapay zekâ özeti ---

  /**
   * @param {object} report   {content, model, created_at}
   * @param {object} o
   * @param {string} [o.label]
   * @param {boolean} [o.compact]       gövde kısaltılır; tıklayınca onOpen
   * @param {() => void} [o.onOpen]
   * @param {(btn, errorEl) => Promise} [o.onRegenerate]
   * @param {(text) => Promise<object>} [o.onSaveEdit]  düzenleme kaydı; yeni raporu döner
   */
  function ai(report, o = {}) {
    const c = shell("ai", o.label || "✦ Yapay zekâ özeti", {
      meta: o.compact ? "" : report.model || "",
      onOpen: o.compact ? o.onOpen : null,
    });
    let content = report.content;
    const renderBody = () => {
      c.body.innerHTML = "";
      const body = el("div", `md-body${o.compact ? " pc-clamp" : ""}`);
      body.innerHTML = PiyonMarkdown.render(content);
      c.body.appendChild(body);
    };
    renderBody();

    if (o.onSaveEdit) {
      c.actions.appendChild(
        linkButton("düzenle", (btn) => {
          btn.hidden = true;
          const editor = PiyonEditor.create({
            value: content,
            onSave: async (text) => {
              const saved = await o.onSaveEdit(text);
              content = saved ? saved.content : text;
            },
            onDone: () => {
              btn.hidden = false;
              renderBody();
            },
          });
          c.body.innerHTML = "";
          c.body.appendChild(editor.element);
        })
      );
    }
    if (o.onRegenerate) {
      c.actions.appendChild(linkButton("yeniden oluştur", (btn) => o.onRegenerate(btn, c.error)));
    }
    return c.card;
  }

  /** Henüz özet yoksa: tek düğmeli, kesik çizgili kart. */
  function aiEmpty({ label, buttonText, hint = "", onRun }) {
    const c = shell("ai pc-empty", label || "✦ Yapay zekâ özeti");
    const btn = el("button", "pill-btn pill-btn-accent", buttonText);
    btn.type = "button";
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      onRun(btn, c.error);
    });
    c.body.appendChild(btn);
    if (hint) c.body.appendChild(el("div", "pc-sub", hint));
    return c.card;
  }

  // --- not ---

  function note(text, { label = "✎ Notum", onOpen = null } = {}) {
    const c = shell("note", label, { onOpen });
    const body = el("div", "md-body pc-clamp");
    body.innerHTML = PiyonMarkdown.render(text);
    c.body.appendChild(body);
    return c.card;
  }

  // --- Piyon Planner görevi ---

  function taskState(task, today) {
    if (task.done) return "done";
    if (task.due_date && today && task.due_date < today) return "late";
    return "open";
  }

  function task(t, { today = null, showDate = false } = {}) {
    const state = taskState(t, today);
    const row = el("div", `pc pc-task pc-task-${state}`);
    row.title = t.description ? `${t.title}\n\n${t.description}` : t.title;
    row.appendChild(el("span", "pc-task-box", state === "done" ? "✓" : state === "late" ? "!" : ""));
    row.appendChild(el("span", "pc-task-title", t.title));
    if (showDate && t.due_date) row.appendChild(el("span", "pc-task-date", PiyonDates.shortDate(t.due_date)));
    if (t.status) row.appendChild(el("span", "pc-task-status", t.status));
    return row;
  }

  // --- yapay zekâ görev önerisi ---

  /**
   * @param {object} item  {title, due_date, reason, planner_id}
   * @param {(btn) => Promise<void>} onAdd  Planner'a ekler; hata fırlatabilir
   */
  function proposal(item, { onAdd, showDate = true } = {}) {
    const c = shell("plan", "◆ Öneri", { meta: showDate && item.due_date ? PiyonDates.dayTitle(item.due_date) : "" });
    c.body.appendChild(el("div", "pc-plan-title", item.title));
    if (item.reason) c.body.appendChild(el("div", "pc-sub", item.reason));
    if (item.planner_id) {
      c.actions.appendChild(el("span", "pc-added", "Planner'da ✓"));
    } else if (onAdd) {
      const btn = el("button", "pill-btn pill-btn-accent pc-add", "Planner'a ekle");
      btn.type = "button";
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const ok = await runWith(btn, "ekleniyor…", () => onAdd(btn), c.error);
        if (ok) btn.replaceWith(el("span", "pc-added", "Planner'da ✓"));
      });
      c.actions.appendChild(btn);
    }
    return c.card;
  }

  /** Bilgi / yönlendirme kartı (ör. "Planner bağlı değil → Ayarlar"). */
  function hint(text, linkLabel = "", onClick = null) {
    const c = shell("info", "");
    c.head.remove();
    c.body.appendChild(el("span", "", text));
    if (linkLabel && onClick) c.body.appendChild(linkButton(linkLabel, onClick));
    return c.card;
  }

  return { el, linkButton, runWith, shell, statsText, log, ai, aiEmpty, note, task, taskState, proposal, hint };
})();
