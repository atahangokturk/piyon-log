// Piyon Log - tarih yardımcıları ("YYYY-MM-DD" metinleri, yerel saat).
// Haftalar pazartesi başlar; haftalık özetler haftanın pazar gününe kaydedilir.

const PiyonDates = (() => {
  const GUNLER = ["Pazar", "Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi"];
  const KISA_GUNLER = ["Paz", "Pzt", "Sal", "Çar", "Per", "Cum", "Cmt"];
  const HAFTA_BASLIKLARI = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"];
  const AYLAR = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
  ];

  const parse = (s) => {
    const [y, m, d] = s.split("-").map(Number);
    return new Date(y, m - 1, d);
  };
  const fmt = (d) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

  const add = (s, n) => {
    const d = parse(s);
    d.setDate(d.getDate() + n);
    return fmt(d);
  };
  const weekdayIndex = (s) => (parse(s).getDay() + 6) % 7; // pazartesi = 0
  const mondayOf = (s) => add(s, -weekdayIndex(s));
  const sundayOf = (s) => add(mondayOf(s), 6);
  const monthStart = (s) => `${s.slice(0, 7)}-01`;
  const monthEnd = (s) => {
    const d = parse(monthStart(s));
    return fmt(new Date(d.getFullYear(), d.getMonth() + 1, 0));
  };
  const addMonths = (s, n) => {
    const d = parse(monthStart(s));
    return fmt(new Date(d.getFullYear(), d.getMonth() + n, 1));
  };
  const max = (a, b) => (a > b ? a : b);

  /** "9 Aralık, Çarşamba" (bugünse başına "Bugün · "). */
  function dayTitle(s, today = null) {
    const d = parse(s);
    const prefix = today && s === today ? "Bugün · " : "";
    return `${prefix}${d.getDate()} ${AYLAR[d.getMonth()]}, ${GUNLER[d.getDay()]}`;
  }

  /** "Çar" */
  const weekdayShort = (s) => KISA_GUNLER[parse(s).getDay()];
  /** "9 Ara" */
  const shortDate = (s) => `${parse(s).getDate()} ${AYLAR[parse(s).getMonth()].slice(0, 3)}`;
  const monthTitle = (s) => `${AYLAR[parse(s).getMonth()]} ${parse(s).getFullYear()}`;
  const weekdayName = (s) => GUNLER[parse(s).getDay()];

  /** "8 – 14 Aralık 2026" ya da "29 Aralık – 4 Ocak 2027" */
  function rangeTitle(a, b) {
    const da = parse(a);
    const db = parse(b);
    if (da.getMonth() === db.getMonth()) {
      return `${da.getDate()} – ${db.getDate()} ${AYLAR[db.getMonth()]} ${db.getFullYear()}`;
    }
    return `${da.getDate()} ${AYLAR[da.getMonth()]} – ${db.getDate()} ${AYLAR[db.getMonth()]} ${db.getFullYear()}`;
  }

  /** "bugün", "dün", "yarın", "3 gün önce", "5 gün sonra" */
  function relativeDay(s, today) {
    const n = Math.round((parse(s) - parse(today)) / 86400000);
    if (n === 0) return "bugün";
    if (n === -1) return "dün";
    if (n === 1) return "yarın";
    return n < 0 ? `${-n} gün önce` : `${n} gün sonra`;
  }

  /** Takvim rengi için 0-4 yoğunluk seviyesi. */
  function level(seconds) {
    const h = seconds / 3600;
    if (h <= 0) return 0;
    if (h < 1) return 1;
    if (h < 3) return 2;
    if (h < 6) return 3;
    return 4;
  }

  return {
    HAFTA_BASLIKLARI, AYLAR,
    parse, fmt, add, weekdayIndex, mondayOf, sundayOf, monthStart, monthEnd, addMonths, max,
    dayTitle, weekdayShort, shortDate, monthTitle, weekdayName, rangeTitle, relativeDay, level,
  };
})();
