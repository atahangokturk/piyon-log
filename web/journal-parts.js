// Piyon Log - Günlük sayfasının ortak parçaları.
// Görünümler (journal-views.js) ve gün çekmecesi (journal-day.js) bu
// parçalarla çizilir. Her parça bir `ctx` alır:
//   ctx.today, ctx.aiConfigured, ctx.plannerConnected, ctx.plannerError
//   ctx.reload()        veriyi yeniden çekip sahibini yeniden çizer
//   ctx.openDay(date)   gün çekmecesini açar
//   ctx.goSessions(date), ctx.goSettings()
//   ctx.track(editor)   (isteğe bağlı) açılan editörü sahibine bildirir

const PiyonJournalParts = (() => {
  const { el } = PiyonCards;
  const D = PiyonDates;

  // --- yapay zekâ özeti (gün / hafta / ay) ---

  /**
   * Özet varsa özet kartı, yoksa "özetle" düğmeli kart; yapay zekâ ayarlı
   * değilse Ayarlar'a yönlendiren bilgi kartı. Özetlenecek bir şey yoksa null.
   */
  function summaryCard(kind, date, report, ctx, o = {}) {
    const run = async (btn, errorEl) => {
      const ok = await PiyonCards.runWith(btn, "özetleniyor…", () => PiyonApi.summarize(kind, date), errorEl);
      if (ok) ctx.reload();
    };
    if (report) {
      return PiyonCards.ai(report, {
        label: o.label,
        compact: !!o.compact,
        onOpen: o.onOpen,
        onRegenerate: ctx.aiConfigured && !o.compact && o.canRun !== false ? run : null,
        onSaveEdit: o.compact ? null : (text) => PiyonApi.editReport(kind, date, text),
      });
    }
    if (!o.canRun) return null;
    if (!ctx.aiConfigured) {
      return o.compact ? null : PiyonCards.hint("Yapay zekâ henüz ayarlanmadı.", "Ayarlar →", ctx.goSettings);
    }
    return PiyonCards.aiEmpty({ label: o.label, buttonText: o.buttonText || "✦ Özetle", hint: o.hint, onRun: run });
  }

  function daySummaryCard(day, ctx, { compact = false } = {}) {
    return summaryCard("day", day.date, day.ai, ctx, {
      compact,
      label: compact ? "✦ Özet" : "✦ Yapay zekâ özeti",
      onOpen: () => ctx.openDay(day.date),
      canRun: !day.is_future && day.total_seconds > 0,
      buttonText: day.is_today ? "✦ Şimdiye kadarını özetle" : "✦ Bu günü özetle",
    });
  }

  // --- not / plan notu ---

  function noteLabel(day) {
    return day.is_future ? "✎ Plan / not" : "✎ Notum";
  }

  /** Düzenlenebilir not kartı (önizlemeyle başlar, tıklayınca editör açılır). */
  function noteEditorCard(day, ctx) {
    const c = PiyonCards.shell("note", noteLabel(day));
    const editor = PiyonEditor.create({
      value: day.note || "",
      preview: true,
      placeholder: day.is_future
        ? "Bu gün için planın, hedefin, hatırlatman…"
        : "Bugün aklında ne var? Ne öğrendin, ne takıldı, yarın ne yapacaksın…",
      emptyText: day.is_future ? "Plan yazmak için tıkla" : "Not yazmak için tıkla",
      onSave: async (text) => {
        await PiyonApi.saveJournalNote(day.date, text);
        day.note = text.trim() ? text : null;
        if (ctx.changed) ctx.changed();
      },
    });
    if (ctx.track) ctx.track(editor);
    c.body.appendChild(editor.element);
    return c.card;
  }

  // --- Piyon Planner görevleri ---

  function taskGroup(title, tasks, ctx, { showDate = false, className = "" } = {}) {
    const box = el("div", `jr-tasks ${className}`);
    if (title) box.appendChild(el("div", "jr-sub", `${title} (${tasks.length})`));
    for (const t of tasks) box.appendChild(PiyonCards.task(t, { today: ctx.today, showDate }));
    return box;
  }

  /** "Planner'a görev ekle" satırı: o güne tarihli görev oluşturur. */
  function taskAdder(date, ctx) {
    const form = el("form", "jr-adder");
    const input = el("input", "ai-input");
    input.placeholder = "＋ Planner'a görev ekle…";
    input.maxLength = 200;
    const btn = el("button", "pill-btn", "Ekle");
    btn.type = "submit";
    const error = el("div", "pc-error");
    error.hidden = true;
    form.append(input, btn, error);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const title = input.value.trim();
      if (!title) return;
      const ok = await PiyonCards.runWith(btn, "…", () => PiyonApi.addPlannerTask(title, date), error);
      if (ok) {
        input.value = "";
        ctx.reload();
      }
    });
    return form;
  }

  function plannerHint(ctx) {
    if (ctx.plannerError) return PiyonCards.hint(`Piyon Planner'a ulaşılamadı: ${ctx.plannerError}`, "Ayarlar →", ctx.goSettings);
    if (!ctx.plannerConnected) return PiyonCards.hint("Görevlerin burada görünsün diye Piyon Planner'ı bağla.", "Ayarlar →", ctx.goSettings);
    return null;
  }

  // --- bir günün tamamı (Bugün sütunu ve gün çekmecesi) ---

  function fullDay(container, day, ctx) {
    if (!day.is_future) {
      container.appendChild(PiyonCards.log(day, { onSessions: () => ctx.goSessions(day.date) }));
    }
    const summary = daySummaryCard(day, ctx);
    if (summary) container.appendChild(summary);
    container.appendChild(noteEditorCard(day, ctx));

    const tasks = el("div", "jr-planner");
    tasks.appendChild(el("div", "jr-sub", "☐ Piyon Planner"));
    const hint = plannerHint(ctx);
    if (hint) {
      tasks.appendChild(hint);
    } else {
      if (!day.tasks.length) tasks.appendChild(el("div", "jr-faint", "Bu güne tarihli görev yok."));
      for (const t of day.tasks) tasks.appendChild(PiyonCards.task(t, { today: ctx.today }));
      tasks.appendChild(taskAdder(day.date, ctx));
    }
    container.appendChild(tasks);
  }

  // --- listelerde kısa gün grubu (Geçmiş / Gelecek sütunları, hafta) ---

  function dayHead(day, ctx, { short = false } = {}) {
    const head = el("button", "jr-day-head");
    head.type = "button";
    head.title = "Günü aç";
    head.appendChild(el("span", "jr-day-title", short ? D.shortDay(day.date) : D.dayTitle(day.date, ctx.today)));
    const info = day.is_future
      ? day.tasks.length ? `${day.tasks.length} görev` : ""
      : day.total_seconds ? PiyonCards.statsText(day).split(" · ").filter((_, i) => i !== 1).join(" · ") : "kayıt yok";
    head.appendChild(el("span", "jr-day-info", info));
    head.addEventListener("click", () => ctx.openDay(day.date));
    return head;
  }

  /** Kısa kartlar: özet, not, görevler. Hiçbiri yoksa ince bir "boş" satırı. */
  function dayCards(day, ctx) {
    const box = el("div", "jr-day-cards");
    const summary = daySummaryCard(day, ctx, { compact: true });
    if (summary) box.appendChild(summary);
    if (day.note) box.appendChild(PiyonCards.note(day.note, { label: noteLabel(day), onOpen: () => ctx.openDay(day.date) }));
    for (const t of day.tasks) box.appendChild(PiyonCards.task(t, { today: ctx.today }));
    if (!box.children.length) {
      const empty = el("button", "jr-day-empty", day.is_future || day.is_today ? "＋ plan / not yaz" : "—");
      empty.type = "button";
      empty.addEventListener("click", () => ctx.openDay(day.date));
      box.appendChild(empty);
    }
    return box;
  }

  function dayGroup(day, ctx, opts = {}) {
    const g = el("div", "jr-day");
    if (day.is_today) g.classList.add("jr-day-today");
    if (day.is_future) g.classList.add("jr-day-future");
    if (day.top_project) g.style.setProperty("--day-color", hashColor(day.top_project));
    g.append(dayHead(day, ctx, opts), dayCards(day, ctx));
    return g;
  }

  // --- yapay zekâ planı (gelecek 7 gün) ---

  function planSection(start, plan, ctx) {
    const title = `◆ Plan · ${D.rangeTitle(start, D.add(start, 6))}`;
    const run = async (btn, errorEl) => {
      const ok = await PiyonCards.runWith(btn, "planlanıyor…", () => PiyonApi.makePlan(start), errorEl);
      if (ok) ctx.reload();
    };
    if (!plan) {
      if (!ctx.aiConfigured) return PiyonCards.hint("Plan önerisi için yapay zekâyı ayarla.", "Ayarlar →", ctx.goSettings);
      return PiyonCards.aiEmpty({
        label: title,
        buttonText: "◆ Bu 7 günü planla",
        hint: "Son özetlerinden, notlarından, hafızasından ve Planner görevlerinden yola çıkar; önerdiği görevleri tek tıkla Planner'a eklersin.",
        onRun: run,
      });
    }
    const c = PiyonCards.shell("planbox", title, { meta: plan.model || "" });
    if (ctx.aiConfigured) c.actions.appendChild(PiyonCards.linkButton("yeniden planla", (btn) => run(btn, c.error)));
    const data = plan.plan || {};
    if (data.overview) {
      const overview = el("div", "md-body");
      overview.innerHTML = PiyonMarkdown.render(data.overview);
      c.body.appendChild(overview);
    }
    (data.tasks || []).forEach((item, index) => {
      c.body.appendChild(
        PiyonCards.proposal(item, {
          onAdd: ctx.plannerConnected
            ? async () => {
                await PiyonApi.addPlanTask(start, index);
                ctx.reload();
              }
            : null,
        })
      );
    });
    if (!ctx.plannerConnected && (data.tasks || []).length) {
      c.body.appendChild(PiyonCards.hint("Önerileri tek tıkla eklemek için Piyon Planner'ı bağla.", "Ayarlar →", ctx.goSettings));
    }
    return c.card;
  }

  return { summaryCard, daySummaryCard, noteEditorCard, taskGroup, taskAdder, plannerHint, fullDay, dayHead, dayCards, dayGroup, planSection };
})();
