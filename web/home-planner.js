// Piyon Log - Bugün sayfasındaki canlı Piyon Planner pusulası ve iki yönlü
// Pomodoro kontrolü.
//
// - Bugünkü + gecikmiş Planner görevlerini, her görev için Piyon Log'dan
//   otomatik eşleşen çalışma süresi rozetiyle gösterir.
// - Bugünkü alışkanlıkları tek tıkla işaretlemeyi sağlar.
// - Planner ile tam senkron (web + mobil + bildirim) canlı Pomodoro sayacı:
//   görevden tek tıkla başlatma, duraklat/devam, tamamla, iptal.

const PiyonHomePlanner = (() => {
  const { el } = PiyonCards;
  const SYNC_MS = 15000;
  const MODE_LABELS = {
    pomo: "🍅 Odak",
    shortBreak: "☕ Kısa mola",
    longBreak: "🌿 Uzun mola",
  };

  const st = {
    date: null,
    data: null,
    active: null,
    completing: false,
    tickTimer: null,
    syncTimer: null,
    selectedDur: 25,
    selectedMode: "pomo",
  };

  const focusBarEl = () => document.getElementById("home-focus-bar");
  const cardEl = () => document.getElementById("home-planner-card");

  function fmtClock(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function fmtWorked(sec) {
    const m = Math.round((sec || 0) / 60);
    if (m < 1) return "";
    if (m < 60) return `${m} dk`;
    const h = Math.floor(m / 60);
    const rem = m % 60;
    return rem ? `${h} sa ${rem} dk` : `${h} sa`;
  }

  /** Pomodoro bitince hafif bir zil sesi çalar (harici dosya gerektirmez). */
  function playChime() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      [523.25, 659.25, 783.99].forEach((freq, i) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = freq;
        const start = ctx.currentTime + i * 0.14;
        gain.gain.setValueAtTime(0.001, start);
        gain.gain.exponentialRampToValueAtTime(0.12, start + 0.03);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.45);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(start);
        osc.stop(start + 0.48);
      });
    } catch (_) {}
  }

  function remainingSeconds(active) {
    if (!active) return 0;
    if (active.isPaused) return Math.max(0, Math.round(active.remainingSeconds || 0));
    if (active.endsAt) return Math.max(0, Math.ceil((Number(active.endsAt) - Date.now()) / 1000));
    return Math.max(0, Math.round(active.remainingSeconds || 0));
  }

  // --- canlı Pomodoro çubuğu ---

  function renderFocusBar() {
    const host = focusBarEl();
    if (!host) return;
    const active = st.active;
    if (!active) {
      host.hidden = true;
      host.innerHTML = "";
      return;
    }

    const rem = remainingSeconds(active);
    host.hidden = false;
    host.classList.toggle("is-paused", !!active.isPaused);
    host.innerHTML = "";

    const badge = el("span", "hp-focus-mode", MODE_LABELS[active.mode] || "🍅 Odak");
    const clock = el("span", "hp-focus-clock", fmtClock(rem));
    const title = el("span", "hp-focus-title", active.taskTitle || "Serbest odak");

    const controls = el("div", "hp-focus-actions");
    const pauseBtn = el("button", "pill-btn", active.isPaused ? "▶ Devam" : "⏸ Duraklat");
    pauseBtn.type = "button";
    pauseBtn.addEventListener("click", async () => {
      pauseBtn.disabled = true;
      try {
        const res = await PiyonApi.pausePlannerFocus(!active.isPaused);
        st.active = res.active || null;
        renderFocusBar();
      } catch (e) {
        PiyonCards.toast(e.message);
      } finally {
        pauseBtn.disabled = false;
      }
    });

    const doneBtn = el("button", "pill-btn pill-btn-accent", "✓ Bitir");
    doneBtn.type = "button";
    doneBtn.title = "Seansı tamamlandı olarak Planner'a kaydet";
    doneBtn.addEventListener("click", () => finishFocus(true, doneBtn));

    const cancelBtn = el("button", "pill-btn", "✕");
    cancelBtn.type = "button";
    cancelBtn.title = "Pomodoro'yu iptal et";
    cancelBtn.addEventListener("click", () => finishFocus(false, cancelBtn));

    controls.append(pauseBtn, doneBtn, cancelBtn);
    host.append(badge, clock, title, controls);
  }

  async function finishFocus(complete, btn = null) {
    if (st.completing) return;
    st.completing = true;
    if (btn) btn.disabled = true;
    try {
      await PiyonApi.stopPlannerFocus(complete, st.date);
      st.active = null;
      renderFocusBar();
      if (complete) PiyonCards.toast("Pomodoro seansı Piyon Planner'a kaydedildi 🍅");
      await load(st.date);
    } catch (e) {
      PiyonCards.toast(e.message);
    } finally {
      st.completing = false;
      if (btn) btn.disabled = false;
    }
  }

  async function startFocus({ taskId = null, taskTitle = "", mode = "pomo", duration = 25 }) {
    try {
      const res = await PiyonApi.startPlannerFocus({
        task_id: taskId,
        task_title: taskTitle,
        mode,
        duration,
      });
      st.active = res.active || null;
      renderFocusBar();
      PiyonCards.toast(
        taskTitle ? `🍅 "${taskTitle}" için ${duration} dk odak başladı` : `🍅 ${duration} dk odak başladı`
      );
    } catch (e) {
      PiyonCards.toast(e.message);
    }
  }

  function tick() {
    if (!st.active) return;
    const rem = remainingSeconds(st.active);
    const clock = focusBarEl()?.querySelector(".hp-focus-clock");
    if (clock) clock.textContent = fmtClock(rem);
    if (!st.active.isPaused && rem <= 0 && !st.completing) {
      playChime();
      finishFocus(st.active.mode === "pomo");
    }
  }

  // --- sağ sütun: Planner Bugün kartı ---

  function renderCard() {
    const host = cardEl();
    if (!host) return;
    const data = st.data;
    if (!data || !data.connected) {
      host.hidden = true;
      host.innerHTML = "";
      return;
    }

    host.hidden = false;
    host.innerHTML = "";

    // Başlık + bugün pomodoro toplamı + Günü Kapat düğmesi
    const header = el("div", "side-card-header hp-header");
    const left = el("span", "", data.date === data.today ? "Planner · Bugün" : `Planner · ${PiyonDates.shortDate(data.date)}`);
    const right = el("span", "hp-header-right");
    if (data.focus && data.focus.minutes) {
      right.appendChild(el("span", "hp-pomo-pill", `🍅 ${data.focus.minutes} dk`));
    }
    const closeDayBtn = el("button", "pc-link", "🌙 Günü kapat");
    closeDayBtn.type = "button";
    closeDayBtn.title = "Bugünkü kayıtlarla Planner görevlerini karşılaştır ve tek tıkla güncelle";
    closeDayBtn.addEventListener("click", () => {
      PiyonDayClose.open(data.date, { onChanged: () => load(st.date) });
    });
    right.appendChild(closeDayBtn);
    header.append(left, right);
    host.appendChild(header);

    if (data.error) {
      host.appendChild(el("div", "pc-error", `Planner'a ulaşılamadı: ${data.error}`));
      return;
    }

    // Hızlı Pomodoro başlatıcı (tam izinle, bugünde, aktif sayaç yoksa)
    if (data.full_access && data.date === data.today) {
      const openTasks = (data.tasks || []).filter((t) => !t.done);
      const launcher = el("div", "hp-launcher");
      const sel = el("select", "ai-input hp-select");
      sel.appendChild(new Option("Serbest odak", ""));
      for (const t of openTasks) sel.appendChild(new Option(t.title, t.id));

      const presets = el("div", "hp-presets");
      [
        { label: "25d", dur: 25, mode: "pomo" },
        { label: "50d", dur: 50, mode: "pomo" },
        { label: "15d", dur: 15, mode: "pomo" },
        { label: "☕ 5d", dur: 5, mode: "shortBreak" },
      ].forEach((p) => {
        const b = el("button", `hp-preset${st.selectedDur === p.dur && st.selectedMode === p.mode ? " active" : ""}`, p.label);
        b.type = "button";
        b.addEventListener("click", () => {
          st.selectedDur = p.dur;
          st.selectedMode = p.mode;
          presets.querySelectorAll(".hp-preset").forEach((x) => x.classList.remove("active"));
          b.classList.add("active");
        });
        presets.appendChild(b);
      });

      const goBtn = el("button", "pill-btn pill-btn-accent hp-go", "🍅 Başlat");
      goBtn.type = "button";
      goBtn.addEventListener("click", () => {
        const taskId = sel.value || null;
        const chosen = openTasks.find((t) => t.id === taskId);
        startFocus({
          taskId,
          taskTitle: chosen ? chosen.title : "",
          mode: st.selectedMode,
          duration: st.selectedDur,
        });
      });

      const row2 = el("div", "hp-launcher-row");
      row2.append(presets, goBtn);
      launcher.append(sel, row2);
      host.appendChild(launcher);
    } else if (data.needs_reconnect && data.date === data.today) {
      host.appendChild(
        PiyonCards.hint(
          "Buradan Pomodoro başlatmak ve alışkanlıklarını görmek için Piyon Planner'a yeni izinlerle bağlan.",
          "Ayarlar →",
          () => setPage("settings")
        )
      );
    }

    // Görev listesi (gerçek çalışma süresi rozeti + tek tıkla 🍅)
    const tasks = data.tasks || [];
    if (!tasks.length) {
      host.appendChild(el("div", "hp-empty", "Bu güne tarihli ya da gecikmiş görev yok."));
    } else {
      const list = el("div", "hp-tasks");
      for (const t of tasks.slice(0, 12)) {
        const row = el("div", `hp-task${t.done ? " is-done" : ""}${t.overdue ? " is-late" : ""}`);
        const box = el("button", "pc-task-box", t.done ? "✓" : t.overdue ? "!" : "");
        box.type = "button";
        box.title = t.done ? "Tamamlanmadı işaretle" : "Tamamlandı işaretle";
        box.addEventListener("click", async (e) => {
          e.stopPropagation();
          box.disabled = true;
          try {
            await PiyonApi.updatePlannerTask(t.id, { done: !t.done });
            await load(st.date);
          } catch (err) {
            PiyonCards.toast(err.message);
            box.disabled = false;
          }
        });

        const mid = el("div", "hp-task-mid");
        mid.appendChild(el("div", "hp-task-title", t.title));
        const meta = el("div", "hp-task-meta");
        if (t.overdue) meta.appendChild(el("span", "hp-tag-late", `gecikmiş · ${PiyonDates.shortDate(t.due_date)}`));
        const worked = fmtWorked(t.worked_seconds);
        if (worked) {
          meta.appendChild(el("span", "hp-tag-worked", `⏱ ${worked}`));
        } else if (!t.done && data.date === data.today) {
          meta.appendChild(el("span", "hp-tag-idle", "henüz dokunulmadı"));
        }
        if (meta.children.length) mid.appendChild(meta);

        row.append(box, mid);
        if (!t.done && data.full_access && data.date === data.today) {
          const pomoBtn = el("button", "hp-pomo-btn", "🍅");
          pomoBtn.type = "button";
          pomoBtn.title = "Bu görev için 25 dk Pomodoro başlat";
          pomoBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            startFocus({ taskId: t.id, taskTitle: t.title, mode: "pomo", duration: 25 });
          });
          row.appendChild(pomoBtn);
        }

        row.addEventListener("click", () => PiyonTaskEditor.open(t.id, { onChanged: () => load(st.date) }));
        list.appendChild(row);
      }
      if (tasks.length > 12) {
        const more = PiyonCards.linkButton(`+${tasks.length - 12} görev daha (Günlük →)`, () => setPage("journal"));
        list.appendChild(more);
      }
      host.appendChild(list);
    }

    // Bugünkü alışkanlıklar (tek tıkla işaretle)
    if (data.habits && data.habits.length) {
      const hWrap = el("div", "hp-habits");
      for (const h of data.habits) {
        const chip = el("button", `jr-habit${h.done ? " jr-habit-done" : ""}`);
        chip.type = "button";
        if (h.color) chip.style.setProperty("--habit", h.color);
        chip.append(el("span", "jr-habit-box", h.done ? "✓" : ""), el("span", "", h.name));
        chip.addEventListener("click", async () => {
          chip.disabled = true;
          try {
            await PiyonApi.logPlannerHabit(h.id, data.date, !h.done);
            await load(st.date);
          } catch (e) {
            PiyonCards.toast(e.message);
            chip.disabled = false;
          }
        });
        hWrap.appendChild(chip);
      }
      host.appendChild(hWrap);
    }
  }

  async function load(dateStr) {
    st.date = dateStr || todayStr();
    try {
      const data = await PiyonApi.plannerToday(st.date);
      st.data = data;
      st.active = data.active_focus || null;
      renderFocusBar();
      renderCard();
    } catch (_) {
      // sessizce geç; sayfa bozulmasın
    }
  }

  function ensureTimers() {
    if (!st.tickTimer) st.tickTimer = setInterval(tick, 1000);
    if (!st.syncTimer) {
      st.syncTimer = setInterval(() => {
        if (state.page === "home" && st.date) load(st.date);
      }, SYNC_MS);
    }
  }

  ensureTimers();
  if (typeof state !== "undefined" && state.page === "home") {
    load(state.currentDate);
  }
  return { load, startFocus };
})();
