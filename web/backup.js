// Piyon Log - Ayarlar → "Yedekleme": parolalı yedek, Google Drive bağlantısı,
// yedekten geri yükleme. İş mantığı backup.py ve gdrive.py'dedir; burası
// durumu çizer ve düğmeleri bağlar. Parola ve Google anahtarı panele hiç
// gelmez; yalnızca "kayıtlı mı" bilgisi gelir.

const PiyonBackup = (() => {
  const { el } = PiyonCards;
  const $ = (id) => document.getElementById(id);
  const ui = {
    status: $("bk-status"),
    passwordForm: $("bk-password-form"),
    password: $("bk-password"),
    password2: $("bk-password2"),
    passwordSave: $("bk-password-save"),
    passwordNote: $("bk-password-note"),
    passwordSet: $("bk-password-set"),
    passwordChange: $("bk-password-change"),
    auto: $("bk-auto"),
    autoLabel: $("bk-auto-label"),
    run: $("bk-run"),
    last: $("bk-last"),
    gStatus: $("bk-g-status"),
    gOff: $("bk-g-off"),
    gOn: $("bk-g-on"),
    gConnect: $("bk-g-connect"),
    gWait: $("bk-g-wait"),
    gEmail: $("bk-g-email"),
    gDisconnect: $("bk-g-disconnect"),
    gError: $("bk-g-error"),
    gClient: $("bk-g-client"),
    gClientId: $("bk-g-client-id"),
    gClientSecret: $("bk-g-client-secret"),
    gClientSave: $("bk-g-client-save"),
    pending: $("bk-pending"),
    pendingText: $("bk-pending-text"),
    restart: $("bk-restart"),
    cancel: $("bk-cancel"),
    lastRestore: $("bk-last-restore"),
    restorePassword: $("bk-restore-password"),
    local: $("bk-local"),
    driveList: $("bk-drive-list"),
    drive: $("bk-drive"),
    feedback: $("bk-feedback"),
  };
  const CONNECT_WAIT_MS = 10 * 60 * 1000;
  const CONNECT_POLL_MS = 2000;
  let st = null;
  let waitTimer = null;

  function show(node, text, ok = true) {
    node.hidden = !text;
    node.textContent = text || "";
    node.classList.toggle("ai-error", !ok);
  }

  const when = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? "" : d.toLocaleString("tr-TR", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
  };
  const megabytes = (bytes) => `${(bytes / 1048576).toFixed(1).replace(".", ",")} MB`;

  /** Bir düğmeyle API çağrısı: meşgul yazısı, hata ve yeni durumla yeniden çizim. */
  async function act(button, busyText, fn, okText = "") {
    show(ui.feedback, "");
    const label = button.textContent;
    button.disabled = true;
    button.textContent = busyText;
    try {
      const data = await fn();
      if (data && data.google) render(data);
      if (okText) show(ui.feedback, okText);
      return data;
    } catch (e) {
      show(ui.feedback, e.message, false);
      return null;
    } finally {
      button.disabled = false;
      button.textContent = label;
    }
  }

  // --- çizim ---

  function render(data) {
    st = data;
    const g = data.google;
    ui.status.textContent = data.last_at ? `son yedek ${when(data.last_at)}` : "henüz yedek yok";
    ui.status.classList.toggle("pl-on", !!data.last_at && !data.last_error);

    ui.passwordForm.hidden = data.has_password;
    ui.passwordSet.hidden = !data.has_password;
    ui.passwordNote.textContent = data.password_unreadable
      ? "Geri yüklenen veritabanındaki parola bu bilgisayarda açılamıyor; yeniden belirle."
      : "";
    ui.auto.checked = data.auto;
    ui.autoLabel.textContent = `Her gün kendiliğinden yedekle (bu bilgisayarda son ${data.keep.local}, Drive'da son ${data.keep.drive} yedek tutulur)`;
    ui.run.disabled = !data.has_password;
    const parts = [];
    if (data.last_error) parts.push(data.last_error);
    else if (data.last_name) parts.push(data.last_name);
    if (g.connected && data.drive_at) parts.push(`Drive'a gönderildi: ${when(data.drive_at)}`);
    ui.last.textContent = parts.join(" · ");
    ui.last.classList.toggle("ai-error", !!data.last_error);

    ui.gStatus.textContent = g.connected ? "bağlı" : "bağlı değil";
    ui.gStatus.classList.toggle("pl-on", g.connected);
    ui.gOn.hidden = !g.connected;
    ui.gOff.hidden = g.connected || !g.client_configured;
    ui.gEmail.textContent = g.email || "bağlı";
    ui.gClient.open = !g.client_configured;
    if (g.client_id && !ui.gClientId.value) ui.gClientId.value = g.client_id;
    show(ui.gError, (g.connected && data.drive_error) || g.connect_error || "", false);
    ui.driveList.hidden = !g.connected;
    if (g.connected || !waitTimer) stopWaiting();

    ui.pending.hidden = !data.pending;
    if (data.pending) {
      const p = data.pending;
      const range = p.first ? ` (${p.first} – ${p.last}, ${p.sessions} oturum)` : "";
      ui.pendingText.textContent = `Geri yüklemeye hazır: ${p.name}${range}. Piyon Log yeniden başlayınca uygulanır; şimdiki veritabanı silinmez, restore klasörüne taşınır.`;
    }
    const lr = data.last_restore;
    ui.lastRestore.hidden = !lr;
    if (lr) ui.lastRestore.textContent = `Son geri yükleme: ${lr.name} (${when(lr.restored_at)}). Önceki veritabanı: ${lr.previous || "—"}`;
    renderFiles(ui.local, data.local, (f) => ({ name: f.name }), "Bu bilgisayarda yedek yok.");
  }

  function renderFiles(box, files, target, emptyText) {
    box.innerHTML = "";
    if (!files.length) {
      box.appendChild(el("div", "settings-text bk-small", emptyText));
      return;
    }
    for (const f of files) {
      const row = el("div", "bk-file");
      row.append(el("span", "bk-file-name", f.name), el("span", "bk-file-meta", `${when(f.created_at)} · ${megabytes(f.size)}`));
      const btn = el("button", "pill-btn", "Geri yükle");
      btn.type = "button";
      btn.addEventListener("click", () => restore(btn, f, target(f)));
      row.appendChild(btn);
      box.appendChild(row);
    }
  }

  // --- olaylar ---

  async function savePassword() {
    const a = ui.password.value;
    if (a !== ui.password2.value) {
      show(ui.feedback, "Parolalar aynı değil.", false);
      return;
    }
    if (st && st.has_password && !confirm("Parola değişsin mi? Eski yedekler eski parolayla açılır; yenileri bu parolayla şifrelenir.")) return;
    const data = await act(ui.passwordSave, "kaydediliyor…", () => PiyonApi.setBackupPassword(a), "Parola kaydedildi. Şimdi bir yedek alabilirsin.");
    if (data) ui.password.value = ui.password2.value = "";
  }

  async function restore(button, file, target) {
    const question =
      `${file.name} geri yüklensin mi?\n\nPiyon Log yeniden başlayınca bu yedek şimdiki veritabanının yerine geçer. ` +
      "Yedekten sonraki kayıtlar yeni veritabanında olmaz ama şimdiki veritabanı silinmez, restore klasöründe durur.";
    if (!confirm(question)) return;
    const body = { password: ui.restorePassword.value, ...target };
    const data = await act(button, "hazırlanıyor…", () => PiyonApi.restoreBackup(body));
    if (data) ui.restorePassword.value = "";
  }

  function stopWaiting(text = "", ok = true) {
    clearInterval(waitTimer);
    waitTimer = null;
    ui.gConnect.disabled = false;
    show(ui.gWait, text, ok);
  }

  function waitForGoogle() {
    const startedAt = Date.now();
    clearInterval(waitTimer);
    waitTimer = setInterval(async () => {
      if (Date.now() - startedAt > CONNECT_WAIT_MS) {
        stopWaiting("Süre doldu. Yeniden \"Google Drive'a bağlan\"a basabilirsin.", false);
        return;
      }
      let data;
      try {
        data = await PiyonApi.backupStatus();
      } catch (e) {
        return; // bir sonraki denemede
      }
      if (data.google.connected) {
        stopWaiting();
        render(data);
        show(ui.feedback, "Google Drive'a bağlandı ✓ Sonraki yedekler Drive'a da gidecek.");
      } else if (data.google.connect_error || !data.google.waiting) {
        stopWaiting(data.google.connect_error || "Bağlantı tamamlanmadı.", false);
      }
    }, CONNECT_POLL_MS);
  }

  ui.passwordSave.addEventListener("click", savePassword);
  ui.passwordChange.addEventListener("click", () => {
    ui.passwordForm.hidden = false;
    ui.passwordSet.hidden = true;
    ui.password.focus();
  });
  ui.auto.addEventListener("change", async () => {
    try {
      render(await PiyonApi.setBackupOptions({ auto: ui.auto.checked }));
    } catch (e) {
      ui.auto.checked = !ui.auto.checked;
      show(ui.feedback, e.message, false);
    }
  });
  ui.run.addEventListener("click", () => act(ui.run, "yedekleniyor…", () => PiyonApi.runBackup(), "Yedek alındı ✓"));

  ui.gClientSave.addEventListener("click", () =>
    act(ui.gClientSave, "kaydediliyor…", async () => {
      const data = await PiyonApi.saveGoogleClient(ui.gClientId.value, ui.gClientSecret.value);
      ui.gClientSecret.value = "";
      return data;
    }, "Google istemcisi kaydedildi. Şimdi \"Google Drive'a bağlan\".")
  );
  ui.gConnect.addEventListener("click", async () => {
    const data = await act(ui.gConnect, "açılıyor…", () => PiyonApi.connectGoogle());
    if (!data) return;
    ui.gConnect.disabled = true;
    show(ui.gWait, "Tarayıcında Google açıldı. Hesabını seçip izin ver; bağlantı kurulunca burası kendiliğinden güncellenir…");
    waitForGoogle();
  });
  ui.gDisconnect.addEventListener("click", () => {
    if (!confirm("Google Drive bağlantısı kesilsin mi? Drive'daki yedekler yerinde kalır; yeni yedekler yalnızca bu bilgisayarda tutulur.")) return;
    act(ui.gDisconnect, "kesiliyor…", () => PiyonApi.disconnectGoogle(), "Google Drive bağlantısı kesildi.");
  });

  ui.driveList.addEventListener("click", async () => {
    const data = await act(ui.driveList, "yükleniyor…", () => PiyonApi.driveBackups());
    if (data) renderFiles(ui.drive, data, (f) => ({ name: f.name, drive_id: f.id }), "Drive'da yedek yok.");
  });
  ui.restart.addEventListener("click", () =>
    act(ui.restart, "yeniden başlıyor…", () => PiyonApi.restartApp(), "Piyon Log yeniden başlıyor…")
  );
  ui.cancel.addEventListener("click", () => act(ui.cancel, "…", () => PiyonApi.cancelRestore(), "Geri yükleme iptal edildi."));

  return {
    /** Ayarlar sayfası her açıldığında çağrılır. */
    async load() {
      show(ui.feedback, "");
      try {
        render(await PiyonApi.backupStatus());
      } catch (e) {
        show(ui.feedback, e.message, false);
      }
    },
  };
})();
