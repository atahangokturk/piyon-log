"""
Piyon Log - SQLite veritabanı katmanı.

Oturumların (session) yazılması ve raporlama için okunması burada yapılır.
Veritabanı SQLCipher ile şifrelenir (bkz. crypto_key.py); anahtar bu Windows
hesabına DPAPI ile bağlı olarak saklanır.
"""

import shutil
import sqlite3  # sadece eski düz-metin veritabanını taşımak için kullanılır
import threading
from contextlib import contextmanager
from datetime import date, timedelta

from sqlcipher3 import dbapi2 as sqlcipher

import config
import crypto_key

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    start_ts   TEXT NOT NULL,      -- ISO 8601, ör. 2026-08-28T14:03:12
    end_ts     TEXT NOT NULL,
    duration_s INTEGER NOT NULL,   -- saniye
    app        TEXT,               -- ör. blender.exe, chrome.exe
    title      TEXT,               -- pencere başlığı (redakte edilmiş)
    project    TEXT,               -- eşleşen Piyon projesi (yoksa NULL)
    text       TEXT,               -- o oturumda yazılan redakte metin (yoksa boş)
    url        TEXT                -- tarayıcı sekmesinin adresi, sorgusuz (yoksa NULL)
);

CREATE INDEX IF NOT EXISTS idx_sessions_start ON sessions(start_ts);

