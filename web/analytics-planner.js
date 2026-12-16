// Piyon Log - Analitik sayfasındaki "Plan ↔ Gerçekleşen" ve
// "Alışkanlıkların Odağa Etkisi" raporu (tamamen yerel hesaplama, AI maliyeti yok).

const PiyonAnalyticsPlanner = (() => {
  const { el } = PiyonCards;

  function fmtDur(sec) {
    const m = Math.round((sec || 0) / 60);
    if (m < 60) return `${m} dk`;
    const h = Math.floor(m / 60);
    const rem = m % 60;
    return rem ? `${h} sa ${rem} dk` : `${h} sa`;
  }

  function kpi(label, value, sub = "") {
    const box = el("div", "ap-kpi");
    box.append(el("div", "ap-kpi-label", label), el("div", "ap-kpi-val", value));
    if (sub) box.appendChild(el("div", "ap-kpi-sub", sub));
    return box;
  }

  function renderBars(daily) {
    const wrap = el("div", "ap-bars");
    const maxPlanned = Math.max(1, ...daily.map((d) => d.planned));
    for (const d of daily) {
      const col = el("div", "ap-bar-col");
      const hTotal = d.planned ? Math.max(14, Math.round((d.planned / maxPlanned) * 64)) : 4;
      const hDone = d.planned ? Math.round((d.done / d.planned) * hTotal) : 0;

      const track = el("div", "ap-bar-track");
      track.style.height = `${hTotal}px`;
      if (d.planned === 0) track.classList.add("is-empty");
      if (hDone > 0) {
        const fill = el("div", "ap-bar-fill");
        fill.style.height = `${hDone}px`;
        track.appendChild(fill);
      }

      const focusDot = el("div", "ap-bar-focus", d.focus_ratio ? `%${d.focus_ratio}` : "—");
      const label = el("div", "ap-bar-day", d.date.slice(8));
      col.title = `${PiyonDates.dayTitle(d.date)}\nGörev: ${d.done}/${d.planned} · Odak: %${d.focus_ratio} · Pomodoro: ${d.pomodoro_minutes} dk`;
      col.append(focusDot, track, label);
      wrap.appendChild(col);
    }
    return wrap;
  }

  function renderBlindSpots(spots, reload) {
    const worked = spots.worked_but_open || [];
    const stale = spots.stale_overdue || [];
    if (!worked.length && !stale.length) return null;

    const card = el("div", "panel-card");
    card.appendChild(el("div", "panel-card-header", "Kör Noktalar (Plan ↔ Gerçekleşen)"));
    const grid = el("div", "ap-spots");

    if (worked.length) {
      const sec = el("div", "ap-spot-group");
      sec.appendChild(el("div", "ap-sub", "Çok çalışılmış ama hâlâ açık — belki bitmiştir?"));
      for (const t of worked) {
        const row = el("div", "ap-spot-row");
        const info = el("div", "ap-spot-info");
        info.append(
          el("span", "ap-spot-title", t.title),
          el("span", "hp-tag-worked", `⏱ ${fmtDur(t.worked_seconds)} çalışıldı`)
        );
        const doneBtn = el("button", "pill-btn", "✓ Bitti");
        doneBtn.type = "button";
        doneBtn.addEventListener("click", async (e) => {
          e.stopPropagation();
          doneBtn.disabled = true;
          try {
            await PiyonApi.updatePlannerTask(t.id, { done: true });
            PiyonCards.toast(`"${t.title}" tamamlandı işaretlendi ✓`);
            reload();
          } catch (err) {
            PiyonCards.toast(err.message);
            doneBtn.disabled = false;
          }
        });
        row.append(info, doneBtn);
        row.addEventListener("click", () => PiyonTaskEditor.open(t.id, { onChanged: reload }));
        sec.appendChild(row);
      }
      grid.appendChild(sec);
    }

    if (stale.length) {
      const sec = el("div", "ap-spot-group");
      sec.appendChild(el("div", "ap-sub", "Gecikmiş ama hiç açılmamış — ertele ya da sil"));
      for (const t of stale) {
        const row = el("div", "ap-spot-row");
        const info = el("div", "ap-spot-info");
        info.append(
          el("span", "ap-spot-title", t.title),
          el("span", "hp-tag-late", `${t.days_late} gün gecikmiş`)
        );
        const openBtn = el("button", "pill-btn", "Düzenle");
        openBtn.type = "button";
        openBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          PiyonTaskEditor.open(t.id, { onChanged: reload });
        });
        row.append(info, openBtn);
        row.addEventListener("click", () => PiyonTaskEditor.open(t.id, { onChanged: reload }));
        sec.appendChild(row);
      }
      grid.appendChild(sec);
    }

    card.appendChild(grid);
    return card;
  }

  function renderHabits(items) {
    if (!items || !items.length) return null;
    const card = el("div", "panel-card");
    card.appendChild(el("div", "panel-card-header", "Alışkanlıkların Odağa Etkisi (Son 30 Gün)"));
    const list = el("div", "ap-habits");
    for (const h of items) {
      const row = el("div", "ap-habit-row");
      const name = el("div", "ap-habit-name", h.name);
      const stats = el(
        "div",
        "ap-habit-stats",
        `Yapıldığında: ${fmtDur(h.done_deep_work_s)} derin çalışma (%${h.done_focus} odak, ${h.done_days} gün) · ` +
          `Yapılmadığında: ${fmtDur(h.missed_deep_work_s)} (%${h.missed_focus}, ${h.missed_days} gün)`
      );
      const deltaTxt =
        h.deep_work_delta_pct !== null
          ? `${h.deep_work_delta_pct >= 0 ? "+" : ""}%${h.deep_work_delta_pct} derin çalışma`
          : `${h.focus_delta >= 0 ? "+" : ""}${h.focus_delta} puan odak`;
      const positive = (h.deep_work_delta_pct !== null ? h.deep_work_delta_pct : h.focus_delta) >= 0;
      const badge = el("span", `ap-delta ${positive ? "is-pos" : "is-neg"}`, deltaTxt);
      const left = el("div", "ap-habit-left");
      left.append(name, stats);
      row.append(left, badge);
      list.appendChild(row);
    }
    card.appendChild(list);
    return card;
  }

  async function load() {
    const root = document.getElementById("analytics-planner-root");
    if (!root) return;
    try {
      const data = await PiyonApi.analyticsPlanner(14);
      root.innerHTML = "";
      if (!data.connected) return;
      if (data.error) {
        const errCard = el("div", "panel-card");
        errCard.append(
          el("div", "panel-card-header", "Plan ↔ Gerçekleşen"),
          el("div", "pc-error", `Planner'a ulaşılamadı: ${data.error}`)
        );
        root.appendChild(errCard);
        return;
      }

      const s = data.summary || {};
      const mainCard = el("div", "panel-card");
      mainCard.appendChild(el("div", "panel-card-header", `Plan ↔ Gerçekleşen (Son ${data.days} Gün)`));

      const kpis = el("div", "ap-kpis");
      kpis.append(
        kpi(
          "Görev Tamamlama",
          s.completion_rate !== null && s.completion_rate !== undefined ? `%${s.completion_rate}` : "—",
          `${s.completed_total || 0} / ${s.planned_total || 0} planlı görev`
        ),
        kpi("Gecikmiş Açık", String(s.overdue_count || 0), "tarihi geçmiş bitmemiş"),
        kpi(
          "Odak / Pomodoro",
          fmtDur((s.pomodoro_minutes || 0) * 60),
          `${s.pomodoro_sessions || 0} tamamlanan seans`
        ),
        kpi(
          "Ort. Odak Skoru",
          s.avg_focus_ratio !== null && s.avg_focus_ratio !== undefined ? `%${s.avg_focus_ratio}` : "—",
          s.avg_deep_work_s ? `günlük ort. ${fmtDur(s.avg_deep_work_s)} derin` : ""
        )
      );
      mainCard.append(kpis, renderBars(data.daily || []));
      root.appendChild(mainCard);

      const spots = renderBlindSpots(data.blind_spots || {}, load);
      if (spots) root.appendChild(spots);

      const habits = renderHabits(data.habit_impact || []);
      if (habits) root.appendChild(habits);
    } catch (_) {
      // sessizce geç
    }
  }

  return { load };
})();
