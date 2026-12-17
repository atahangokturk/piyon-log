// Piyon Log - Günlük sayfasının üç görünümü.
//   Akış:  tek bir zaman çizgisi; yukarıda önceki 7 gün, ortada seçili
//          günün açık sayfası, aşağıda sonraki 7 gün ve plan
//   Hafta: hafta özeti (bölüm başı) + pazartesi–pazar zaman çizgisi
//   Ay:    defter takvimi + ay özeti; satır sonunda haftaya geçiş
// Her görünüm `(root, ctx)` alır; ctx, journal.js'in hazırladığı veridir
// (bkz. journal-parts.js başındaki açıklama, ayrıca ctx.data, ctx.anchor,
// ctx.day(date), ctx.plan, ctx.planStart, ctx.overview, ctx.setView).
// İlk açılışta gösterilecek yer `data-focus` ile işaretlenir.

const PiyonJournalViews = (() => {
  const { el } = PiyonCards;
  const P = PiyonJournalParts;
  const D = PiyonDates;

  const NODE_SIZES = [6, 8, 10, 12, 14]; // yoğunluk seviyesine göre düğüm çapı (px)
  const TRACE_CHARS = 280;
  const MAX_TASKS = 4;

  // --- zaman çizgisi ---

  /**
   * Dikey zaman çizgisi; her satır [tarih | çizgi + düğüm | içerik]:
   *   entry(day)          kısa gün (izi, görevleri, eksik metin bağlantıları)
   *   page(day)           açık gün sayfası; içeriğin kabını döner
   *   mark(key, title, sub, future)  bölüm başlığı (Geçmiş / Bugün / Gelecek)
   *   block(node, future) çizgi üzerinde tarihsiz blok (plan, görev listesi)
   */
  function timeline(ctx) {
    const element = el("div", "tl");

    function row(className, dateNode, body) {
      const r = el("div", `tl-row ${className}`);
      const rail = el("div", "tl-rail");
      rail.appendChild(el("span", "tl-node"));
      r.append(dateNode || el("div", "tl-date"), rail, body);
      element.appendChild(r);
      return r;
    }

    function dayRow(day, extraClass, body) {
      const classes = [extraClass];
      if (day.is_today) classes.push("tl-today");
      if (day.is_future) classes.push("tl-future");
      const r = row(classes.join(" "), dateNode(day, ctx), body);
      if (day.top_project) r.style.setProperty("--node", hashColor(day.top_project));
      r.style.setProperty("--size", `${NODE_SIZES[D.level(day.total_seconds)]}px`);
      return r;
    }

    return {
      element,
      entry(day) {
        const body = entryBody(day, ctx);
        const quiet = !day.is_future && !day.total_seconds && !day.note && !day.tasks.length;
        return dayRow(day, quiet ? "tl-entry tl-quiet" : "tl-entry", body);
      },
      page(day) {
        const body = el("div", "tl-body");
        const sheet = el("article", "jr-page");
        P.fullDay(sheet, day, ctx);
        body.appendChild(sheet);
        dayRow(day, "tl-open", body);
        return body;
      },
      mark(key, title, sub = "", future = false) {
        const body = el("div", "tl-body");
        body.appendChild(el("span", "tl-mark-title", title));
        if (sub) body.appendChild(el("span", "tl-mark-sub", sub));
        return row(`tl-mark tl-mark-${key}${future ? " tl-future" : ""}`, null, body);
      },
      block(node, future = false) {
        const body = el("div", "tl-body");
        body.appendChild(node);
        return row(`tl-block${future ? " tl-future" : ""}`, null, body);
      },
    };
  }

  /** Sol kenar: gün adı, gün numarası, ay. Tıklayınca gün açılır. */
  function dateNode(day, ctx) {
    const d = D.parse(day.date);
    const b = el("button", "tl-date");
    b.type = "button";
    b.title = `${D.dayTitle(day.date, ctx.today)} — günü aç`;
    b.append(
      el("span", "tl-wd", D.weekdayShort(day.date)),
      el("span", "tl-num", String(d.getDate())),
      el("span", "tl-mon", D.AYLAR[d.getMonth()].slice(0, 3))
    );
    b.addEventListener("click", () => ctx.openDay(day.date));
    return b;
  }

  const GLYPHS = { diary: "❦", ai: "✦", note: "✎" };

  /** Kısa günün içeriği: kayıt satırı, günün izi, görevler, eksik metin bağlantıları. */
  function entryBody(day, ctx) {
    const body = el("div", "tl-body");
    body.title = "Günü aç";
    body.addEventListener("click", (e) => {
      if (!e.target.closest("button, a")) ctx.openDay(day.date);
    });

    const meta = el("div", "tl-meta");
    meta.appendChild(el("span", "", day.is_future ? D.relativeDay(day.date, ctx.today) : PiyonCards.statsText(day)));
    if (day.top_project) meta.appendChild(P.projectChip(day.top_project));
    body.appendChild(meta);

    const trace = P.dayTrace(day, TRACE_CHARS);
    if (trace) {
      const t = el("p", `tl-trace tl-trace-${trace.kind}`);
      t.append(el("span", "tl-glyph", GLYPHS[trace.kind]), document.createTextNode(` ${trace.text}`));
      body.appendChild(t);
    }

    if (day.tasks.length) body.appendChild(taskLines(day.tasks, ctx));
    const life = P.lifeSummary(day);
    if (life) body.appendChild(el("div", "tl-life", life));

    const actions = entryActions(day, ctx);
    if (actions) body.appendChild(actions);
    return body;
  }

  function fmtTaskWorked(sec) {
    const m = Math.round((sec || 0) / 60);
    if (m < 1) return "";
    if (m < 60) return `${m} dk`;
    const h = Math.floor(m / 60);
    const rem = m % 60;
    return rem ? `${h} sa ${rem} dk` : `${h} sa`;
  }

  function taskLines(tasks, ctx) {
    const box = el("ul", "tl-tasks");
    const marks = { done: "✓", late: "!", open: "○" };
    for (const t of tasks.slice(0, MAX_TASKS)) {
      const state = PiyonCards.taskState(t, ctx.today);
      const li = el("li", `tl-task tl-task-${state}`);
      const check = el("button", "tl-task-check", marks[state]);
      check.type = "button";
      check.title = t.done ? "Tamamlanmadı olarak işaretle" : "Tamamlandı olarak işaretle";
      check.addEventListener("click", async (e) => {
        e.stopPropagation();
        check.disabled = true;
        try {
          await PiyonApi.updatePlannerTask(t.id, { done: !t.done });
          ctx.reload();
        } catch (err) {
          PiyonCards.toast(err.message);
          check.disabled = false;
        }
      });

      li.append(check, el("span", "tl-task-title", t.title));
      const worked = fmtTaskWorked(t.worked_seconds);
      if (worked) li.appendChild(el("span", "tl-task-worked", `⏱ ${worked}`));
      if (!t.done && ctx.plannerFull && typeof PiyonFocus !== "undefined") {
        const pomo = el("button", "tl-task-pomo", "🍅");
        pomo.type = "button";
        pomo.title = "Bu görev için 25 dk Pomodoro başlat";
        pomo.addEventListener("click", (e) => {
          e.stopPropagation();
          PiyonFocus.start({ taskId: t.id, taskTitle: t.title, mode: "pomo", duration: 25 });
        });
        li.appendChild(pomo);
      }

      li.title = "Görevi aç";
      li.addEventListener("click", (e) => {
        e.stopPropagation(); // günü açmasın
        if (e.target.closest("button")) return;
        PiyonTaskEditor.open(t.id, { onChanged: ctx.reload });
      });
      box.appendChild(li);
    }
    if (tasks.length > MAX_TASKS) box.appendChild(el("li", "tl-task tl-task-more", `+${tasks.length - MAX_TASKS} görev daha`));
    return box;
  }

  /** Eksik olanı yerinde yazdırma bağlantıları (günlük yazısı, özet) ya da "plan yaz". */
  function entryActions(day, ctx) {
    const box = el("div", "tl-actions");
    const error = el("div", "pc-error");
    error.hidden = true;
    const add = (cls, text, fn) => {
      const b = PiyonCards.linkButton(text, fn);
      b.classList.add(cls);
      box.appendChild(b);
    };
    if (day.is_future) {
      if (!day.note) add("tl-act-note", "＋ plan yaz", () => ctx.openDay(day.date));
    } else if (day.total_seconds && ctx.aiConfigured) {
      if (!day.diary) add("tl-act-diary", "❦ günlüğünü yaz", (b) => P.generate("diary", day.date, b, error, ctx, "yazılıyor…"));
      if (!day.ai) add("tl-act-ai", "✦ özetle", (b) => P.generate("day", day.date, b, error, ctx));
    }
    if (!box.children.length) return null;
    const wrap = el("div", "");
    wrap.append(box, error);
    return wrap;
  }

  // --- Akış: önceki 7 gün · seçili günün sayfası · sonraki 7 gün ---

  function flow(root, ctx) {
    const a = ctx.anchor;
    const tl = timeline(ctx);

    tl.mark("past", a <= ctx.today ? "Geçmiş" : "Önceki günler", "önceki 7 gün");
    for (let i = 7; i >= 1; i--) tl.entry(ctx.day(D.add(a, -i)));

    tl.mark("now", a === ctx.today ? "Bugün" : "Seçili gün").dataset.focus = "";
    const open = tl.page(ctx.day(a));
    if (ctx.overview && ctx.overview.overdue.length) {
      open.appendChild(
        P.taskGroup("Gecikmiş görevler", ctx.overview.overdue, ctx, {
          showDate: true,
          showFocus: true,
          showDefer: true,
          className: "jr-late",
        })
      );
    }

    const ahead = D.add(a, 1) > ctx.today;
    tl.mark("future", ahead ? "Gelecek" : "Sonraki günler", "sonraki 7 gün", ahead);
    if (ctx.planStart) tl.block(P.planSection(ctx.planStart, ctx.plan, ctx), true);
    for (let i = 1; i <= 7; i++) tl.entry(ctx.day(D.add(a, i)));
    if (ctx.overview && ctx.overview.undated.length) {
      tl.block(P.taskGroup("Tarihsiz görevler", ctx.overview.undated, ctx, { showFocus: true, showDefer: true }), true);
    }
    root.appendChild(tl.element);
  }

  // --- hafta ve ay özetleri: bölüm başı sayfası ---

  function periodIntro(kind, key, ctx) {
    const isWeek = kind === "week";
    const first = isWeek ? D.add(key, -6) : D.monthStart(key);
    const running = key >= ctx.today; // dönem henüz bitmedi
    const hasData = ctx.data.days.some((d) => d.total_seconds > 0);
    const card = P.summaryCard(kind, key, ctx.data.summaries[kind][key], ctx, {
      label: isWeek ? `✦ Hafta özeti · ${D.rangeTitle(first, key)}` : `✦ Ay özeti · ${D.monthTitle(key)}`,
      canRun: hasData && first <= ctx.today,
      buttonText: running
        ? isWeek ? "✦ Bu haftayı şimdiye kadar özetle" : "✦ Bu ayı şimdiye kadar özetle"
        : isWeek ? "✦ Haftayı özetle" : "✦ Ayı özetle",
      hint: isWeek
        ? "Günlük özetlerden ve kayıtlardan haftanın hikâyesini, en çok emek verilen işleri ve gelecek haftaya önerileri çıkarır."
        : "Ayın büyük resmi: projeler, ilerleme, alışkanlıklar ve gelecek aya dersler.",
    });
    if (!card) return null;
    const sheet = el("article", "jr-page jr-intro");
    sheet.appendChild(card);
    return sheet;
  }

  // --- Hafta ---

  function week(root, ctx) {
    const intro = periodIntro("week", D.sundayOf(ctx.anchor), ctx);
    if (intro) root.appendChild(intro);

    const tl = timeline(ctx);
    let planPlaced = !ctx.planStart;
    const placePlan = () => {
      tl.block(P.planSection(ctx.planStart, ctx.plan, ctx), true);
      planPlaced = true;
    };
    for (const day of ctx.data.days) {
      if (!planPlaced && day.is_future) placePlan(); // plan, gelecek günlerin başında
      tl.entry(day);
    }
    if (!planPlaced) placePlan();
    root.appendChild(tl.element);
  }

  // --- Ay ---

  function marks(day, today) {
    const parts = [];
    if (day.diary) parts.push(["❦", "jr-m-diary", "günlük yazısı var"]);
    if (day.ai) parts.push(["✦", "jr-m-ai", "özet var"]);
    if (day.note) parts.push(["✎", "jr-m-note", day.is_future ? "plan notu var" : "not var"]);
    if (day.tasks.length) {
      const late = day.tasks.some((t) => PiyonCards.taskState(t, today) === "late");
      const done = day.tasks.filter((t) => t.done).length;
      parts.push([`☐${done}/${day.tasks.length}`, late ? "jr-m-late" : "jr-m-task", `${day.tasks.length} görev, ${done} bitti`]);
    }
    return parts;
  }

  const FULL_DAY_SECONDS = 8 * 3600; // mürekkep çizgisinin dolduğu süre

  function monthCell(day, ctx) {
    const cell = el("button", "jr-mcell");
    cell.type = "button";
    if (day.is_today) cell.classList.add("jr-mcell-today");
    if (day.is_future) cell.classList.add("jr-mcell-future");
    if (day.top_project) cell.style.setProperty("--ink", hashColor(day.top_project));
    cell.style.setProperty("--fill", `${Math.min(100, Math.round((day.total_seconds / FULL_DAY_SECONDS) * 100))}%`);

    const top = el("div", "jr-mcell-top");
    top.appendChild(el("span", "jr-mcell-num", String(D.parse(day.date).getDate())));
    if (day.total_seconds) top.appendChild(el("span", "jr-mcell-hours", formatSure(day.total_seconds)));
    cell.appendChild(top);

    const trace = P.dayTrace(day, 80);
    if (trace) cell.appendChild(el("div", `jr-mcell-snippet jr-mcell-${trace.kind}`, trace.text));

    const markRow = el("div", "jr-mcell-marks");
    const titles = [D.dayTitle(day.date, ctx.today), PiyonCards.statsText(day)];
    for (const [text, cls, title] of marks(day, ctx.today)) {
      markRow.appendChild(el("span", cls, text));
      titles.push(title);
    }
    cell.appendChild(markRow);
    cell.title = titles.join("\n");
    cell.addEventListener("click", () => ctx.openDay(day.date));
    return cell;
  }

  function weekCell(monday, ctx) {
    const sunday = D.add(monday, 6);
    const has = !!ctx.data.summaries.week[sunday];
    const cell = el("button", `jr-mweek${has ? " jr-mweek-has" : ""}`, has ? "✦" : "›");
    cell.type = "button";
    cell.title = has ? "Hafta özeti var — haftaya git" : "Haftaya git";
    cell.addEventListener("click", () => ctx.setView("week", monday));
    return cell;
  }

  function month(root, ctx) {
    const intro = periodIntro("month", D.monthEnd(ctx.anchor), ctx);
    if (intro) root.appendChild(intro);

    const sheet = el("div", "jr-calendar");
    const heads = el("div", "jr-month jr-month-heads");
    for (const name of [...D.HAFTA_BASLIKLARI, ""]) heads.appendChild(el("div", "jr-mhead", name));

    const grid = el("div", "jr-month");
    const days = ctx.data.days;
    const offset = D.weekdayIndex(days[0].date);
    for (let i = 0; i < offset; i++) grid.appendChild(el("div", "jr-mblank"));
    days.forEach((day, i) => {
      grid.appendChild(monthCell(day, ctx));
      const col = (offset + i) % 7;
      if (col === 6 || i === days.length - 1) {
        for (let k = col + 1; k < 7; k++) grid.appendChild(el("div", "jr-mblank"));
        grid.appendChild(weekCell(D.mondayOf(day.date), ctx));
      }
    });
    sheet.append(heads, grid);
    root.appendChild(sheet);

    const legend = el("div", "jr-legend");
    legend.innerHTML =
      '<span class="jr-m-diary">❦ günlük</span><span class="jr-m-ai">✦ özet</span><span class="jr-m-note">✎ not / plan</span>' +
      '<span class="jr-m-task">☐ bitti/görev</span><span class="jr-m-late">☐ gecikmiş</span>' +
      '<span class="jr-legend-ink"><i></i> alttaki çizgi: o gün ne kadar çalıştığın, rengi en çok uğraştığın proje</span>';
    root.appendChild(legend);
  }

  return { flow, week, month };
})();