CREATE TABLE IF NOT EXISTS project_keywords (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    keyword TEXT NOT NULL UNIQUE,   -- pencere başlığında aranan anahtar kelime (küçük harf)
    project TEXT NOT NULL           -- eşleşince atanacak proje adı
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS ai_reports (
    date       TEXT NOT NULL,       -- raporun ait olduğu gün (haftalıkta: son gün)
    kind       TEXT NOT NULL,       -- 'day' | 'week' | 'month' | 'diary' (günlük yazısı) | 'plan'
    content    TEXT NOT NULL,       -- modelin markdown çıktısı
    model      TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (date, kind)
);

CREATE TABLE IF NOT EXISTS journal_notes (
    date       TEXT PRIMARY KEY,    -- YYYY-MM-DD
    content    TEXT NOT NULL,       -- kullanıcının kendi notu (markdown)
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL DEFAULT '',
    content    TEXT NOT NULL DEFAULT '',   -- markdown
    pinned     INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_facts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    category   TEXT NOT NULL,      -- 'kisi' | 'proje' | 'tercih' | 'hedef' | 'diger'
    content    TEXT NOT NULL,
    source     TEXT,               -- 'elle' | 'ozet:2026-12-08' | 'sohbet:3' ...
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL DEFAULT 'Yeni sohbet',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    role       TEXT NOT NULL,      -- 'user' | 'assistant'
    content    TEXT NOT NULL,
    extra      TEXT,               -- JSON: görev önerileri vb.
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON chat_messages(session_id);
"""

# Eski veritabanlarına sonradan eklenen sütunlar: (tablo, sütun, tip).
_ADDED_COLUMNS = [
    ("sessions", "url", "TEXT"),
    # kullanıcı metni elle düzelttiyse zamanı; yeniden üretimde sorulur
    ("ai_reports", "edited_at", "TEXT"),
]


def _seed_project_keywords():
    """config.PROJECT_MAP'ten varsayılan eşleşmeleri yükler.

    Yalnızca tablo İLK KEZ oluşturulduğunda çağrılır (bkz. init_db). Satır
    sayısına değil tablonun var olup olmadığına bakılır — yoksa kullanıcı
    panelden bilerek tüm kuralları sildiğinde (tablo var ama boş), bir
    sonraki açılışta varsayılanlar sessizce geri gelirdi. Bu gerçek bir
    hataydı ve düzeltildi.
    """
    with get_connection() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO project_keywords (keyword, project) VALUES (?, ?)",
            list(config.PROJECT_MAP.items()),
        )
        conn.commit()


def _is_plaintext_sqlite(path) -> bool:
    """Dosya, standart (şifresiz) sqlite3 ile açılabiliyor mu?"""
    try:
        conn = sqlite3.connect(str(path))
        conn.execute("SELECT count(*) FROM sqlite_master")
        conn.close()
        return True
    except sqlite3.DatabaseError:
        return False


def _migrate_plaintext_to_encrypted(key: str):
    """Eski, şifresiz bir data/log.db varsa SQLCipher ile şifreli hâline taşır.

    Orijinal dosya `log.db.bak` olarak korunur; taşıma sırasında herhangi bir
    sorun olursa hiçbir şey silinmez, sadece taşıma atlanır.
    """
    path = config.DB_PATH
    if not path.exists() or not _is_plaintext_sqlite(path):
        return

    backup_path = path.with_suffix(".db.bak")
    shutil.copy2(path, backup_path)

    tmp_path = path.with_suffix(".db.encrypting")
    if tmp_path.exists():
        tmp_path.unlink()

    conn = sqlcipher.connect(str(path))
    try:
        conn.execute("ATTACH DATABASE ? AS encrypted KEY ?", (str(tmp_path), key))
        conn.execute("SELECT sqlcipher_export('encrypted')")
        conn.execute("DETACH DATABASE encrypted")
    except sqlcipher.OperationalError:
        # Bazı sqlcipher3 sürümlerinde ATTACH ... KEY parametreli sorguyu
        # desteklemiyor; anahtar hex olduğundan doğrudan gömmek güvenlidir.
        conn.execute(f'ATTACH DATABASE ? AS encrypted KEY "{key}"', (str(tmp_path),))
        conn.execute("SELECT sqlcipher_export('encrypted')")
        conn.execute("DETACH DATABASE encrypted")
    finally:
        conn.close()

    path.unlink()
    tmp_path.rename(path)


# --- bağlantı havuzu ---
#
# Şifreli bağlantı açmak pahalıdır: SQLCipher her açılışta anahtarı
# PBKDF2 ile türetir (~0,3 sn). Panelin tek bir isteği birkaç sorgu
# yaptığı için bağlantılar kapatılmaz, küçük bir havuzda tekrar kullanılır.
# Bir bağlantıyı aynı anda yalnızca onu havuzdan alan iş parçacığı kullanır.

POOL_SIZE = 4
_pool_lock = threading.Lock()
_pool: list = []  # boşta bekleyen açık bağlantılar
_pool_path: str | None = None  # havuzdaki bağlantıların dosyası


def _open_connection():
    key = crypto_key.get_or_create_key()
    conn = sqlcipher.connect(str(config.DB_PATH), check_same_thread=False)
    # PRAGMA parametreli sorguyu desteklemez; anahtar secrets.token_hex ile
    # üretildiği için yalnızca [0-9a-f] içerir, doğrudan gömülmesi güvenlidir.
    conn.execute(f'PRAGMA key = "{key}"')
    return conn


def close_pool():
    """Havuzdaki bütün bağlantıları kapatır (ör. dosya taşınmadan önce)."""
    with _pool_lock:
        idle = _pool[:]
        _pool.clear()
    for conn in idle:
        conn.close()


def _release(conn, path: str):
    """Bağlantıyı temiz hâlde havuza geri koyar; olmuyorsa kapatır."""
    try:
        if conn.in_transaction:
            conn.rollback()  # commit edilmemiş iş, eskiden close() ile de atılırdı
        conn.row_factory = None
    except sqlcipher.Error:
        conn.close()
        return
    with _pool_lock:
        if path == _pool_path and len(_pool) < POOL_SIZE:
            _pool.append(conn)
            return
    conn.close()


@contextmanager
def get_connection():
    """Şifreli bir bağlantı verir (havuzdan ya da yeni açarak)."""
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    global _pool_path
    path = str(config.DB_PATH)
    conn = None
    stale = []
    with _pool_lock:
        if _pool_path != path:  # testler gibi, dosya yolu değiştiyse
            stale, _pool[:] = _pool[:], []
            _pool_path = path
        if _pool:
            conn = _pool.pop()
    for old in stale:
        old.close()
    if conn is None:
        conn = _open_connection()
    try:
        yield conn
    finally:
        _release(conn, path)


def init_db():
    """Veritabanı ve tabloları (yoksa) oluşturur.

    Eski, şifresiz bir veritabanı bulunursa (önceki sürümlerden kalma)
    burada bir kereliğine şifreli hâle taşınır. Varsayılan proje kuralları
    da yalnızca tablo ilk kez oluşturulduğunda bir kereliğine eklenir.
    """
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    key = crypto_key.get_or_create_key()
    close_pool()  # taşıma dosyayı değiştirebilir
    _migrate_plaintext_to_encrypted(key)

    with get_connection() as conn:
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='project_keywords'"
        )
        is_first_run = cur.fetchone() is None
        conn.executescript(SCHEMA)
        _add_missing_columns(conn)
        conn.commit()

    if is_first_run:
        _seed_project_keywords()


def _add_missing_columns(conn):
    """Önceki sürümlerden gelen tablolara yeni sütunları ekler (veri silinmez)."""
    for table, column, col_type in _ADDED_COLUMNS:
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def insert_session(session: dict):
    """Tek bir oturumu veritabanına yazar.

    session dict anahtarları: start_ts, end_ts, duration_s, app, title,
    project, text, url (url opsiyonel)
    """
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO sessions (start_ts, end_ts, duration_s, app, title, project, text, url)
            VALUES (:start_ts, :end_ts, :duration_s, :app, :title, :project, :text, :url)
            """,
            {"url": None, **session},
        )
        conn.commit()


def get_sessions_for_day(date_str: str):
    """'2026-08-28' formatındaki gün için tüm oturumları başlangıç zamanına göre döner."""
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            """
            SELECT * FROM sessions
            WHERE start_ts LIKE ?
            ORDER BY start_ts ASC
            """,
            (f"{date_str}%",),
        )
        return [dict(row) for row in cur.fetchall()]


