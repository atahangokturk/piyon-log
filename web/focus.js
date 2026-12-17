// Piyon Log - Odak (Pomodoro) sayfası, ortak zamanlayıcı motoru,
// su damlası sesi ve masaüstü bildirim sistemi.
//
// Piyon Planner ile tam iki yönlü senkron çalışır:
// - Buradan başlatılan / duraklatılan / bitirilen Pomodoro Planner web,
//   mobil ve bildirimlerine anında yansır.
// - Planner'dan başlatılan Pomodoro 15 sn içinde Piyon Log'a düşer; hangi
//   sayfada olursan ol üst çubukta canlı mini hap görünür.
// - Süre bitince rahatsız etmeyen sentetik su damlası sesi çalar (harici
//   ses dosyası yok, tamamen Web Audio API) ve Windows tepsi bildirimi gider.

const PiyonFocus = (() => {
  const { el } = PiyonCards;
  const PREFS_KEY = "piyon-focus-prefs";
  const SYNC_MS = 15000;
  const RING_R = 114;
  const RING_C = 2 * Math.PI * RING_R;

  const MODES = {
    pomo: {
      key: "pomo",
      icon: "🍅",
      label: "Odak",
      runningLabel: "ODAKLANIYOR",
      cta: "▶ Odaklan",
      defaultDur: 25,
      presets: [15, 25, 45, 50, 60],
      tint: "pomo",
    },
    shortBreak: {
      key: "shortBreak",
      icon: "☕",
      label: "Kısa mola",
      runningLabel: "KISA MOLA",
      cta: "☕ Molaya başla",
      defaultDur: 5,
      presets: [5, 10],
      tint: "break",
    },
    longBreak: {
      key: "longBreak",
      icon: "🌿",
      label: "Uzun mola",
      runningLabel: "UZUN MOLA",
      cta: "🌿 Uzun mola",
      defaultDur: 15,
      presets: [15, 20, 30],
      tint: "long",
    },
  };

  function loadPrefs() {
    const def = { sound: true, notify: true, ambient: "off" };
    try {
      const raw = JSON.parse(localStorage.getItem(PREFS_KEY) || "null");
      if (raw && typeof raw === "object") {
        return {
          sound: raw.sound !== false,
          notify: raw.notify !== false,
          ambient: ["off", "rain", "warm"].includes(raw.ambient) ? raw.ambient : "off",
        };
      }
    } catch (_) {}
    return def;
  }

  function savePrefs() {
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify(st.prefs));
    } catch (_) {}
  }

  const st = {
    data: null,
    active: null,
    completing: false,
    loaded: false,
    prefs: loadPrefs(),
    draft: {
      mode: "pomo",
      duration: 25,
      taskId: null,
      taskTitle: "",
    },
    lastDone: null, // { mode, taskTitle, nextMode, nextDuration }
    currentApp: null,
    listeners: new Set(),
    tickTimer: null,
    syncTimer: null,
    appTimer: null,
    audioCtx: null,
    ambientNodes: null,
    mounted: false,
  };

  // --- ses motoru (tamamen yerel Web Audio API) ---

  function ensureAudioCtx() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!st.audioCtx) st.audioCtx = new Ctx();
    if (st.audioCtx.state === "suspended") {
      st.audioCtx.resume().catch(() => {});
    }
    return st.audioCtx;
  }

  /**
   * Doğal su damlası sesi: suya düşen damlanın yükselen yumuşak rezonansı
   * (iki hafif damla + çok ince bir yankı; kesinlikle irkiltmez).
   */
  function playWaterDrop() {
    try {
      const ctx = ensureAudioCtx();
      if (!ctx) return;
      const now = ctx.currentTime + 0.02;

      const filter = ctx.createBiquadFilter();
      filter.type = "lowpass";
      filter.frequency.value = 2600;
      filter.Q.value = 0.8;
      filter.connect(ctx.destination);

      const drops = [
        { offset: 0.0, f0: 520, f1: 1260, dur: 0.11, peak: 0.16 },
        { offset: 0.21, f0: 660, f1: 1540, dur: 0.10, peak: 0.11 },
        { offset: 0.42, f0: 920, f1: 1460, dur: 0.09, peak: 0.045 },
      ];

      for (const d of drops) {
        const t0 = now + d.offset;
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(d.f0, t0);
        osc.frequency.exponentialRampToValueAtTime(d.f1, t0 + d.dur * 0.82);

        gain.gain.setValueAtTime(0.0001, t0);
        gain.gain.linearRampToValueAtTime(d.peak, t0 + 0.009);
        gain.gain.exponentialRampToValueAtTime(0.0001, t0 + d.dur + 0.07);

        osc.connect(gain);
        gain.connect(filter);
        osc.start(t0);
        osc.stop(t0 + d.dur + 0.09);
      }
    } catch (_) {}
  }

  /** İsteğe bağlı arka plan ortam sesi (yağmur / sıcak gürültü), tamamen çevrimdışı. */
  function stopAmbient() {
    if (!st.ambientNodes) return;
    try {
      const { ctx, gain, src } = st.ambientNodes;
      const now = ctx.currentTime;
      gain.gain.cancelScheduledValues(now);
      gain.gain.setValueAtTime(Math.max(0.0001, gain.gain.value), now);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.35);
      setTimeout(() => {
        try {
          src.stop();
          src.disconnect();
        } catch (_) {}
      }, 420);
    } catch (_) {}
    st.ambientNodes = null;
  }

  function applyAmbient(kind) {
    stopAmbient();
    st.prefs.ambient = kind;
    savePrefs();
    if (kind === "off") return;

    try {
      const ctx = ensureAudioCtx();
      if (!ctx) return;
      const len = ctx.sampleRate * 3;
      const buf = ctx.createBuffer(1, len, ctx.sampleRate);
      const out = buf.getChannelData(0);
      let last = 0;
      for (let i = 0; i < len; i++) {
        const white = Math.random() * 2 - 1;
        // Kahverengi/pembe yumuşatma: tiz hışırtıyı kırar
        last = (last + (kind === "warm" ? 0.025 : 0.08) * white) / (kind === "warm" ? 1.025 : 1.08);
        out[i] = Math.max(-1, Math.min(1, last * (kind === "warm" ? 3.2 : 1.8)));
      }
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.loop = true;

      const filter = ctx.createBiquadFilter();
      if (kind === "rain") {
        filter.type = "bandpass";
        filter.frequency.value = 950;
        filter.Q.value = 0.45;
      } else {
        filter.type = "lowpass";
        filter.frequency.value = 340;
        filter.Q.value = 0.6;
      }

      const gain = ctx.createGain();
      const target = kind === "rain" ? 0.045 : 0.06;
      const now = ctx.currentTime;
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(target, now + 0.6);

      src.connect(filter);
      filter.connect(gain);
      gain.connect(ctx.destination);
      src.start(now);
      st.ambientNodes = { ctx, gain, src };
    } catch (_) {}
  }

  // --- masaüstü bildirimi ---

  function sendNotification(title, message) {
    if (!st.prefs.notify) return;
    PiyonApi.notify(title, message).catch(() => {});
  }

  // --- yardımcılar ---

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

  function fmtEndTime(remSec) {
    const end = new Date(Date.now() + Math.max(0, remSec) * 1000);
    return `${String(end.getHours()).padStart(2, "0")}:${String(end.getMinutes()).padStart(2, "0")}`;
  }

  function remainingSeconds(active) {
    if (!active) return st.draft.duration * 60;
    if (active.isPaused) return Math.max(0, Math.round(active.remainingSeconds || 0));
    if (active.endsAt) return Math.max(0, Math.ceil((Number(active.endsAt) - Date.now()) / 1000));
    return Math.max(0, Math.round(active.remainingSeconds || 0));
  }

  function totalSeconds(active) {
    if (!active) return Math.max(60, st.draft.duration * 60);
    if (active.totalSeconds) return Math.max(60, Number(active.totalSeconds));
    if (active.duration) return Math.max(60, Number(active.duration) * 60);
    return Math.max(60, remainingSeconds(active));
  }

  function notifyListeners() {
    for (const fn of st.listeners) {
      try {
        fn({ active: st.active, data: st.data });
      } catch (_) {}
    }
  }

  function subscribe(fn) {
    st.listeners.add(fn);
    return () => st.listeners.delete(fn);
  }

  // --- Planner ile senkron işlemler ---

  async function sync(dateStr = null) {
    const day = dateStr || todayStr();
    try {
      const data = await PiyonApi.plannerToday(day);
      st.data = data;
      st.loaded = true;
      st.active = data.active_focus || null;
      // Draft görev hâlâ açık değilse temizle
      if (st.draft.taskId && data.tasks) {
        const found = data.tasks.find((t) => t.id === st.draft.taskId && !t.done);
        if (!found) {
          st.draft.taskId = null;
          st.draft.taskTitle = "";
        }
      }
      renderTopbarPill();
      updateDocumentTitle();
      notifyListeners();
      if (state.page === "focus") renderPage();
      return data;
    } catch (_) {
      return st.data;
    }
  }

  async function start({ taskId = null, taskTitle = "", mode = "pomo", duration = 25, openPage = false } = {}) {
    ensureAudioCtx();
    st.lastDone = null;
    try {
      const res = await PiyonApi.startPlannerFocus({
        task_id: taskId || null,
        task_title: taskTitle || "",
        mode,
        duration,
      });
      st.active = res.active || null;
      st.draft.mode = mode;
      st.draft.duration = duration;
      if (taskId) {
        st.draft.taskId = taskId;
        st.draft.taskTitle = taskTitle || "";
      }
      const m = MODES[mode] || MODES.pomo;
      PiyonCards.toast(
        taskTitle ? `${m.icon} "${taskTitle}" için ${duration} dk başladı` : `${m.icon} ${duration} dk ${m.label.toLowerCase()} başladı`
      );
      renderTopbarPill();
      updateDocumentTitle();
      notifyListeners();
      if (openPage && state.page !== "focus") {
        setPage("focus");
      } else if (state.page === "focus") {
        renderPage();
      }
      return st.active;
    } catch (e) {
      PiyonCards.toast(e.message);
      return null;
    }
  }

  async function togglePause() {
    if (!st.active) return;
    try {
      const res = await PiyonApi.pausePlannerFocus(!st.active.isPaused);
      st.active = res.active || null;
      renderTopbarPill();
      updateDocumentTitle();
      notifyListeners();
      if (state.page === "focus") renderPage();
    } catch (e) {
      PiyonCards.toast(e.message);
    }
  }

  async function stop(complete = false, { autoEnded = false } = {}) {
    if (st.completing) return;
    const prev = st.active;
    st.completing = true;
    try {
      await PiyonApi.stopPlannerFocus(complete, todayStr());
      st.active = null;
      if (autoEnded && prev) {
        if (st.prefs.sound) playWaterDrop();
        const wasPomo = prev.mode === "pomo";
        const doneCount = ((st.data && st.data.focus && st.data.focus.completed_sessions) || 0) + (wasPomo ? 1 : 0);
        const nextMode = wasPomo ? (doneCount % 4 === 0 ? "longBreak" : "shortBreak") : "pomo";
        const nextDuration = MODES[nextMode].defaultDur;
        st.draft.mode = nextMode;
        st.draft.duration = nextDuration;
        st.lastDone = {
          mode: prev.mode,
          taskTitle: prev.taskTitle || "",
          nextMode,
          nextDuration,
        };
        const title = wasPomo ? "🍅 Odak seansı tamamlandı" : "☕ Mola bitti";
        const msg = wasPomo
          ? (prev.taskTitle ? `"${prev.taskTitle}" için odak bitti. Şimdi kısa bir mola ver.` : "Odak süren doldu. Kısa bir nefes alma vakti.")
          : "Mola bitti, yeni bir odak seansına hazırsın.";
        sendNotification(title, msg);
        PiyonCards.toast(wasPomo ? "🍅 Odak seansı tamamlandı ve Planner'a kaydedildi!" : "☕ Mola bitti — yeni odağa hazırsın");
      } else if (complete) {
        if (st.prefs.sound) playWaterDrop();
        PiyonCards.toast("🍅 Pomodoro seansı Piyon Planner'a kaydedildi");
      }
      renderTopbarPill();
      updateDocumentTitle();
      notifyListeners();
      await sync(todayStr());
    } catch (e) {
      PiyonCards.toast(e.message);
    } finally {
      st.completing = false;
    }
  }

  // --- 1 saniyelik döngü (tüm uygulama boyunca tek zamanlayıcı) ---

  function updateDocumentTitle() {
    if (!st.active) {
      if (document.title !== "Piyon Log") document.title = "Piyon Log";
      return;
    }
    const rem = remainingSeconds(st.active);
    const m = MODES[st.active.mode] || MODES.pomo;
    const prefix = st.active.isPaused ? "⏸ " : `${m.icon} `;
    document.title = `${prefix}${fmtClock(rem)} · ${st.active.taskTitle || m.label} — Piyon Log`;
  }

  function renderTopbarPill() {
    const pill = document.getElementById("topbar-focus-pill");
    if (!pill) return;
    if (!st.active || state.page === "focus") {
      pill.hidden = true;
      return;
    }
    const m = MODES[st.active.mode] || MODES.pomo;
    const rem = remainingSeconds(st.active);
    pill.hidden = false;
    pill.classList.toggle("is-paused", !!st.active.isPaused);
    pill.dataset.tint = m.tint;
    const iconEl = pill.querySelector(".tfp-icon");
    const clockEl = pill.querySelector(".tfp-clock");
    const titleEl = pill.querySelector(".tfp-title");
    if (iconEl) iconEl.textContent = st.active.isPaused ? "⏸" : m.icon;
    if (clockEl) clockEl.textContent = fmtClock(rem);
    if (titleEl) titleEl.textContent = st.active.taskTitle || m.label;
  }

  function updateStageDialLive() {
    const root = document.getElementById("page-focus");
    if (!root || root.hidden) return;
    const active = st.active;
    const rem = remainingSeconds(active);
    const tot = totalSeconds(active);
    const ratio = active ? Math.max(0, Math.min(1, 1 - rem / tot)) : 0;

    const clockEl = root.querySelector(".fc-clock");
    if (clockEl) clockEl.textContent = fmtClock(rem);

    const endEl = root.querySelector(".fc-end-at");
    if (endEl) {
      if (active && !active.isPaused) {
        endEl.textContent = `${fmtEndTime(rem)}'te biter`;
      } else if (active && active.isPaused) {
        endEl.textContent = "duraklatıldı";
      } else {
        endEl.textContent = `şimdi başlarsan ${fmtEndTime(st.draft.duration * 60)}'te biter`;
      }
    }

    const arc = root.querySelector(".fc-ring-progress");
    if (arc) {
      arc.style.strokeDashoffset = String(RING_C * (1 - ratio));
    }

    const orb = root.querySelector(".fc-ring-orb");
    if (orb) {
      const deg = ratio * 360 - 90;
      const rad = (deg * Math.PI) / 180;
      const cx = 140 + RING_R * Math.cos(rad);
      const cy = 140 + RING_R * Math.sin(rad);
      orb.setAttribute("cx", cx.toFixed(2));
      orb.setAttribute("cy", cy.toFixed(2));
      orb.style.opacity = active ? "1" : "0.35";
    }
  }

  function tick() {
    if (!st.active) {
      if (state.page === "focus") updateStageDialLive();
      return;
    }
    const rem = remainingSeconds(st.active);
    renderTopbarPill();
    updateDocumentTitle();
    if (state.page === "focus") updateStageDialLive();
    notifyListeners();

    if (!st.active.isPaused && rem <= 0 && !st.completing) {
      stop(st.active.mode === "pomo", { autoEnded: true });
    }
  }

  async function pollCurrentApp() {
    if (state.page !== "focus") return;
    try {
      const res = await PiyonApi.current();
      st.currentApp = res && res.active ? res.current : null;
      const host = document.querySelector("#page-focus .fc-live-app");
      if (host) updateLiveAppNode(host);
    } catch (_) {}
  }

  function updateLiveAppNode(host) {
    host.innerHTML = "";
    const cur = st.currentApp;
    host.appendChild(el("span", `fc-live-dot${cur ? " is-on" : ""}`));
    if (!cur) {
      host.appendChild(el("span", "fc-live-text", "Piyon Log beklemede · pencere etkinliği yerel olarak kaydedilir"));
      return;
    }
    const parts = [cur.app, cur.project].filter(Boolean).join(" · ");
    host.appendChild(el("span", "fc-live-text", `Kayıt açık · ${parts || "Aktif pencere"}`));
  }

  // --- özel tasarım Odak sayfası ---

  function buildDialSvg(ratio, active) {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 280 280");
    svg.setAttribute("class", "fc-dial-svg");

    // 60 ince kadran çizgisi
    const ticks = document.createElementNS(NS, "g");
    ticks.setAttribute("class", "fc-ticks");
    for (let i = 0; i < 60; i++) {
      const a = ((i * 6 - 90) * Math.PI) / 180;
      const major = i % 5 === 0;
      const r1 = major ? 127 : 130;
      const r2 = 135;
      const line = document.createElementNS(NS, "line");
      line.setAttribute("x1", (140 + r1 * Math.cos(a)).toFixed(2));
      line.setAttribute("y1", (140 + r1 * Math.sin(a)).toFixed(2));
      line.setAttribute("x2", (140 + r2 * Math.cos(a)).toFixed(2));
      line.setAttribute("y2", (140 + r2 * Math.sin(a)).toFixed(2));
      line.setAttribute("class", major ? "fc-tick fc-tick-major" : "fc-tick");
      ticks.appendChild(line);
    }
    svg.appendChild(ticks);

    // Arka halka
    const track = document.createElementNS(NS, "circle");
    track.setAttribute("cx", "140");
    track.setAttribute("cy", "140");
    track.setAttribute("r", String(RING_R));
    track.setAttribute("class", "fc-ring-track");
    svg.appendChild(track);

    // İlerleme yayı
    const prog = document.createElementNS(NS, "circle");
    prog.setAttribute("cx", "140");
    prog.setAttribute("cy", "140");
    prog.setAttribute("r", String(RING_R));
    prog.setAttribute("class", "fc-ring-progress");
    prog.setAttribute("transform", "rotate(-90 140 140)");
    prog.style.strokeDasharray = String(RING_C);
    prog.style.strokeDashoffset = String(RING_C * (1 - ratio));
    svg.appendChild(prog);

    // Ucundaki parlak damla noktası
    const deg = ratio * 360 - 90;
    const rad = (deg * Math.PI) / 180;
    const orb = document.createElementNS(NS, "circle");
    orb.setAttribute("cx", (140 + RING_R * Math.cos(rad)).toFixed(2));
    orb.setAttribute("cy", (140 + RING_R * Math.sin(rad)).toFixed(2));
    orb.setAttribute("r", "5.5");
    orb.setAttribute("class", "fc-ring-orb");
    orb.style.opacity = active ? "1" : "0.35";
    svg.appendChild(orb);

    return svg;
  }

  function renderStage(data) {
    const active = st.active;
    const modeKey = (active && active.mode) || st.draft.mode || "pomo";
    const mode = MODES[modeKey] || MODES.pomo;
    const rem = remainingSeconds(active);
    const tot = totalSeconds(active);
    const ratio = active ? Math.max(0, Math.min(1, 1 - rem / tot)) : 0;
    const completedToday = (data && data.focus && data.focus.completed_sessions) || 0;
    const fullAccess = !!(data && data.connected && data.full_access);

    const stage = el("div", `fc-stage fc-tint-${mode.tint}${active && !active.isPaused ? " is-running" : ""}${active && active.isPaused ? " is-paused" : ""}`);

    // Üst şerit: mod sekmeleri + 4'lü pomodoro döngü noktaları
    const top = el("div", "fc-stage-top");
    const modeBar = el("div", "fc-modes");
    Object.values(MODES).forEach((m) => {
      const btn = el("button", `fc-mode-btn${modeKey === m.key ? " active" : ""}`, `${m.icon} ${m.label}`);
      btn.type = "button";
      btn.disabled = !!active;
      btn.addEventListener("click", () => {
        st.draft.mode = m.key;
        st.draft.duration = m.defaultDur;
        st.lastDone = null;
        renderPage();
      });
      modeBar.appendChild(btn);
    });

    const cycle = el("div", "fc-cycle");
    cycle.title = `Bugün ${completedToday} pomodoro tamamlandı`;
    const inCycle = completedToday % 4;
    for (let i = 0; i < 4; i++) {
      const filled = i < inCycle || (completedToday > 0 && inCycle === 0);
      cycle.appendChild(el("span", `fc-cycle-dot${filled ? " is-done" : ""}`));
    }
    cycle.appendChild(el("span", "fc-cycle-text", `${completedToday} seans`));
    top.append(modeBar, cycle);
    stage.appendChild(top);

    // Tamamlanma şeridi (süre az önce bittiyse)
    if (!active && st.lastDone) {
      const banner = el("div", "fc-done-banner");
      const text = st.lastDone.mode === "pomo"
        ? `💧 Harika iş${st.lastDone.taskTitle ? ` ("${st.lastDone.taskTitle}")` : ""}! Şimdi dinlenme zamanı.`
        : "💧 Mola bitti, yeni bir odak seansına geçebilirsin.";
      banner.appendChild(el("span", "fc-done-text", text));
      const nm = MODES[st.lastDone.nextMode] || MODES.pomo;
      const nextBtn = el("button", "pill-btn pill-btn-accent", `${nm.icon} ${st.lastDone.nextDuration} dk başlat`);
      nextBtn.type = "button";
      nextBtn.addEventListener("click", () => {
        start({
          taskId: nm.key === "pomo" ? st.draft.taskId : null,
          taskTitle: nm.key === "pomo" ? st.draft.taskTitle : "",
          mode: nm.key,
          duration: st.lastDone.nextDuration,
        });
      });
      banner.appendChild(nextBtn);
      stage.appendChild(banner);
    }

    // Merkez kadran
    const dialWrap = el("div", "fc-dial-wrap");
    dialWrap.appendChild(el("div", "fc-halo"));
    dialWrap.appendChild(buildDialSvg(ratio, active));

    const center = el("div", "fc-dial-center");
    const statusLabel = active ? (active.isPaused ? "DURAKLATILDI" : mode.runningLabel) : "HAZIR";
    center.appendChild(el("div", "fc-state-badge", statusLabel));
    center.appendChild(el("div", "fc-clock", fmtClock(rem)));

    const currentTaskTitle = active ? active.taskTitle || "" : st.draft.taskTitle || "";
    const taskPill = el("div", `fc-target-pill${currentTaskTitle ? "" : " is-free"}`);
    taskPill.appendChild(el("span", "fc-target-text", currentTaskTitle || "Serbest odak"));
    if (!active && currentTaskTitle) {
      const clearBtn = el("button", "fc-target-clear", "✕");
      clearBtn.type = "button";
      clearBtn.title = "Görev seçimini kaldır";
      clearBtn.addEventListener("click", () => {
        st.draft.taskId = null;
        st.draft.taskTitle = "";
        renderPage();
      });
      taskPill.appendChild(clearBtn);
    }
    center.appendChild(taskPill);

    const endText = active
      ? active.isPaused ? "duraklatıldı" : `${fmtEndTime(rem)}'te biter`
      : `şimdi başlarsan ${fmtEndTime(st.draft.duration * 60)}'te biter`;
    center.appendChild(el("div", "fc-end-at", endText));

    dialWrap.appendChild(center);
    stage.appendChild(dialWrap);

    // Süre seçici (yalnızca boşta)
    if (!active) {
      const durRow = el("div", "fc-durations");
      const minus = el("button", "fc-step-btn", "−5");
      minus.type = "button";
      minus.title = "5 dakika azalt";
      minus.addEventListener("click", () => {
        st.draft.duration = Math.max(1, st.draft.duration - 5);
        renderPage();
      });
      durRow.appendChild(minus);

      for (const mins of mode.presets) {
        const chip = el("button", `fc-dur-chip${st.draft.duration === mins ? " active" : ""}`, `${mins} dk`);
        chip.type = "button";
        chip.addEventListener("click", () => {
          st.draft.duration = mins;
          renderPage();
        });
        durRow.appendChild(chip);
      }

      const plus = el("button", "fc-step-btn", "+5");
      plus.type = "button";
      plus.title = "5 dakika artır";
      plus.addEventListener("click", () => {
        st.draft.duration = Math.min(180, st.draft.duration + 5);
        renderPage();
      });
      durRow.appendChild(plus);
      stage.appendChild(durRow);
    }

    // Ana kontrol düğmeleri
    const actions = el("div", "fc-controls");
    if (!fullAccess) {
      const note = !data || !data.connected
        ? "Pomodoro'yu Piyon Planner ile senkron başlatmak için önce Planner'a bağlan."
        : "Pomodoro kontrolü için Ayarlar'dan Piyon Planner'a tam izinle yeniden bağlan.";
      stage.appendChild(PiyonCards.hint(note, "Ayarlar →", () => setPage("settings")));
    } else if (!active) {
      const startBtn = el("button", "fc-primary-btn", mode.cta);
      startBtn.type = "button";
      startBtn.addEventListener("click", () => {
        start({
          taskId: mode.key === "pomo" ? st.draft.taskId : null,
          taskTitle: mode.key === "pomo" ? st.draft.taskTitle : "",
          mode: mode.key,
          duration: st.draft.duration,
        });
      });
      actions.appendChild(startBtn);
      stage.appendChild(actions);
    } else {
      const pauseBtn = el("button", "fc-primary-btn", active.isPaused ? "▶ Devam et" : "⏸ Duraklat");
      pauseBtn.type = "button";
      pauseBtn.addEventListener("click", () => togglePause());

      const doneBtn = el("button", "fc-sec-btn fc-sec-accent", "✓ Bitir ve kaydet");
      doneBtn.type = "button";
      doneBtn.title = "Seansı tamamlandı olarak Piyon Planner'a kaydet";
      doneBtn.addEventListener("click", () => stop(true));

      const cancelBtn = el("button", "fc-sec-btn fc-sec-danger", "✕ İptal");
      cancelBtn.type = "button";
      cancelBtn.title = "Kaydetmeden iptal et";
      cancelBtn.addEventListener("click", () => stop(false));

      actions.append(pauseBtn, doneBtn, cancelBtn);
      stage.appendChild(actions);
    }

    // Ses, bildirim ve ortam dok'u
    const dock = el("div", "fc-dock");

    const soundGroup = el("div", "fc-dock-group");
    const soundBtn = el("button", `fc-dock-btn${st.prefs.sound ? " is-on" : ""}`, st.prefs.sound ? "💧 Damla sesi" : "🔇 Ses kapalı");
    soundBtn.type = "button";
    soundBtn.title = "Süre bitince yumuşak su damlası sesi çal";
    soundBtn.addEventListener("click", () => {
      st.prefs.sound = !st.prefs.sound;
      savePrefs();
      if (st.prefs.sound) playWaterDrop();
      renderPage();
    });
    const testSound = el("button", "fc-dock-mini", "Dene");
    testSound.type = "button";
    testSound.title = "Su damlası sesini dinle";
    testSound.addEventListener("click", () => playWaterDrop());
    soundGroup.append(soundBtn, testSound);

    const notifyGroup = el("div", "fc-dock-group");
    const notifyBtn = el("button", `fc-dock-btn${st.prefs.notify ? " is-on" : ""}`, st.prefs.notify ? "🔔 Bildirim açık" : "🔕 Bildirim kapalı");
    notifyBtn.type = "button";
    notifyBtn.title = "Süre bitince Windows masaüstü bildirimi gönder";
    notifyBtn.addEventListener("click", () => {
      st.prefs.notify = !st.prefs.notify;
      savePrefs();
      renderPage();
    });
    const testNotify = el("button", "fc-dock-mini", "Test");
    testNotify.type = "button";
    testNotify.title = "Örnek masaüstü bildirimi gönder";
    testNotify.addEventListener("click", async () => {
      playWaterDrop();
      try {
        const res = await PiyonApi.notify("💧 Piyon Log · Odak", "Süre dolduğunda bildirim tam böyle gelecek.");
        PiyonCards.toast(res.sent ? "Masaüstü bildirimi gönderildi 🔔" : "Test sesi çalındı (masaüstü bildirimi tepsi modunda aktif)");
      } catch (e) {
        PiyonCards.toast(e.message);
      }
    });
    notifyGroup.append(notifyBtn, testNotify);

    const ambGroup = el("div", "fc-dock-group fc-amb-group");
    [
      { id: "off", label: "Sessiz" },
      { id: "rain", label: "🌧 Yağmur" },
      { id: "warm", label: "〰 Sıcak" },
    ].forEach((a) => {
      const b = el("button", `fc-dock-mini${st.prefs.ambient === a.id ? " is-on" : ""}`, a.label);
      b.type = "button";
      b.title = "Çevrimdışı arka plan odak sesi";
      b.addEventListener("click", () => {
        applyAmbient(a.id);
        renderPage();
      });
      ambGroup.appendChild(b);
    });

    dock.append(soundGroup, notifyGroup, ambGroup);
    stage.appendChild(dock);

    // Canlı Piyon Log aktivite şeridi
    const liveApp = el("div", "fc-live-app");
    updateLiveAppNode(liveApp);
    stage.appendChild(liveApp);

    return stage;
  }

  function renderSide(data) {
    const side = el("div", "fc-side");
    const connected = !!(data && data.connected);
    const fullAccess = !!(connected && data.full_access);

    // 1) Odak Hedefi: Piyon Planner görevleri
    const taskCard = el("div", "side-card fc-card");
    const head = el("div", "side-card-header hp-header");
    head.appendChild(el("span", "", "Odak Hedefi · Planner"));
    const headRight = el("span", "hp-header-right");
    if (connected) {
      const closeBtn = el("button", "pc-link", "🌙 Günü kapat");
      closeBtn.type = "button";
      closeBtn.addEventListener("click", () => PiyonDayClose.open(todayStr(), { onChanged: () => sync(todayStr()) }));
      headRight.appendChild(closeBtn);
    }
    head.appendChild(headRight);
    taskCard.appendChild(head);

    if (!connected) {
      taskCard.appendChild(
        PiyonCards.hint("Görevlerini seçip odaklanmak için Piyon Planner'a bağlan.", "Ayarlar →", () => setPage("settings"))
      );
    } else if (data.error) {
      taskCard.appendChild(el("div", "pc-error", `Planner'a ulaşılamadı: ${data.error}`));
    } else {
      const tasks = data.tasks || [];
      const openTasks = tasks.filter((t) => !t.done);
      const doneTasks = tasks.filter((t) => t.done);

      const list = el("div", "fc-task-list");
      const activeTaskId = st.active ? st.active.taskId : st.draft.taskId;

      // Serbest odak seçeneği
      const freeItem = el("div", `fc-task-item${!activeTaskId ? " is-selected" : ""}`);
      freeItem.append(
        el("span", "fc-task-radio", !activeTaskId ? "●" : "○"),
        el("div", "fc-task-body", "Serbest odak (görevsiz)")
      );
      freeItem.addEventListener("click", () => {
        if (st.active) return;
        st.draft.taskId = null;
        st.draft.taskTitle = "";
        renderPage();
      });
      list.appendChild(freeItem);

      for (const t of openTasks.slice(0, 14)) {
        const selected = activeTaskId === t.id;
        const row = el("div", `fc-task-item${selected ? " is-selected" : ""}${t.overdue ? " is-late" : ""}`);

        const box = el("button", "pc-task-box", t.overdue ? "!" : "");
        box.type = "button";
        box.title = "Tamamlandı olarak işaretle";
        box.addEventListener("click", async (e) => {
          e.stopPropagation();
          box.disabled = true;
          try {
            await PiyonApi.updatePlannerTask(t.id, { done: true });
            if (st.draft.taskId === t.id) {
              st.draft.taskId = null;
              st.draft.taskTitle = "";
            }
            await sync(todayStr());
          } catch (err) {
            PiyonCards.toast(err.message);
            box.disabled = false;
          }
        });

        const body = el("div", "fc-task-body");
        body.appendChild(el("div", "fc-task-title", t.title));
        const meta = el("div", "fc-task-meta");
        if (t.overdue) meta.appendChild(el("span", "hp-tag-late", `gecikmiş · ${PiyonDates.shortDate(t.due_date)}`));
        const worked = fmtWorked(t.worked_seconds);
        if (worked) meta.appendChild(el("span", "hp-tag-worked", `⏱ ${worked}`));
        if (meta.children.length) body.appendChild(meta);

        const acts = el("div", "fc-task-acts");
        if (fullAccess && !st.active) {
          const play = el("button", "fc-icon-btn", "▶");
          play.type = "button";
          play.title = `Bu görev için ${st.draft.duration} dk odak başlat`;
          play.addEventListener("click", (e) => {
            e.stopPropagation();
            start({ taskId: t.id, taskTitle: t.title, mode: "pomo", duration: st.draft.mode === "pomo" ? st.draft.duration : 25 });
          });
          acts.appendChild(play);
        }
        const edit = el("button", "fc-icon-btn", "✎");
        edit.type = "button";
        edit.title = "Görevi düzenle";
        edit.addEventListener("click", (e) => {
          e.stopPropagation();
          PiyonTaskEditor.open(t.id, { onChanged: () => sync(todayStr()) });
        });
        acts.appendChild(edit);

        row.append(box, body, acts);
        row.addEventListener("click", () => {
          if (st.active) {
            PiyonTaskEditor.open(t.id, { onChanged: () => sync(todayStr()) });
            return;
          }
          st.draft.taskId = t.id;
          st.draft.taskTitle = t.title;
          st.draft.mode = "pomo";
          if (!MODES.pomo.presets.includes(st.draft.duration) && st.draft.duration < 10) st.draft.duration = 25;
          renderPage();
        });
        list.appendChild(row);
      }

      if (!openTasks.length) {
        list.appendChild(el("div", "hp-empty", "Bugün için açık görev kalmadı 🎉"));
      }
      if (doneTasks.length) {
        list.appendChild(el("div", "fc-done-count", `✓ Bugün ${doneTasks.length} görev tamamlandı`));
      }
      taskCard.appendChild(list);

      // Hızlı görev ekleme
      const form = el("form", "fc-quick-add");
      const input = el("input", "ai-input");
      input.placeholder = "＋ Bugüne yeni görev ekle…";
      input.maxLength = 200;
      const addBtn = el("button", "pill-btn", "Ekle");
      addBtn.type = "submit";
      form.append(input, addBtn);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const title = input.value.trim();
        if (!title) return;
        addBtn.disabled = true;
        try {
          const created = await PiyonApi.addPlannerTask(title, todayStr());
          input.value = "";
          if (created && created.id && !st.active) {
            st.draft.taskId = created.id;
            st.draft.taskTitle = created.title || title;
          }
          await sync(todayStr());
        } catch (err) {
          PiyonCards.toast(err.message);
        } finally {
          addBtn.disabled = false;
        }
      });
      taskCard.appendChild(form);
    }
    side.appendChild(taskCard);

    // 2) Bugünün Odak Özeti & Alışkanlıkları
    const summaryCard = el("div", "side-card fc-card");
    const f = data && data.focus;
    const mins = (f && f.minutes) || 0;
    const sessions = (f && f.completed_sessions) || 0;
    const goalMins = 100; // 4 pomodoro hedef çubuğu
    const pct = Math.min(100, Math.round((mins / goalMins) * 100));

    const sHead = el("div", "side-card-header hp-header");
    sHead.appendChild(el("span", "", "Bugünün Odak Defteri"));
    sHead.appendChild(el("span", "hp-pomo-pill", `🍅 ${sessions} · ${mins} dk`));
    summaryCard.appendChild(sHead);

    const progWrap = el("div", "fc-goal-wrap");
    const bar = el("div", "fc-goal-bar");
    const fill = el("div", "fc-goal-fill");
    fill.style.width = `${pct}%`;
    bar.appendChild(fill);
    progWrap.append(bar, el("div", "fc-goal-sub", `Günlük ritim: ${mins} / ${goalMins} dk (${sessions}/4 seans)`));
    summaryCard.appendChild(progWrap);

    const taskSessions = (f && f.task_sessions) || [];
    if (taskSessions.length) {
      const hist = el("div", "fc-history");
      for (const s of taskSessions.slice(0, 6)) {
        const item = el("div", "fc-hist-row");
        item.append(
          el("span", "fc-hist-dot", "🍅"),
          el("span", "fc-hist-name", s.taskName || "Serbest odak"),
          el("span", "fc-hist-dur", `${Math.round(s.duration || s.minutes || 25)} dk`)
        );
        hist.appendChild(item);
      }
      summaryCard.appendChild(hist);
    } else {
      summaryCard.appendChild(el("div", "hp-empty", "Bugün tamamlanan pomodoro henüz yok — ilk damlayı başlat."));
    }

    if (data && data.habits && data.habits.length) {
      const hTitle = el("div", "fc-sub-label", "Mola arasında alışkanlıklar");
      const hWrap = el("div", "hp-habits");
      for (const h of data.habits) {
        const chip = el("button", `jr-habit${h.done ? " jr-habit-done" : ""}`);
        chip.type = "button";
        if (h.color) chip.style.setProperty("--habit", h.color);
        chip.append(el("span", "jr-habit-box", h.done ? "✓" : ""), el("span", "", h.name));
        chip.addEventListener("click", async () => {
          chip.disabled = true;
          try {
            await PiyonApi.logPlannerHabit(h.id, todayStr(), !h.done);
            await sync(todayStr());
          } catch (e) {
            PiyonCards.toast(e.message);
            chip.disabled = false;
          }
        });
        hWrap.appendChild(chip);
      }
      summaryCard.append(hTitle, hWrap);
    }
    side.appendChild(summaryCard);

    return side;
  }

  function renderPage() {
    const root = document.getElementById("page-focus");
    if (!root) return;
    root.innerHTML = "";
    const grid = el("div", "fc-grid");
    grid.append(renderStage(st.data), renderSide(st.data));
    root.appendChild(grid);
  }

  // --- yaşam döngüsü & klavye kısayolu ---

  function bindGlobalUi() {
    if (st.mounted) return;
    st.mounted = true;

    const pill = document.getElementById("topbar-focus-pill");
    if (pill) {
      pill.addEventListener("click", () => setPage("focus"));
    }

    window.addEventListener("keydown", (e) => {
      if (state.page !== "focus") return;
      if (e.code !== "Space") return;
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.target.isContentEditable) return;
      e.preventDefault();
      if (st.active) {
        togglePause();
      } else if (st.data && st.data.connected && st.data.full_access) {
        start({
          taskId: st.draft.mode === "pomo" ? st.draft.taskId : null,
          taskTitle: st.draft.mode === "pomo" ? st.draft.taskTitle : "",
          mode: st.draft.mode,
          duration: st.draft.duration,
        });
      }
    });
  }

  function ensureTimers() {
    if (!st.tickTimer) st.tickTimer = setInterval(tick, 1000);
    if (!st.syncTimer) {
      st.syncTimer = setInterval(() => {
        if (state.page === "focus" || st.active || (st.data && st.data.connected)) {
          sync(todayStr());
        }
      }, SYNC_MS);
    }
    if (!st.appTimer) {
      st.appTimer = setInterval(pollCurrentApp, 3000);
    }
  }

  async function load() {
    bindGlobalUi();
    ensureTimers();
    renderTopbarPill();
    renderPage();
    pollCurrentApp();
    await sync(todayStr());
  }

  function leave() {
    renderTopbarPill();
  }

  bindGlobalUi();
  ensureTimers();
  // Açılışta Planner'daki aktif Pomodoro'yu arka planda al (üst çubuk hapı hemen görünsün)
  sync(todayStr());

  return {
    load,
    leave,
    sync,
    start,
    togglePause,
    stop,
    subscribe,
    playWaterDrop,
    remainingSeconds,
    fmtClock,
    getActive: () => st.active,
    getData: () => st.data,
    renderTopbarPill,
    MODE_LABELS: {
      pomo: "🍅 Odak",
      shortBreak: "☕ Kısa mola",
      longBreak: "🌿 Uzun mola",
    },
  };
})();
