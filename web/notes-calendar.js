// Piyon Log - Notlar sayfasının küçük ay takvimi.
// Notu olan günler noktayla işaretlenir; bir güne tıklayınca o günün notu
// açılır (yoksa boş bir sayfa; yazınca günlük notu olarak kaydedilir).
// Sadece çizer ve tıklamayı bildirir; notları notes.js yönetir.

const PiyonNotesCalendar = (() => {
  const { el } = PiyonCards;
  const D = PiyonDates;

  /**
   * @param {HTMLElement} root  takvimin çizileceği kutu
   * @param {(date: string) => void} onPick  bir gün seçilince
   */
  function create(root, onPick) {
    const st = { month: D.monthStart(todayStr()), marks: new Set(), selected: null };

    function navButton(label, title, delta) {
      const btn = el("button", "nc-nav", label);
      btn.type = "button";
      btn.title = title;
      btn.addEventListener("click", () => {
        st.month = delta ? D.addMonths(st.month, delta) : D.monthStart(todayStr());
        render();
      });
      return btn;
    }

    function dayCell(day, today) {
      const cell = el("button", "nc-day", String(D.parse(day).getDate()));
      cell.type = "button";
      cell.title = D.dayTitle(day, today) + (st.marks.has(day) ? " · notu var" : "");
      if (day.slice(0, 7) !== st.month.slice(0, 7)) cell.classList.add("nc-other");
      if (day === today) cell.classList.add("nc-today");
      if (day === st.selected) cell.classList.add("nc-selected");
      if (st.marks.has(day)) cell.classList.add("nc-marked");
      cell.addEventListener("click", () => onPick(day));
      return cell;
    }

    function render() {
      const today = todayStr();
      root.innerHTML = "";
      const head = el("div", "nc-head");
      const title = el("button", "nc-title", D.monthTitle(st.month));
      title.type = "button";
      title.title = "Bu aya dön";
      title.addEventListener("click", () => {
        st.month = D.monthStart(today);
        render();
      });
      head.append(navButton("‹", "Önceki ay", -1), title, navButton("›", "Sonraki ay", 1));

      const grid = el("div", "nc-grid");
      for (const name of D.HAFTA_BASLIKLARI) grid.appendChild(el("div", "nc-weekday", name.slice(0, 2)));
      const last = D.sundayOf(D.monthEnd(st.month));
      for (let day = D.mondayOf(st.month); day <= last; day = D.add(day, 1)) grid.appendChild(dayCell(day, today));
      root.append(head, grid);
    }

    render();
    return {
      /** Notu olan günler ("YYYY-MM-DD" kümesi). */
      setMarks(days) {
        st.marks = new Set(days);
        render();
      },
      /** Seçili gün (yoksa null); takvim o güne kayar. */
      setSelected(day) {
        st.selected = day;
        if (day) st.month = D.monthStart(day);
        render();
      },
    };
  }

  return { create };
})();