def get_project_totals(date_str: str):
    """O güne ait projelere göre toplam süreyi (saniye) döner: {proje: saniye}."""
    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT COALESCE(project, 'Diğer') AS proje, SUM(duration_s) AS toplam
            FROM sessions
            WHERE start_ts LIKE ?
            GROUP BY proje
            ORDER BY toplam DESC
            """,
            (f"{date_str}%",),
        )
        return {row[0]: row[1] for row in cur.fetchall()}


def get_app_totals(date_str: str):
    """O güne ait uygulamalara göre toplam süreyi (saniye) döner: {uygulama: saniye}."""
    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT COALESCE(app, 'Bilinmeyen') AS uygulama, SUM(duration_s) AS toplam
            FROM sessions
            WHERE start_ts LIKE ?
            GROUP BY uygulama
            ORDER BY toplam DESC
            """,
            (f"{date_str}%",),
        )
        return {row[0]: row[1] for row in cur.fetchall()}


def get_text_volume(since: str) -> list[tuple]:
    """`since` gününden bu yana metin yazılan oturumlar, (uygulama, adres,
    gün) başına toplam karakter: [(app, url, gun, karakter), ...]."""
    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT app, url, substr(start_ts, 1, 10) AS gun, SUM(LENGTH(text))
            FROM sessions
            WHERE start_ts >= ? AND text IS NOT NULL AND text != ''
            GROUP BY app, url, gun
            """,
            (since,),
        )
        return cur.fetchall()


def search_sessions(
    query: str | None = None,
    project: str | None = None,
    app: str | None = None,
    limit: int = 200,
):
    """Başlık/metinde ifade arar ve/veya proje ya da uygulamaya göre filtreler.

    Filtreler tüm günler içinde (tarihe bakılmaksızın) uygulanır.
    """
    conditions = []
    params: list = []

    if query:
        conditions.append("(text LIKE ? OR title LIKE ? OR url LIKE ?)")
        like = f"%{query}%"
        params.extend([like, like, like])

    if project:
        if project == "Diğer":
            conditions.append("project IS NULL")
        else:
            conditions.append("project = ?")
            params.append(project)

    if app:
        conditions.append("app = ?")
        params.append(app)

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)

    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            f"SELECT * FROM sessions {where} ORDER BY start_ts DESC LIMIT ?",
            params,
        )
        return [dict(row) for row in cur.fetchall()]


def update_session_project(session_id: int, project: str | None):
    """Bir oturumun proje etiketini elle günceller (panelden düzenleme için)."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE sessions SET project = ? WHERE id = ?",
            (project or None, session_id),
        )
        conn.commit()


