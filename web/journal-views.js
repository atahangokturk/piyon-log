// Piyon Log - Günlük sayfasının üç görünümü.
//   Sütunlar: Geçmiş | Bugün | Gelecek  (seçili günün 7 gün öncesi ve sonrası)
//   Hafta:    pazartesi–pazar yedi sütun + hafta özeti + plan
//   Ay:       ay takvimi + ay özeti; satır sonunda hafta özetine geçiş
// Her görünüm `(root, ctx)` alır; ctx, journal.js'in hazırladığı veridir
// (bkz. journal-parts.js başındaki açıklama, ayrıca ctx.data, ctx.anchor,
// ctx.day(date), ctx.plan, ctx.planStart, ctx.overview, ctx.setView).

const PiyonJournalViews = (() => {
  const { el } = PiyonCards;
  const P = PiyonJournalParts;
  const D = PiyonDates;

  function column(key, title, subtitle) {
    const col = el("section", `jr-col jr-col-${key}`);
    const head = el("header", "jr-col-head");
    head.append(el("span", "jr-col-title", title), el("span", "jr-col-sub", subtitle));
    const body = el("div", "jr-col-body");
    body.dataset.scroll = `col-${key}`;
    col.append(head, body);
    return { col, body };
  }

  // --- Sütunlar: Geçmiş | Bugün | Gelecek ---

  function columns(root, ctx) {
    const a = ctx.anchor;
    const isToday = a === ctx.today;
    const grid = el("div", "jr-columns");
    const past = column("past", "Geçmiş", "önceki 7 gün");
    const now = column("now", isToday ? "Bugün" : "Seçili gün", D.dayTitle(a));
    const future = column("future", "Gelecek", "sonraki 7 gün");

    for (let i = 1; i <= 7; i++) past.body.appendChild(P.dayGroup(ctx.day(D.add(a, -i)), ctx));

    P.fullDay(now.body, ctx.day(a), ctx);
    if (ctx.overview && ctx.overview.overdue.length) {
      now.body.appendChild(P.taskGroup("Gecikmiş görevler", ctx.overview.overdue, ctx, { showDate: true, className: "jr-late" }));
    }

    if (ctx.planStart) future.body.appendChild(P.planSection(ctx.planStart, ctx.plan, ctx));
    for (let i = 1; i <= 7; i++) future.body.appendChild(P.dayGroup(ctx.day(D.add(a, i)), ctx));
    if (ctx.overview && ctx.overview.undated.length) {
      future.body.appendChild(P.taskGroup("Tarihsiz görevler", ctx.overview.undated, ctx));
    }

    grid.append(past.col, now.col, future.col);
    root.appendChild(grid);
  }

  // --- hafta ve ay özetleri ---

  function periodSummary(kind, key, ctx) {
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
    if (card) card.classList.add("pc-wide");
    return card;
  }

  // --- Hafta ---

  function week(root, ctx) {
    const sunday = D.sundayOf(ctx.anchor);
    const top = el("div", "jr-top");
    const summary = periodSummary("week", sunday, ctx);
    if (summary) top.appendChild(summary);
    if (ctx.planStart) top.appendChild(P.planSection(ctx.planStart, ctx.plan, ctx));
    if (top.children.length) root.appendChild(top);

    const maxSeconds = Math.max(3600, ...ctx.data.days.map((d) => d.total_seconds));
    const grid = el("div", "jr-week");
    for (const day of ctx.data.days) {
      const col = el("section", "jr-wcol");
      if (day.is_today) col.classList.add("jr-wcol-today");
      if (day.is_future) col.classList.add("jr-wcol-future");
      if (day.top_project) col.style.setProperty("--day-color", hashColor(day.top_project));
      const head = P.dayHead(day, ctx, { short: true });
      const bar = el("span", "jr-wbar");
      bar.style.setProperty("--fill", `${Math.round((day.total_seconds / maxSeconds) * 100)}%`);
      head.appendChild(bar);
      col.append(head, P.dayCards(day, ctx));
      grid.appendChild(col);
    }
    root.appendChild(grid);
  }

  // --- Ay ---

  function marks(day, today) {
    const parts = [];
    if (day.ai) parts.push(["✦", "jr-m-ai", "özet var"]);
    if (day.note) parts.push(["✎", "jr-m-note", day.is_future ? "plan notu var" : "not var"]);
    if (day.tasks.length) {
      const late = day.tasks.some((t) => PiyonCards.taskState(t, today) === "late");
      const done = day.tasks.filter((t) => t.done).length;
      parts.push([`☐${done}/${day.tasks.length}`, late ? "jr-m-late" : "jr-m-task", `${day.tasks.length} görev, ${done} bitti`]);
    }
    return parts;
  }

  function monthCell(day, ctx) {
    const cell = el("button", `jr-mcell cal-l${D.level(day.total_seconds)}`);
    cell.type = "button";
    if (day.is_today) cell.classList.add("jr-mcell-today");
    if (day.is_future) cell.classList.add("jr-mcell-future");
    if (day.top_project) cell.style.setProperty("--day-color", hashColor(day.top_project));

    const top = el("div", "jr-mcell-top");
    top.appendChild(el("span", "jr-mcell-num", String(D.parse(day.date).getDate())));
    if (day.total_seconds) top.appendChild(el("span", "jr-mcell-hours", formatSure(day.total_seconds)));
    cell.appendChild(top);

    const snippet = day.ai ? PiyonMarkdown.plain(day.ai.content.replace(/^#.*$/m, ""), 70) : day.note ? PiyonMarkdown.plain(day.note, 70) : "";
    if (snippet) cell.appendChild(el("div", "jr-mcell-snippet", snippet));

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
    const last = D.monthEnd(ctx.anchor);
    const summary = periodSummary("month", last, ctx);
    if (summary) {
      const top = el("div", "jr-top");
      top.appendChild(summary);
      root.appendChild(top);
    }

    const grid = el("div", "jr-month");
    for (const name of [...D.HAFTA_BASLIKLARI, ""]) grid.appendChild(el("div", "jr-mhead", name));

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
    root.appendChild(grid);

    const legend = el("div", "jr-legend");
    legend.innerHTML =
      '<span class="jr-m-ai">✦ özet</span><span class="jr-m-note">✎ not / plan</span>' +
      '<span class="jr-m-task">☐ bitti/görev</span><span class="jr-m-late">☐ gecikmiş</span>' +
      '<span class="jr-legend-scale">az <i class="cal-l1"></i><i class="cal-l2"></i><i class="cal-l3"></i><i class="cal-l4"></i> çok</span>';
    root.appendChild(legend);
  }

  return { columns, week, month };
})();
