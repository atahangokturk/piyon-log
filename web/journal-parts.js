// Piyon Log - Günlük sayfasının ortak parçaları.
// Görünümler (journal-views.js) ve gün çekmecesi (journal-day.js) bu
// parçalarla çizilir. Her parça bir `ctx` alır:
//   ctx.today, ctx.aiConfigured, ctx.plannerConnected, ctx.plannerError
//   ctx.diarySources    günlük yazısı için seçili yazı kaynağı sayısı
//   ctx.reload()        veriyi yeniden çekip sahibini yeniden çizer
//   ctx.openDay(date)   gün çekmecesini açar
//   ctx.goSessions(date), ctx.goSettings()
//   ctx.track(editor)   (isteğe bağlı) açılan editörü sahibine bildirir

const PiyonJournalParts = (() => {
  const { el } = PiyonCards;
  const D = PiyonDates;

  // --- yapay zekâ metinleri: özet (gün / hafta / ay) ve günlük yazısı ---

  /** Yapay zekâya bir metin yazdırır (canlı akışla); bitince sahibini yeniden çizer. */
  async function generate(kind, date, btn, errorEl, ctx, busyText = "özetleniyor…", bodyEl = null) {
    let streamBox = null;
    let savedNodes = null;
    let statusEl = null;
    let thinkWrap = null;
    let thinkBody = null;
    let outEl = null;
    let acc = "";
    let thinkAcc = "";

    if (bodyEl) {
      savedNodes = Array.from(bodyEl.childNodes);
      const isEmptyCard = bodyEl.contains(btn);
      streamBox = el("div", "ai-stream-box");
      statusEl = el("div", "ai-stream-status", busyText);
      thinkWrap = el("details", "ai-stream-think");
      thinkWrap.open = true;
      thinkWrap.hidden = true;
      thinkWrap.appendChild(el("summary", "", "Düşünce süreci"));
      thinkBody = el("pre", "ai-stream-think-body");
      thinkWrap.appendChild(thinkBody);
      outEl = el("div", "md-body ai-streaming");
      outEl.hidden = true;
      streamBox.append(statusEl, thinkWrap, outEl);
      if (isEmptyCard) {
        bodyEl.appendChild(streamBox);
      } else {
        bodyEl.innerHTML = "";
        bodyEl.appendChild(streamBox);
      }
    }

    const ok = await PiyonCards.runWith(
      btn,
      busyText,
      () =>
        PiyonApi.generateReportStream(kind, date, (ev) => {
          if (!streamBox) return;
          if (ev.type === "status") {
            statusEl.hidden = false;
            statusEl.textContent = ev.text || busyText;
          } else if (ev.type === "think" && ev.text) {
            thinkAcc += ev.text;
            thinkWrap.hidden = false;
            thinkBody.textContent = thinkAcc;
            thinkBody.scrollTop = thinkBody.scrollHeight;
          } else if (ev.type === "delta" && ev.text) {
            acc += ev.text;
            statusEl.hidden = true;
            if (thinkAcc) thinkWrap.open = false;
            outEl.hidden = false;
            outEl.innerHTML = PiyonMarkdown.render(acc);
          }
        }),
      errorEl
    );
    if (ok) {
      ctx.reload();
    } else if (bodyEl && streamBox) {
      streamBox.remove();
      if (!bodyEl.childNodes.length && savedNodes) {
        for (const n of savedNodes) bodyEl.appendChild(n);
      }
    }
  }

  /**
   * Metin varsa kartı, yoksa "özetle / yaz" düğmeli kart; yapay zekâ ayarlı
   * değilse Ayarlar'a yönlendiren bilgi kartı. Üretilecek bir şey yoksa null.
   * kind: day | week | month | diary; o.type kartın tipi ("ai" ya da "diary").
   */
  function summaryCard(kind, date, report, ctx, o = {}) {
    const run = (btn, errorEl, bodyEl) => generate(kind, date, btn, errorEl, ctx, o.busyText, bodyEl);
    if (report) {
      return PiyonCards.ai(report, {
        type: o.type,
        label: o.label,
        onRegenerate: ctx.aiConfigured && o.canRun !== false ? run : null,
        onSaveEdit: (text) => PiyonApi.editReport(kind, date, text),
        confirmIfEdited: "Bu metni elle düzelttin. Silinip yerine yenisi yazılsın mı?",
      });
    }
    if (!o.canRun) return null;
    if (!ctx.aiConfigured) return PiyonCards.hint("Yapay zekâ henüz ayarlanmadı.", "Ayarlar →", ctx.goSettings);
    return PiyonCards.aiEmpty({ type: o.type, label: o.label, buttonText: o.buttonText || "✦ Özetle", hint: o.hint, onRun: run });
  }

  function daySummaryCard(day, ctx) {
    return summaryCard("day", day.date, day.ai, ctx, {
      label: "✦ Yapay zekâ özeti",
      canRun: !day.is_future && day.total_seconds > 0,
      buttonText: day.is_today ? "✦ Şimdiye kadarını özetle" : "✦ Bu günü özetle",
    });
  }

  /**
   * Günlük yazısı: kullanıcının ağzından, günün kaydından ve seçtiği
   * yerlerde (WhatsApp, Telegram, notları…) kendi yazdıklarından.
   */
  function diaryCard(day, ctx) {
    const card = summaryCard("diary", day.date, day.diary, ctx, {
      type: "diary",
      label: "❦ Günlük yazım",
      busyText: "yazılıyor…",
      canRun: !day.is_future && day.total_seconds > 0,
      buttonText: day.is_today ? "❦ Bugünün günlüğünü yaz" : "❦ Bu günün günlüğünü yaz",
      hint: ctx.diarySources
        ? "Günün kaydından ve seçtiğin yerlerde yazdıklarından, senin ağzından bir günlük yazısı çıkarır: gün nasıl geçti, ne düşündün, ne hissettin. Düzeltip saklarsın."
        : "Şimdilik yalnızca günün kaydından yazar. Düşüncelerini ve duygularını da katması için yazdığın yerleri (WhatsApp, Telegram…) seç:",
    });
    if (card && !day.diary && !ctx.diarySources && ctx.aiConfigured) {
      card.querySelector(".pc-body").appendChild(PiyonCards.linkButton("Ayarlar →", ctx.goSettings));
    }
    return card;
  }

  /**
   * Listelerde günün izi: günlük yazısı, yoksa özet, yoksa not; düz metin.
   * Başlık, tablo ve ayraç satırları atılır (kısa metinde okunmazlar).
   */
  function dayTrace(day, n) {
    const text = (md) => PiyonMarkdown.plain(md.replace(/^\s*(#|\||-{3,}|\*{3,}).*$/gm, ""), n);
    if (day.diary) return { kind: "diary", text: text(day.diary.content) };
    if (day.ai) return { kind: "ai", text: text(day.ai.content) };
    if (day.note) return { kind: "note", text: text(day.note) };
    return null;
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

  function taskGroup(title, tasks, ctx, { showDate = false, showFocus = false, showDefer = false, className = "" } = {}) {
    const box = el("div", `jr-tasks ${className}`);
    if (title) box.appendChild(el("div", "jr-sub", `${title} (${tasks.length})`));
    for (const t of tasks) {
      box.appendChild(
        PiyonCards.task(t, {
          today: ctx.today,
          showDate,
          showFocus,
          showDefer,
          fullAccess: ctx.plannerFull,
          onChanged: ctx.reload,
        })
      );
    }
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

  function dayTasks(day, ctx) {
    const box = el("div", "jr-planner");
    const subRow = el("div", "jr-sub hp-jr-head");
    subRow.appendChild(el("span", "", "☐ Piyon Planner"));
    const rightActs = el("span", "hp-header-right");
    if (day.is_today && ctx.plannerFull && typeof setPage === "function") {
      rightActs.appendChild(PiyonCards.linkButton("🍅 odak", () => setPage("focus"), "Odak ekranını aç"));
    }
    if (!day.is_future && ctx.aiConfigured && ctx.plannerConnected) {
      rightActs.appendChild(
        PiyonCards.linkButton("🌙 günü kapat", () => PiyonDayClose.open(day.date, { onChanged: ctx.reload }))
      );
    }
    if (rightActs.children.length) subRow.appendChild(rightActs);
    box.appendChild(subRow);
    const hint = plannerHint(ctx);
    if (hint) {
      box.appendChild(hint);
      return box;
    }
    if (!day.tasks.length) box.appendChild(el("div", "jr-faint", "Bu güne tarihli görev yok."));
    for (const t of day.tasks) {
      box.appendChild(
        PiyonCards.task(t, {
          today: ctx.today,
          showFocus: !day.is_future,
          showDefer: !day.is_future,
          fullAccess: ctx.plannerFull,
          onChanged: ctx.reload,
        })
      );
    }
    box.appendChild(taskAdder(day.date, ctx));
    return box;
  }

  // --- Planner'dan: odak, alışkanlıklar, para (tam izinli bağlantıda) ---

  /** Günlük ve gün çekmecesi bağlamlarının ortak Planner alanları. */
  function plannerContext(planner) {
    return {
      plannerConnected: planner.connected && !planner.error,
      plannerError: planner.error,
      plannerFull: !!planner.full_access,
      plannerNeedsReconnect: !!planner.needs_reconnect,
      plannerExtrasError: planner.extras_error || null,
    };
  }

  function minutesText(minutes) {
    const m = Math.round(minutes || 0);
    if (m < 60) return `${m} dk`;
    return m % 60 ? `${Math.floor(m / 60)} sa ${m % 60} dk` : `${m / 60} sa`;
  }

  function moneyText(amount, currency) {
    try {
      return new Intl.NumberFormat("tr-TR", { style: "currency", currency: currency || "TRY" }).format(amount);
    } catch (e) {
      return `${amount.toLocaleString("tr-TR")} ${currency || ""}`.trim();
    }
  }

  /** Zaman çizgisindeki kısa satır: "🍅 50 dk · ✓ 2/4 alışkanlık · −250 ₺". */
  function lifeSummary(day) {
    const parts = [];
    if (day.focus && day.focus.minutes) parts.push(`🍅 ${minutesText(day.focus.minutes)}`);
    if (day.habits && day.habits.length) {
      parts.push(`✓ ${day.habits.filter((h) => h.done).length}/${day.habits.length} alışkanlık`);
    }
    if (day.money) {
      if (day.money.expense) parts.push(`−${moneyText(day.money.expense, day.money.currency)}`);
      if (day.money.income) parts.push(`+${moneyText(day.money.income, day.money.currency)}`);
    }
    return parts.join(" · ");
  }

  function focusPart(day) {
    if (!day.focus || !day.focus.sessions) return el("div", "jr-faint", "🍅 Bu gün Planner'da pomodoro yok.");
    const f = day.focus;
    const names = [...new Set((f.task_sessions || []).map((s) => s.taskName).filter(Boolean))];
    const line = el("div", "jr-life-line");
    line.append(
      el("span", "jr-life-mark", "🍅"),
      el("span", "", `${f.completed_sessions} pomodoro · ${minutesText(f.minutes)}${names.length ? ` — ${names.join(", ")}` : ""}`)
    );
    return line;
  }

  function habitsPart(day, ctx) {
    const list = el("div", "jr-habits");
    for (const h of day.habits) {
      const item = el("button", `jr-habit${h.done ? " jr-habit-done" : ""}`);
      item.type = "button";
      item.title = h.done ? "İşareti kaldır" : "Yapıldı olarak işaretle";
      if (h.color) item.style.setProperty("--habit", h.color);
      const progress = h.target > 1 ? ` ${h.value}/${h.target}${h.unit ? ` ${h.unit}` : ""}` : "";
      item.append(el("span", "jr-habit-box", h.done ? "✓" : ""), el("span", "", `${h.name}${progress}`));
      item.addEventListener("click", async () => {
        item.disabled = true;
        try {
          await PiyonApi.logPlannerHabit(h.id, day.date, !h.done);
          ctx.reload();
        } catch (e) {
          PiyonCards.toast(e.message);
          item.disabled = false;
        }
      });
      list.appendChild(item);
    }
    return list;
  }

  function moneyPart(day, ctx) {
    const box = el("div", "jr-money");
    const money = day.money;
    for (const tx of (money && money.items) || []) {
      const row = el("div", `jr-money-row jr-money-${tx.type}`);
      const sign = tx.type === "income" ? "+" : "−";
      row.append(
        el("span", "jr-money-amount", `${sign}${moneyText(tx.amount, money.currency)}`),
        el("span", "jr-money-desc", [tx.categoryLabel, tx.description].filter(Boolean).join(" — "))
      );
      const del = el("button", "jr-money-del", "✕");
      del.type = "button";
      del.title = "İşlemi sil";
      del.addEventListener("click", async () => {
        if (!confirm("Bu işlem Piyon Planner'dan da silinsin mi?")) return;
        try {
          await PiyonApi.deletePlannerMoney(tx.id);
          ctx.reload();
        } catch (e) {
          PiyonCards.toast(e.message);
        }
      });
      row.appendChild(del);
      box.appendChild(row);
    }

    // hızlı ekleme: gider / gelir, tutar, açıklama
    const form = el("form", "jr-adder jr-money-form");
    const type = el("select", "te-select");
    [["expense", "Gider"], ["income", "Gelir"]].forEach(([v, label]) => {
      const o = el("option", "", label);
      o.value = v;
      type.appendChild(o);
    });
    const amount = el("input", "ai-input jr-money-input");
    amount.type = "number";
    amount.min = "0";
    amount.step = "0.01";
    amount.placeholder = "Tutar";
    const desc = el("input", "ai-input");
    desc.placeholder = "Açıklama (isteğe bağlı)";
    desc.maxLength = 300;
    const btn = el("button", "pill-btn", "Ekle");
    btn.type = "submit";
    const error = el("div", "pc-error");
    error.hidden = true;
    form.append(type, amount, desc, btn, error);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!(Number(amount.value) > 0)) {
        amount.focus();
        return;
      }
      const ok = await PiyonCards.runWith(
        btn,
        "…",
        () => PiyonApi.addPlannerMoney({ type: type.value, amount: Number(amount.value), date: day.date, description: desc.value }),
        error
      );
      if (ok) ctx.reload();
    });
    box.appendChild(form);
    return box;
  }

  function dayLife(day, ctx) {
    if (!ctx.plannerConnected) return null;
    if (!ctx.plannerFull) {
      if (!ctx.plannerNeedsReconnect || day.is_future) return null;
      return PiyonCards.hint(
        "Planner'daki odak, alışkanlık ve para kayıtların da burada görünsün; görevleri buradan düzenleyebilesin diye Planner'a yeni izinlerle bağlan.",
        "Ayarlar →",
        ctx.goSettings
      );
    }
    if (day.is_future) return null;
    const box = el("div", "jr-life");
    box.appendChild(el("div", "jr-sub", "◷ Planner'dan: odak, alışkanlık, para"));
    if (ctx.plannerExtrasError) {
      box.appendChild(el("div", "pc-error", ctx.plannerExtrasError));
      return box;
    }
    box.appendChild(focusPart(day));
    if (day.habits && day.habits.length) box.appendChild(habitsPart(day, ctx));
    box.appendChild(moneyPart(day, ctx));
    return box;
  }

  // --- günün sayfası (Akış'ta açık gün ve gün çekmecesi) ---

  /** Sayfa başı: büyük gün numarası, ay ve gün adı, kaydın kısa dökümü. */
  function pageHead(day, ctx) {
    const d = D.parse(day.date);
    const head = el("header", "jr-page-head");
    head.appendChild(el("div", "jr-page-num", String(d.getDate())));

    const titles = el("div", "jr-page-titles");
    titles.appendChild(el("div", "jr-page-month", `${D.AYLAR[d.getMonth()]} ${d.getFullYear()}`));
    titles.appendChild(el("div", "jr-page-weekday", `${D.weekdayName(day.date)} · ${D.relativeDay(day.date, ctx.today)}`));
    head.appendChild(titles);

    const stats = el("div", "jr-page-stats");
    if (!day.is_future) stats.appendChild(el("div", "", PiyonCards.statsText(day)));
    const row = el("div", "jr-page-statrow");
    if (day.top_project) row.appendChild(projectChip(day.top_project));
    if (day.total_seconds) row.appendChild(PiyonCards.linkButton("oturumlar →", () => ctx.goSessions(day.date)));
    if (row.children.length) stats.appendChild(row);
    head.appendChild(stats);
    return head;
  }

  function projectChip(name) {
    const chip = el("span", "jr-chip", name);
    chip.style.setProperty("--chip", hashColor(name));
    return chip;
  }

  /** Bir günün tamamı: sayfa başı, günlük yazısı, özet, not, görevler. */
  function fullDay(container, day, ctx) {
    container.appendChild(pageHead(day, ctx));
    for (const part of [diaryCard(day, ctx), daySummaryCard(day, ctx), noteEditorCard(day, ctx), dayTasks(day, ctx), dayLife(day, ctx)]) {
      if (part) container.appendChild(part);
    }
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
          onApply: ctx.plannerConnected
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

  return {
    generate, summaryCard, diaryCard, daySummaryCard, dayTrace, noteLabel, noteEditorCard,
    taskGroup, taskAdder, plannerHint, plannerContext, lifeSummary, projectChip, pageHead, fullDay, planSection,
  };
})();