def get_project_keywords():
    """Tüm proje eşleştirme kurallarını döner: [{id, keyword, project}, ...]."""
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute("SELECT id, keyword, project FROM project_keywords ORDER BY project, keyword")
        return [dict(row) for row in cur.fetchall()]


def match_project(title: str):
    """Pencere başlığına göre eşleşen projeyi döner (veritabanındaki kurallara göre)."""
    if not title:
        return None
    lowered = title.lower()
    for row in get_project_keywords():
        if row["keyword"].lower() in lowered:
            return row["project"]
    return None


def add_project_keyword(keyword: str, project: str):
    """Yeni bir proje eşleştirme kuralı ekler. Aynı anahtar kelime zaten varsa günceller."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO project_keywords (keyword, project) VALUES (?, ?)
            ON CONFLICT(keyword) DO UPDATE SET project = excluded.project
            """,
            (keyword.lower().strip(), project.strip()),
        )
        conn.commit()


def apply_keyword_retroactively(keyword: str, project: str) -> int:
    """Yeni eklenen bir kuralı GEÇMİŞTEKİ kayıtlara da uygular.

    Yalnızca henüz hiçbir projeye atanmamış (project IS NULL) oturumları
    günceller — elle veya başka bir kuralla zaten sınıflandırılmış bir
    kaydın üzerine yazmaz. Güncellenen satır sayısını döner.
    """
    like = f"%{keyword.lower().strip()}%"
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE sessions
            SET project = ?
            WHERE project IS NULL AND LOWER(title) LIKE ?
            """,
            (project.strip(), like),
        )
        conn.commit()
        return cur.rowcount


def delete_project_keyword(keyword_id: int):
    with get_connection() as conn:
        conn.execute("DELETE FROM project_keywords WHERE id = ?", (keyword_id,))
        conn.commit()


def get_app_summary():
    """Tüm zamanlar için uygulama bazında özet döner: toplam süre, oturum
    sayısı, ilk ve son görülen gün."""
    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT COALESCE(app, 'Bilinmeyen') AS uygulama,
                   SUM(duration_s) AS toplam,
                   COUNT(*) AS oturum_sayisi,
                   MIN(start_ts) AS ilk,
                   MAX(start_ts) AS son
            FROM sessions
            GROUP BY uygulama
            ORDER BY toplam DESC
            """
        )
        return [
            {
                "app": row[0],
                "total_seconds": row[1],
                "session_count": row[2],
                "first_date": (row[3] or "")[:10],
                "last_date": (row[4] or "")[:10],
            }
            for row in cur.fetchall()
        ]


def get_daily_totals(days: int = 30):
    """Son N gün için günlük toplam süreyi döner: [{date, total_seconds}, ...]
    (eskiden yeniye). Veri olmayan günler de 0 saniye olarak dahil edilir —
    ısı haritasının her zaman tam N günlük bir grid olması içindir."""
    today = date.today()
    date_list = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]

    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT substr(start_ts, 1, 10) AS gun, SUM(duration_s) AS toplam
            FROM sessions
            WHERE substr(start_ts, 1, 10) >= ?
            GROUP BY gun
            """,
            (date_list[0],),
        )
        totals = {row[0]: row[1] for row in cur.fetchall()}

    return [{"date": d, "total_seconds": totals.get(d, 0)} for d in date_list]


def get_daily_metrics(days: int = 14):
    """Son N gün için toplam süre, odak süresi, derin çalışma süresi ve
    oturum sayısını döner (metrik kartlarındaki mini grafik/karşılaştırma
    için). Veri olmayan günler sıfırlarla doldurulur."""
    today = date.today()
    date_list = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]

    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT
                substr(start_ts, 1, 10) AS gun,
                SUM(duration_s) AS toplam,
                SUM(CASE WHEN duration_s >= ? THEN duration_s ELSE 0 END) AS odakli,
                SUM(CASE WHEN duration_s >= ? THEN duration_s ELSE 0 END) AS derin,
                COUNT(*) AS oturum_sayisi
            FROM sessions
            WHERE substr(start_ts, 1, 10) >= ?
            GROUP BY gun
            """,
            (config.FOCUS_MIN_SESSION_S, config.DEEP_WORK_MIN_SESSION_S, date_list[0]),
        )
        rows = {
            row[0]: {
                "total_seconds": row[1],
                "focus_seconds": row[2],
                "deep_work_seconds": row[3],
                "session_count": row[4],
            }
            for row in cur.fetchall()
        }

    empty = {"total_seconds": 0, "focus_seconds": 0, "deep_work_seconds": 0, "session_count": 0}
    return [{"date": d, **rows.get(d, empty)} for d in date_list]


