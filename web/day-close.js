// Piyon Log - "Günü Kapat": günün gerçek kayıtlarıyla Piyon Planner'daki
// görev ve alışkanlıkları karşılaştırıp tek tıkla uygulanabilir senkron
// önerileri sunan pencere. Kullanıcı "Uygula" demeden Planner'da hiçbir şey
// değiştirilmez.

const PiyonDayClose = (() => {
  const { el } = PiyonCards;
  let modal = null;
  let ui = null;
  let onChangedCb = null;

  function build() {
    if (modal) return;
    modal = el("div", "dc-backdrop");
    modal.hidden = true;
    const box = el("div", "dc-modal");
    box.setAttribute("role", "dialog");

    const head = el("header", "dc-head");
    const title = el("div", "dc-title", "🌙 Günü kapat");
    const closeBtn = el("button", "date-nav-btn", "✕");
    closeBtn.type = "button";
    closeBtn.title = "Kapat (Esc)";
    head.append(title, closeBtn);

    const body = el("div", "dc-body");
    box.append(head, body);
    modal.appendChild(box);
    document.body.appendChild(modal);

    const close = () => {
      modal.hidden = true;
    };
    closeBtn.addEventListener("click", close);
    modal.addEventListener("click", (e) => {
      if (e.target === modal) close();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !modal.hidden) close();
    });
    ui = { title, body, close };
  }

  function renderResult(data) {
    ui.body.innerHTML = "";
    if (data.summary) {
      const sum = el("div", "dc-summary md-body");
      sum.innerHTML = PiyonMarkdown.render(data.summary);
      ui.body.appendChild(sum);
    }
    const items = data.proposals || [];
    if (!items.length) {
      ui.body.appendChild(
        el("div", "dc-empty", "Bugün için Planner'da güncellenecek açık bir öneri çıkmadı — günün zaten derli toplu görünüyor.")
      );
      return;
    }

    const list = el("div", "dc-proposals");
    const errEl = el("div", "pc-error");
    errEl.hidden = true;

    async function applyOne(index) {
      const updated = await PiyonApi.applyCloseDayProposal(items[index]);
      items[index] = updated;
      if (onChangedCb) onChangedCb();
    }

    function draw() {
      list.innerHTML = "";
      const pending = items
        .map((it, i) => (PiyonCards.proposalApplied(it) ? -1 : i))
        .filter((i) => i >= 0);

      if (pending.length > 1) {
        const allBtn = el("button", "pill-btn pill-btn-accent dc-apply-all", `Hepsini uygula (${pending.length})`);
        allBtn.type = "button";
        allBtn.addEventListener("click", async () => {
          allBtn.disabled = true;
          allBtn.textContent = "uygulanıyor…";
          errEl.hidden = true;
          for (const idx of pending) {
            try {
              await applyOne(idx);
            } catch (e) {
              errEl.hidden = false;
              errEl.textContent = e.message || "Bir öneri uygulanamadı.";
              break;
            }
          }
          draw();
        });
        list.appendChild(allBtn);
      }

      items.forEach((item, idx) => {
        list.appendChild(
          PiyonCards.proposal(item, {
            onApply: async () => {
              await applyOne(idx);
              draw();
            },
          })
        );
      });
    }

    draw();
    ui.body.append(errEl, list);
  }

  async function open(dateStr, { onChanged = null } = {}) {
    build();
    onChangedCb = onChanged;
    ui.title.textContent = `🌙 Günü kapat · ${PiyonDates.dayTitle(dateStr)}`;
    ui.body.innerHTML = "";
    const loading = el("div", "dc-loading", "Günün kayıtları ile Piyon Planner karşılaştırılıyor…");
    ui.body.appendChild(loading);
    modal.hidden = false;

    try {
      const data = await PiyonApi.closeDayReview(dateStr);
      renderResult(data);
    } catch (e) {
      ui.body.innerHTML = "";
      const err = el("div", "pc-error", e.message || "Karşılaştırma yapılamadı.");
      const retry = el("button", "pill-btn", "Tekrar dene");
      retry.type = "button";
      retry.addEventListener("click", () => open(dateStr, { onChanged }));
      ui.body.append(err, retry);
    }
  }

  return { open };
})();
