import time

import aiosqlite

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    marzban_username TEXT UNIQUE,
    trial_used INTEGER DEFAULT 0,
    expires_at INTEGER DEFAULT 0,
    created_at INTEGER
);

CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY,
    tg_id INTEGER,
    plan_key TEXT,
    amount REAL,
    status TEXT DEFAULT 'pending',
    created_at INTEGER
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def _connect():
    return aiosqlite.connect(DB_PATH, timeout=15)


async def init_db():
    async with _connect() as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.executescript(SCHEMA)

        # миграции: флаги для уведомлений об окончании подписки
        cur = await db.execute("PRAGMA table_info(users)")
        cols = {r[1] for r in await cur.fetchall()}
        now = int(time.time())
        if "expired_notified" not in cols:
            await db.execute("ALTER TABLE users ADD COLUMN expired_notified INTEGER DEFAULT 0")
            # уже истекших не беспокоим повторно
            await db.execute("UPDATE users SET expired_notified = 1 WHERE expires_at > 0 AND expires_at < ?", (now,))
        if "reminded" not in cols:
            await db.execute("ALTER TABLE users ADD COLUMN reminded INTEGER DEFAULT 0")
        await db.commit()


# ── users ────────────────────────────────────────────────────────────
async def get_user(tg_id: int):
    async with _connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,))
        return await cur.fetchone()


async def create_user(tg_id: int, marzban_username: str):
    async with _connect() as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (tg_id, marzban_username, created_at) VALUES (?, ?, ?)",
            (tg_id, marzban_username, int(time.time())),
        )
        await db.commit()


async def claim_trial(tg_id: int) -> bool:
    """Атомарно помечает пробный период использованным. True = этот вызов его «занял»."""
    async with _connect() as db:
        cur = await db.execute("UPDATE users SET trial_used=1 WHERE tg_id=? AND trial_used=0", (tg_id,))
        await db.commit()
        return cur.rowcount == 1


async def release_trial(tg_id: int):
    """Откат, если выдать пробный период не получилось (например, Marzban недоступен)."""
    async with _connect() as db:
        await db.execute("UPDATE users SET trial_used=0 WHERE tg_id=?", (tg_id,))
        await db.commit()


async def set_expires(tg_id: int, expires_at: int):
    """Новый срок подписки; сбрасывает флаги «истекла» и «напоминали»."""
    async with _connect() as db:
        await db.execute(
            "UPDATE users SET expires_at=?, expired_notified=0, reminded=0 WHERE tg_id=?",
            (expires_at, tg_id))
        await db.commit()


async def get_expired_unnotified(now: int):
    async with _connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM users WHERE expires_at > 0 AND expires_at < ? AND expired_notified = 0", (now,))
        return await cur.fetchall()


async def mark_expired_notified(tg_id: int):
    async with _connect() as db:
        await db.execute("UPDATE users SET expired_notified=1 WHERE tg_id=?", (tg_id,))
        await db.commit()


async def get_expiring(now: int, until: int):
    async with _connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM users WHERE expires_at >= ? AND expires_at < ? AND reminded = 0", (now, until))
        return await cur.fetchall()


async def mark_reminded(tg_id: int):
    async with _connect() as db:
        await db.execute("UPDATE users SET reminded=1 WHERE tg_id=?", (tg_id,))
        await db.commit()


# ── payments ─────────────────────────────────────────────────────────
# статусы: pending (ждём оплату) → paid (деньги получены) → succeeded (подписка выдана) | canceled
async def create_payment(payment_id: str, tg_id: int, plan_key: str, amount: float):
    async with _connect() as db:
        await db.execute(
            "INSERT INTO payments (id, tg_id, plan_key, amount, status, created_at) VALUES (?, ?, ?, ?, 'pending', ?)",
            (payment_id, tg_id, plan_key, amount, int(time.time())),
        )
        await db.commit()


async def get_payment(payment_id: str):
    async with _connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM payments WHERE id=?", (payment_id,))
        return await cur.fetchone()


async def set_payment_status(payment_id: str, status: str):
    async with _connect() as db:
        await db.execute("UPDATE payments SET status=? WHERE id=?", (status, payment_id))
        await db.commit()


async def claim_payment(payment_id: str) -> bool:
    """pending → paid атомарно. True = деньги «приняты» именно этим вызовом."""
    async with _connect() as db:
        cur = await db.execute("UPDATE payments SET status='paid' WHERE id=? AND status='pending'", (payment_id,))
        await db.commit()
        return cur.rowcount == 1


async def cancel_payment(payment_id: str):
    async with _connect() as db:
        await db.execute("UPDATE payments SET status='canceled' WHERE id=? AND status='pending'", (payment_id,))
        await db.commit()


async def record_paid(payment_id: str, tg_id: int, plan_key: str, amount: float) -> bool:
    """Записывает уже полученную оплату (звёзды). False = такой платёж уже был (повтор)."""
    async with _connect() as db:
        cur = await db.execute(
            "INSERT OR IGNORE INTO payments (id, tg_id, plan_key, amount, status, created_at) "
            "VALUES (?, ?, ?, ?, 'paid', ?)", (payment_id, tg_id, plan_key, amount, int(time.time())))
        await db.commit()
        return cur.rowcount == 1


async def get_payment_ids_by_status(status: str):
    async with _connect() as db:
        cur = await db.execute("SELECT id FROM payments WHERE status=?", (status,))
        return [r[0] for r in await cur.fetchall()]


async def get_recent_pending(max_age: int = 2 * 3600):
    async with _connect() as db:
        cur = await db.execute(
            "SELECT id FROM payments WHERE status='pending' AND created_at > ?", (int(time.time()) - max_age,))
        return [r[0] for r in await cur.fetchall()]


async def get_user_payments(tg_id: int, limit: int = 5):
    async with _connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM payments WHERE tg_id=? AND status='succeeded' ORDER BY created_at DESC LIMIT ?",
            (tg_id, limit))
        return await cur.fetchall()


async def get_stats(now: int):
    async with _connect() as db:
        async def one(q, args=()):
            cur = await db.execute(q, args)
            return (await cur.fetchone())[0]

        month_ago = now - 30 * 86400
        return {
            "users": await one("SELECT COUNT(*) FROM users"),
            "active": await one("SELECT COUNT(*) FROM users WHERE expires_at > ?", (now,)),
            "trials": await one("SELECT COUNT(*) FROM users WHERE trial_used = 1"),
            "paid_count": await one("SELECT COUNT(*) FROM payments WHERE status='succeeded'"),
            "paid_sum": await one("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE status='succeeded'"),
            "paid_sum_30d": await one(
                "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE status='succeeded' AND created_at > ?",
                (month_ago,)),
            "stuck": await one("SELECT COUNT(*) FROM payments WHERE status='paid'"),
        }


# ── settings (оформление, которое админ меняет из бота) ──────────────
async def get_settings() -> dict:
    async with _connect() as db:
        cur = await db.execute("SELECT key, value FROM settings")
        return {k: v for k, v in await cur.fetchall()}


async def set_setting(key: str, value: str):
    async with _connect() as db:
        await db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
        await db.commit()


async def delete_setting(key: str):
    async with _connect() as db:
        await db.execute("DELETE FROM settings WHERE key = ?", (key,))
        await db.commit()