def get_project_summary():
    """Tüm zamanlar için proje bazında özet döner: toplam süre, oturum
    sayısı, ilk ve son görülen gün."""
    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT COALESCE(project, 'Diğer') AS proje,
                   SUM(duration_s) AS toplam,
                   COUNT(*) AS oturum_sayisi,
                   MIN(start_ts) AS ilk,
                   MAX(start_ts) AS son
            FROM sessions
            GROUP BY proje
            ORDER BY toplam DESC
            """
        )
        return [
            {
                "project": row[0],
                "total_seconds": row[1],
                "session_count": row[2],
                "first_date": (row[3] or "")[:10],
                "last_date": (row[4] or "")[:10],
            }
            for row in cur.fetchall()
        ]


# --- ayarlar (anahtar/değer) ---


def get_settings(prefix: str = "") -> dict:
    """Belirtilen önekle başlayan tüm ayarları döner: {anahtar: değer}."""
    with get_connection() as conn:
        cur = conn.execute("SELECT key, value FROM settings WHERE key LIKE ?", (f"{prefix}%",))
        return {row[0]: row[1] for row in cur.fetchall()}


def set_settings(values: dict):
    """Birden fazla ayarı tek seferde yazar (varsa üzerine)."""
    with get_connection() as conn:
        conn.executemany(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            list(values.items()),
        )
        conn.commit()


# --- yapay zekâ raporları ---


_REPORT_COLUMNS = "date, kind, content, model, created_at, edited_at"


def get_ai_report(date_str: str, kind: str):
    """Kaydedilmiş bir yapay zekâ raporunu döner; yoksa None."""
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            f"SELECT {_REPORT_COLUMNS} FROM ai_reports WHERE date = ? AND kind = ?",
            (date_str, kind),
        )
        row = cur.fetchone()
        return dict(row) if row else None


def save_ai_report(date_str: str, kind: str, content: str, model: str, created_at: str):
    """Yeni üretilen raporu yazar (varsa üzerine); elle düzeltme işareti sıfırlanır."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO ai_reports (date, kind, content, model, created_at, edited_at)
            VALUES (?, ?, ?, ?, ?, NULL)
            ON CONFLICT(date, kind) DO UPDATE SET
                content = excluded.content,
                model = excluded.model,
                created_at = excluded.created_at,
                edited_at = NULL
            """,
            (date_str, kind, content, model, created_at),
        )
        conn.commit()


def get_ai_reports_between(start: str, end: str, kind: str = "day") -> dict:
    """[start, end] aralığındaki raporlar: {tarih: rapor}."""
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            f"SELECT {_REPORT_COLUMNS} FROM ai_reports WHERE kind = ? AND date BETWEEN ? AND ?",
            (kind, start, end),
        )
        return {row["date"]: dict(row) for row in cur.fetchall()}


def update_ai_report_content(date_str: str, kind: str, content: str, edited_at: str | None = None) -> bool:
    """Raporun metnini değiştirir. `edited_at` verilirse (kullanıcı elle
    düzeltti) o da yazılır. Rapor yoksa False döner."""
    with get_connection() as conn:
        if edited_at:
            cur = conn.execute(
                "UPDATE ai_reports SET content = ?, edited_at = ? WHERE date = ? AND kind = ?",
                (content, edited_at, date_str, kind),
            )
        else:
            cur = conn.execute(
                "UPDATE ai_reports SET content = ? WHERE date = ? AND kind = ?",
                (content, date_str, kind),
            )
        conn.commit()
        return cur.rowcount > 0


# --- günlük notları ---


def get_note(date_str: str):
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        row = conn.execute(
            "SELECT date, content, updated_at FROM journal_notes WHERE date = ?", (date_str,)
        ).fetchone()
        return dict(row) if row else None


def get_notes_between(start: str, end: str) -> dict:
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            "SELECT date, content, updated_at FROM journal_notes WHERE date BETWEEN ? AND ?",
            (start, end),
        )
        return {row["date"]: dict(row) for row in cur.fetchall()}


def save_note(date_str: str, content: str, updated_at: str):
    """Notu kaydeder. Boş not, satırı silmez; boş içerikle saklanır (geri alınabilsin)."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO journal_notes (date, content, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at
            """,
            (date_str, content, updated_at),
        )
        conn.commit()


def get_day_overviews(start: str, end: str) -> dict:
    """[start, end] aralığındaki her gün için özet: toplam süre, oturum
    sayısı, odaklı süre ve en çok zaman ayrılan proje. Kaydı olmayan gün
    sonuçta yer almaz. {tarih: {...}}"""
    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT substr(start_ts, 1, 10) AS gun,
                   SUM(duration_s),
                   COUNT(*),
                   SUM(CASE WHEN duration_s >= ? THEN duration_s ELSE 0 END),
                   SUM(CASE WHEN duration_s >= ? THEN duration_s ELSE 0 END)
            FROM sessions
            WHERE substr(start_ts, 1, 10) BETWEEN ? AND ?
            GROUP BY gun
            """,
            (config.FOCUS_MIN_SESSION_S, config.DEEP_WORK_MIN_SESSION_S, start, end),
        )
        days = {
            row[0]: {
                "total_seconds": row[1],
                "session_count": row[2],
                "focus_seconds": row[3],
                "deep_work_seconds": row[4],
                "top_project": None,
            }
            for row in cur.fetchall()
        }

        cur = conn.execute(
            """
            SELECT substr(start_ts, 1, 10) AS gun, project, SUM(duration_s) AS toplam
            FROM sessions
            WHERE project IS NOT NULL AND substr(start_ts, 1, 10) BETWEEN ? AND ?
            GROUP BY gun, project
            ORDER BY toplam ASC
            """,
            (start, end),
        )
        for gun, project, _total in cur.fetchall():
            if gun in days:
                days[gun]["top_project"] = project  # artan sırada: sonuncu en büyüğü
    return days


