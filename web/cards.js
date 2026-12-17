// Piyon Log - kart tipleri.
// Günlük ve Sohbet sayfaları aynı kartları kullanır; her tipin kendi rengi
// ve simgesi vardır:
//   yapay zekâ (✦)   gün / hafta / ay özeti
//   günlük (❦)       günlük yazısı: kullanıcının ağzından, yazdıklarından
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
  function shell(type, label, { meta = "" } = {}) {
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
    return { card, head, actions, body, error };
  }

  // --- kayıt ---

  /** "3 sa 20 dk · 14 oturum · odak %62" */
  function statsText(day) {
    if (!day.total_seconds) return day.is_future ? "henüz gelmedi" : "kayıt yok";
    const focus = Math.round((day.focus_seconds / day.total_seconds) * 100);
    return `${formatSure(day.total_seconds)} · ${day.session_count} oturum · odak %${focus}`;
  }

  // --- yapay zekâ özeti ---

  /**
   * Yapay zekâ metni kartı (özet ya da günlük yazısı).
   * @param {object} report   {content, model, created_at, edited_at}
   * @param {object} o
   * @param {string} [o.type]           kart tipi: "ai" (özet) ya da "diary"
   * @param {string} [o.label]
   * @param {(btn, errorEl) => Promise} [o.onRegenerate]
   * @param {(text) => Promise<object>} [o.onSaveEdit]  düzenleme kaydı; yeni raporu döner
   * @param {string} [o.confirmIfEdited] elle düzeltilmiş metin yeniden üretilmeden önce sorulacak soru
   */
  function ai(report, o = {}) {
    let edited = !!report.edited_at;
    const meta = () => [report.model, edited ? "düzeltildi" : ""].filter(Boolean).join(" · ");
    const c = shell(o.type || "ai", o.label || "✦ Yapay zekâ özeti", { meta: meta() });
    let content = report.content;
    const renderBody = () => {
      c.body.innerHTML = "";
      const body = el("div", "md-body");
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
              edited = true;
              const metaEl = c.head.querySelector(".pc-meta");
              if (metaEl) metaEl.textContent = meta();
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
      c.actions.appendChild(
        linkButton("yeniden oluştur", (btn) => {
          if (edited && o.confirmIfEdited && !confirm(o.confirmIfEdited)) return;
          o.onRegenerate(btn, c.error, c.body);
        })
      );
    }
    return c.card;
  }

  /** Henüz özet yoksa: tek düğmeli, kesik çizgili kart. */
  function aiEmpty({ type = "ai", label, buttonText, hint = "", onRun }) {
    const c = shell(`${type} pc-empty`, label || "✦ Yapay zekâ özeti");
    const btn = el("button", "pill-btn pill-btn-accent", buttonText);
    btn.type = "button";
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      onRun(btn, c.error, c.body);
    });
    c.body.appendChild(btn);
    if (hint) c.body.appendChild(el("div", "pc-sub", hint));
    return c.card;
  }

  // --- Piyon Planner görevi ---

  function taskState(task, today) {
    if (task.done) return "done";
    if (task.due_date && today && task.due_date < today) return "late";
    return "open";
  }

  function fmtWorkedShort(sec) {
    const m = Math.round((sec || 0) / 60);
    if (m < 1) return "";
    if (m < 60) return `${m} dk`;
    const h = Math.floor(m / 60);
    const rem = m % 60;
    return rem ? `${h} sa ${rem} dk` : `${h} sa`;
  }

  /**
   * Görev satırı: kutucuk tamamlar / geri alır, satıra tıklamak görev penceresini
   * açar (PiyonTaskEditor). Açıklamanın düz metni (t.preview) altında görünür.
   * İsteğe bağlı olarak çalışma süresi (⏱), hızlı Pomodoro (🍅) ve yarına
   * erteleme (→ yarın) düğmeleri eklenir.
   * @param {() => void} [onChanged]  görev değişince (sayfayı yenilemek için)
   */
  function task(
    t,
    { today = null, showDate = false, showFocus = false, showDefer = false, fullAccess = false, onChanged = null } = {}
  ) {
    const state = taskState(t, today);
    const row = el("div", `pc pc-task pc-task-${state}`);
    row.tabIndex = 0;
    row.title = "Görevi aç";

    const box = el("button", "pc-task-box", state === "done" ? "✓" : state === "late" ? "!" : "");
    box.type = "button";
    box.title = t.done ? "Tamamlanmadı olarak işaretle" : "Tamamlandı olarak işaretle";
    box.addEventListener("click", async (e) => {
      e.stopPropagation();
      box.disabled = true;
      try {
        await PiyonApi.updatePlannerTask(t.id, { done: !t.done });
        if (onChanged) onChanged();
      } catch (err) {
        toast(err.message);
        box.disabled = false;
      }
    });

    const main = el("div", "pc-task-main");
    main.appendChild(el("span", "pc-task-title", t.title));
    if (t.preview) main.appendChild(el("span", "pc-task-preview", t.preview));
    row.append(box, main);

    const worked = fmtWorkedShort(t.worked_seconds);
    if (worked) row.appendChild(el("span", "pc-task-worked", `⏱ ${worked}`));
    if (showDate && t.due_date) row.appendChild(el("span", "pc-task-date", PiyonDates.shortDate(t.due_date)));
    if (t.status) row.appendChild(el("span", "pc-task-status", t.status));

    if (!t.done && fullAccess && (showFocus || showDefer)) {
      const quick = el("span", "pc-task-quick");
      if (showFocus && typeof PiyonFocus !== "undefined") {
        const pomo = el("button", "pc-task-act", "🍅");
        pomo.type = "button";
        pomo.title = "Bu görev için 25 dk Pomodoro başlat";
        pomo.addEventListener("click", (e) => {
          e.stopPropagation();
          PiyonFocus.start({ taskId: t.id, taskTitle: t.title, mode: "pomo", duration: 25 });
        });
        quick.appendChild(pomo);
      }
      if (showDefer && today && t.due_date !== PiyonDates.add(today, 1)) {
        const defer = el("button", "pc-task-act pc-task-defer", "→ yarın");
        defer.type = "button";
        defer.title = "Görevi yarına ertele";
        defer.addEventListener("click", async (e) => {
          e.stopPropagation();
          defer.disabled = true;
          try {
            await PiyonApi.updatePlannerTask(t.id, { due_date: PiyonDates.add(today, 1) });
            toast(`"${t.title}" yarına ertelendi →`);
            if (onChanged) onChanged();
          } catch (err) {
            toast(err.message);
            defer.disabled = false;
          }
        });
        quick.appendChild(defer);
      }
      if (quick.children.length) row.appendChild(quick);
    }

    const openTask = () => PiyonTaskEditor.open(t.id, { onChanged });
    row.addEventListener("click", openTask);
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.target === row) openTask();
    });
    return row;
  }

  // --- kısa bildirim ---

  let toastTimer = null;

  /** Ekranın altında birkaç saniye görünen kısa mesaj (ör. bir işlem yapılamadı). */
  function toast(message) {
    let box = document.querySelector(".pc-toast");
    if (!box) {
      box = el("div", "pc-toast");
      box.setAttribute("role", "status");
      document.body.appendChild(box);
    }
    box.textContent = message;
    box.classList.add("pc-toast-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => box.classList.remove("pc-toast-on"), 5000);
  }

  // --- yapay zekâ görev önerisi ---

  /**
   * @param {object} item  {title, due_date, reason, planner_id}
   * @param {(btn) => Promise<void>} onAdd  Planner'a ekler; hata fırlatabilir
   */
  // Öneri türleri (bkz. chat.py): türü olmayan eski öneriler görev eklemedir.
  const PROPOSAL_KINDS = {
    task_create: { label: "◆ Öneri", action: "Planner'a ekle", busy: "ekleniyor…", done: "Planner'da ✓" },
    task_update: { label: "✎ Görev değişikliği", action: "Uygula", busy: "uygulanıyor…", done: "Uygulandı ✓" },
    task_delete: { label: "✕ Görevi sil", action: "Sil", busy: "siliniyor…", done: "Silindi ✓", confirm: true },
    habit_log: { label: "✓ Alışkanlık", action: "Uygula", busy: "işaretleniyor…", done: "İşaretlendi ✓" },
    money_add: { label: "₺ Para kaydı", action: "Kaydet", busy: "kaydediliyor…", done: "Kaydedildi ✓" },
    focus_start: { label: "🍅 Pomodoro", action: "Başlat", busy: "başlatılıyor…", done: "Başlatıldı ✓" },
  };

  function proposalApplied(item) {
    return !!(item.applied || item.planner_id);
  }

  /** Yapay zekânın önerisi; onApply verilirse tek tıkla uygulanır (Planner'a ekle / Uygula). */
  function proposal(item, { onApply, showDate = true } = {}) {
    const kind = PROPOSAL_KINDS[item.kind] || PROPOSAL_KINDS.task_create;
    const isCreate = kind === PROPOSAL_KINDS.task_create;
    const meta = isCreate && showDate && item.due_date ? PiyonDates.dayTitle(item.due_date) : "";
    const c = shell("plan", kind.label, { meta });
    c.card.classList.add(`pc-proposal-${item.kind || "task_create"}`);
    c.body.appendChild(el("div", "pc-plan-title", isCreate ? item.title : item.summary));
    if (item.reason) c.body.appendChild(el("div", "pc-sub", item.reason));
    if (proposalApplied(item)) {
      c.actions.appendChild(el("span", "pc-added", kind.done));
    } else if (onApply) {
      const btn = el("button", "pill-btn pill-btn-accent pc-add", kind.action);
      btn.type = "button";
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        if (kind.confirm && !confirm(`${item.summary}?\n\nGörev Piyon Planner'dan da silinir.`)) return;
        const ok = await runWith(btn, kind.busy, () => onApply(btn), c.error);
        if (ok) btn.replaceWith(el("span", "pc-added", kind.done));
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

  return { el, linkButton, runWith, shell, statsText, ai, aiEmpty, task, taskState, toast, proposal, proposalApplied, hint };
})();