def search_journal_notes(query: str, limit: int = 50) -> list:
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            """
            SELECT date, content, updated_at FROM journal_notes
            WHERE content != '' AND content LIKE ?
            ORDER BY date DESC LIMIT ?
            """,
            (f"%{query}%", limit),
        )
        return [dict(row) for row in cur.fetchall()]


def list_journal_notes(limit: int = 500) -> list:
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            "SELECT date, content, updated_at FROM journal_notes WHERE TRIM(content) != '' ORDER BY date DESC LIMIT ?",
            (limit,),
        )
        return [dict(row) for row in cur.fetchall()]


# --- serbest notlar (bir güne bağlı olmayan) ---


def list_notes(query: str | None = None) -> list:
    sql = "SELECT id, title, content, pinned, created_at, updated_at FROM notes"
    params: list = []
    if query:
        sql += " WHERE title LIKE ? OR content LIKE ?"
        params = [f"%{query}%", f"%{query}%"]
    sql += " ORDER BY pinned DESC, updated_at DESC"
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


def get_free_note(note_id: int):
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        row = conn.execute(
            "SELECT id, title, content, pinned, created_at, updated_at FROM notes WHERE id = ?", (note_id,)
        ).fetchone()
        return dict(row) if row else None


def create_free_note(title: str, content: str, now: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO notes (title, content, pinned, created_at, updated_at) VALUES (?, ?, 0, ?, ?)",
            (title, content, now, now),
        )
        conn.commit()
        return cur.lastrowid


def update_free_note(note_id: int, fields: dict, now: str) -> bool:
    allowed = {k: v for k, v in fields.items() if k in ("title", "content", "pinned")}
    if not allowed:
        return False
    sets = ", ".join(f"{k} = ?" for k in allowed)
    with get_connection() as conn:
        cur = conn.execute(
            f"UPDATE notes SET {sets}, updated_at = ? WHERE id = ?",
            [*allowed.values(), now, note_id],
        )
        conn.commit()
        return cur.rowcount > 0


def delete_free_note(note_id: int):
    """Kullanıcının kendi açıkça sildiği serbest not (aktivite kaydı değildir)."""
    with get_connection() as conn:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        conn.commit()


# --- hafıza ---


def list_memory_facts() -> list:
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            "SELECT id, category, content, source, created_at, updated_at FROM memory_facts ORDER BY category, id"
        )
        return [dict(row) for row in cur.fetchall()]


def add_memory_fact(category: str, content: str, source: str, now: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO memory_facts (category, content, source, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (category, content, source, now, now),
        )
        conn.commit()
        return cur.lastrowid


def update_memory_fact(fact_id: int, category: str, content: str, source: str, now: str) -> bool:
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE memory_facts SET category = ?, content = ?, source = ?, updated_at = ? WHERE id = ?",
            (category, content, source, now, fact_id),
        )
        conn.commit()
        return cur.rowcount > 0


def delete_memory_fact(fact_id: int):
    with get_connection() as conn:
        conn.execute("DELETE FROM memory_facts WHERE id = ?", (fact_id,))
        conn.commit()


def apply_memory_changes(updates: list, additions: list, source: str, now: str) -> list[int]:
    """Birden çok hafıza güncelleme ve eklemesini tek işlemde (transaction) yazar.

    updates:   [(fact_id, category, content), ...]
    additions: [(category, content), ...]
    Eklenen kayıtların kimlik listesini döner.
    """
    added_ids: list[int] = []
    with get_connection() as conn:
        if updates:
            conn.executemany(
                "UPDATE memory_facts SET category = ?, content = ?, source = ?, updated_at = ? WHERE id = ?",
                [(cat, text, source, now, fid) for fid, cat, text in updates],
            )
        for cat, text in additions:
            cur = conn.execute(
                "INSERT INTO memory_facts (category, content, source, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (cat, text, source, now, now),
            )
            added_ids.append(cur.lastrowid)
        conn.commit()
    return added_ids


def replace_memory_facts(remove_ids: list, items: list, source: str, now: str):
    """Hafıza toparlama: verilen maddeleri silip yenilerini ekler; ya hepsi ya hiçbiri."""
    with get_connection() as conn:
        conn.executemany("DELETE FROM memory_facts WHERE id = ?", [(i,) for i in remove_ids])
        conn.executemany(
            "INSERT INTO memory_facts (category, content, source, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            [(item["category"], item["content"], source, now, now) for item in items],
        )
        conn.commit()


# --- sohbet ---


def list_chat_sessions() -> list:
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute("SELECT id, title, created_at, updated_at FROM chat_sessions ORDER BY updated_at DESC")
        return [dict(row) for row in cur.fetchall()]


def create_chat_session(title: str, now: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO chat_sessions (title, created_at, updated_at) VALUES (?, ?, ?)", (title, now, now)
        )
        conn.commit()
        return cur.lastrowid


def update_chat_session(session_id: int, now: str, title: str | None = None):
    with get_connection() as conn:
        if title is None:
            conn.execute("UPDATE chat_sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        else:
            conn.execute("UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?", (title, now, session_id))
        conn.commit()


def delete_chat_session(session_id: int):
    """Kullanıcının açıkça sildiği sohbet (aktivite kaydı değildir)."""
    with get_connection() as conn:
        conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
        conn.commit()


def get_chat_messages(session_id: int, limit: int = 200) -> list:
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        cur = conn.execute(
            """
            SELECT id, session_id, role, content, extra, created_at FROM (
                SELECT * FROM chat_messages WHERE session_id = ? ORDER BY id DESC LIMIT ?
            ) ORDER BY id ASC
            """,
            (session_id, limit),
        )
        return [dict(row) for row in cur.fetchall()]


def add_chat_message(session_id: int, role: str, content: str, extra: str | None, now: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO chat_messages (session_id, role, content, extra, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, role, content, extra, now),
        )
        conn.commit()
        return cur.lastrowid


def update_chat_message_extra(message_id: int, extra: str):
    with get_connection() as conn:
        conn.execute("UPDATE chat_messages SET extra = ? WHERE id = ?", (extra, message_id))
        conn.commit()


def get_chat_message(message_id: int):
    with get_connection() as conn:
        conn.row_factory = sqlcipher.Row
        row = conn.execute(
            "SELECT id, session_id, role, content, extra, created_at FROM chat_messages WHERE id = ?", (message_id,)
        ).fetchone()
        return dict(row) if row else None


# --- yedek (bkz. backup.py) ---
#
# Yedek, veritabanının parolayla şifrelenmiş tam bir kopyasıdır (SQLCipher
# sqlcipher_export). Parola SQL'e gömülmez, ATTACH ... KEY ? ile bağlanır.


def _quiet_connection():
    """Yedek açmak için boş bir bellek bağlantısı; yanlış parolada SQLCipher'ın konsola
    yazdığı hata günlüğü kapalı (hata yine Python'a gelir)."""
    conn = sqlcipher.connect(":memory:")
    try:
        conn.execute("PRAGMA cipher_log_level = NONE")
    except sqlcipher.Error:
        pass  # eski SQLCipher: günlük açık kalır, zararsız
    return conn


def export_encrypted(path: str, password: str):
    """Veritabanının tamamını `password` ile şifreli yeni bir dosyaya yazar."""
    with get_connection() as conn:
        conn.execute("ATTACH DATABASE ? AS yedek KEY ?", (path, password))
        try:
            conn.execute("SELECT sqlcipher_export('yedek')")
        finally:
            conn.execute("DETACH DATABASE yedek")


def read_backup_stats(path: str, password: str) -> dict:
    """Şifreli bir veritabanı dosyasını açıp özetini döner (yedeği doğrulamak için).
    Parola yanlışsa ya da dosya bir Piyon Log veritabanı değilse ValueError."""
    conn = _quiet_connection()
    try:
        # yanlış parolada hata, SQLCipher sürümüne göre ATTACH'ta ya da ilk okumada gelir
        conn.execute("ATTACH DATABASE ? AS yedek KEY ?", (path, password))
        count, first, last = conn.execute("SELECT COUNT(*), MIN(start_ts), MAX(start_ts) FROM yedek.sessions").fetchone()
        return {"sessions": count, "first": (first or "")[:10] or None, "last": (last or "")[:10] or None}
    except sqlcipher.DatabaseError:
        raise ValueError("Parola yanlış ya da dosya bir Piyon Log yedeği değil.") from None
    finally:
        conn.close()


def import_backup(backup_path: str, password: str, target_path: str, keep_prefixes: tuple = ()):
    """Parolalı yedeği bu bilgisayarın anahtarıyla şifreli yeni bir dosyaya açar (geri
    yüklemeye hazırlık). keep_prefixes: şimdiki veritabanından aynen taşınacak ayarlar
    (ör. bu bilgisayarın yedekleme ve Google bağlantısı)."""
    keep = {}
    for prefix in keep_prefixes:
        keep.update(get_settings(prefix))
    conn = _quiet_connection()
    try:
        conn.execute("ATTACH DATABASE ? AS yedek KEY ?", (backup_path, password))
        conn.execute("ATTACH DATABASE ? AS yeni KEY ?", (target_path, crypto_key.get_or_create_key()))
        conn.execute("SELECT sqlcipher_export('yeni', 'yedek')")
        for prefix in keep_prefixes:
            conn.execute("DELETE FROM yeni.settings WHERE key LIKE ?", (f"{prefix}%",))
        conn.executemany("INSERT INTO yeni.settings (key, value) VALUES (?, ?)", list(keep.items()))
        conn.commit()
    finally:
        conn.close()


def machine_key() -> str:
    """Bu bilgisayardaki veritabanı anahtarı (geri yüklenen dosyayı doğrulamak için)."""
    return crypto_key.get_or_create_key()
