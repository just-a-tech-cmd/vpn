import os
import time

import aiosqlite

import config

DB_PATH = 'data/shop.db'


def _connect():
    return aiosqlite.connect(DB_PATH, timeout=15)


async def init_db():
    os.makedirs('data', exist_ok=True)
    async with _connect() as db:
        await db.execute('PRAGMA journal_mode=WAL')
        await db.execute('''CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, balance INTEGER DEFAULT 0, total_bought INTEGER DEFAULT 0)''')
        await db.execute('''CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, country TEXT, phone TEXT, two_fa_password TEXT,
            is_sold BOOLEAN DEFAULT 0, buyer_id INTEGER DEFAULT NULL)''')
        await db.execute('''CREATE TABLE IF NOT EXISTS payments (
            payment_id TEXT PRIMARY KEY, user_id INTEGER, amount INTEGER, status TEXT)''')
        await db.execute('''CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT)''')

        # история покупок (для раздела «Покупки» и статистики)
        cur = await db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='purchases'")
        purchases_existed = await cur.fetchone() is not None
        await db.execute('''CREATE TABLE IF NOT EXISTS purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, account_id INTEGER,
            country TEXT, phone TEXT, price INTEGER, ts INTEGER)''')
        if not purchases_existed:   # переносим уже проданные аккаунты (цена/время неизвестны)
            await db.execute('''INSERT INTO purchases (user_id, account_id, country, phone, price, ts)
                SELECT buyer_id, id, country, phone, NULL, NULL FROM accounts
                WHERE is_sold = 1 AND buyer_id IS NOT NULL''')

        # миграция: время создания платежа (для фоновой проверки)
        cur = await db.execute('PRAGMA table_info(payments)')
        cols = [r[1] for r in await cur.fetchall()]
        if 'created_at' not in cols:
            await db.execute('ALTER TABLE payments ADD COLUMN created_at INTEGER')
            await db.execute('UPDATE payments SET created_at = ?', (int(time.time()),))
        await db.commit()


# ── users ────────────────────────────────────────────────────────────
async def ensure_user(user_id):
    async with _connect() as db:
        await db.execute('INSERT OR IGNORE INTO users (user_id) VALUES (?)', (user_id,))
        await db.commit()


async def get_user(user_id):
    async with _connect() as db:
        async with db.execute('SELECT balance, total_bought FROM users WHERE user_id = ?', (user_id,)) as cursor:
            return await cursor.fetchone()


async def add_balance(user_id, amount):
    async with _connect() as db:
        await db.execute('INSERT OR IGNORE INTO users (user_id) VALUES (?)', (user_id,))
        await db.execute('UPDATE users SET balance = balance + ? WHERE user_id = ?', (amount, user_id))
        await db.commit()


# ── accounts ─────────────────────────────────────────────────────────
async def get_available_counts():
    async with _connect() as db:
        async with db.execute('SELECT country, COUNT(*) FROM accounts WHERE is_sold = 0 GROUP BY country') as cursor:
            return dict(await cursor.fetchall())


async def get_sold_count():
    async with _connect() as db:
        async with db.execute('SELECT COUNT(*) FROM accounts WHERE is_sold = 1') as cursor:
            return (await cursor.fetchone())[0]


async def account_exists(phone) -> bool:
    async with _connect() as db:
        async with db.execute('SELECT 1 FROM accounts WHERE phone = ?', (phone,)) as cursor:
            return await cursor.fetchone() is not None


async def add_account(country, phone, two_fa):
    async with _connect() as db:
        await db.execute(
            'INSERT INTO accounts (country, phone, two_fa_password) VALUES (?, ?, ?)',
            (country, phone, two_fa)
        )
        await db.commit()


async def delete_account(phone) -> bool:
    async with _connect() as db:
        cur = await db.execute('DELETE FROM accounts WHERE phone = ?', (phone,))
        await db.commit()
        return cur.rowcount > 0


async def buy_account(user_id, country, price):
    """Атомарная покупка. Возвращает (status, acc):
    ('ok', (id, phone, 2fa)) | ('no_stock', None) | ('no_funds', None)"""
    async with _connect() as db:
        await db.execute('BEGIN IMMEDIATE')  # блокируем запись на время покупки
        try:
            cur = await db.execute(
                'SELECT id, phone, two_fa_password FROM accounts WHERE country = ? AND is_sold = 0 LIMIT 1',
                (country,))
            acc = await cur.fetchone()
            if not acc:
                await db.rollback()
                return 'no_stock', None

            cur = await db.execute(
                'UPDATE users SET balance = balance - ?, total_bought = total_bought + 1 '
                'WHERE user_id = ? AND balance >= ?', (price, user_id, price))
            if cur.rowcount != 1:
                await db.rollback()
                return 'no_funds', None

            await db.execute('UPDATE accounts SET is_sold = 1, buyer_id = ? WHERE id = ?', (user_id, acc[0]))
            await db.execute(
                'INSERT INTO purchases (user_id, account_id, country, phone, price, ts) VALUES (?, ?, ?, ?, ?, ?)',
                (user_id, acc[0], country, acc[1], price, int(time.time())))
            await db.commit()
            return 'ok', acc
        except Exception:
            await db.rollback()
            raise


async def get_account_for_buyer(acc_id, user_id, is_admin=False):
    """(phone, country) — только владельцу аккаунта (или админу)."""
    async with _connect() as db:
        if is_admin:
            cur = await db.execute('SELECT phone, country FROM accounts WHERE id = ?', (acc_id,))
        else:
            cur = await db.execute(
                'SELECT phone, country FROM accounts WHERE id = ? AND buyer_id = ?', (acc_id, user_id))
        return await cur.fetchone()


async def get_account_full(acc_id, user_id, is_admin=False):
    """(id, country, phone, 2fa) — только владельцу аккаунта (или админу)."""
    async with _connect() as db:
        q = 'SELECT id, country, phone, two_fa_password FROM accounts WHERE id = ?'
        args = [acc_id]
        if not is_admin:
            q += ' AND buyer_id = ?'
            args.append(user_id)
        cur = await db.execute(q, args)
        return await cur.fetchone()


async def get_purchases(user_id, limit=10):
    """Последние покупки: [(account_id, country, phone)]"""
    async with _connect() as db:
        cur = await db.execute(
            'SELECT account_id, country, phone FROM purchases WHERE user_id = ? ORDER BY id DESC LIMIT ?',
            (user_id, limit))
        return await cur.fetchall()


async def get_user_stats(user_id, since_ts):
    """(куплено, потрачено всего, потрачено с since_ts). Если цена неизвестна — берём текущую из config."""
    async with _connect() as db:
        cur = await db.execute('SELECT country, price, ts FROM purchases WHERE user_id = ?', (user_id,))
        rows = await cur.fetchall()
    total = today = 0
    for country, price, ts in rows:
        p = price if price is not None else config.PRICES.get(country, 0)
        total += p
        if ts is not None and ts >= since_ts:
            today += p
    return len(rows), total, today


# ── payments ─────────────────────────────────────────────────────────
async def create_payment(payment_id, user_id, amount):
    async with _connect() as db:
        await db.execute(
            'INSERT INTO payments (payment_id, user_id, amount, status, created_at) VALUES (?, ?, ?, ?, ?)',
            (payment_id, user_id, amount, 'pending', int(time.time())))
        await db.commit()


async def get_payment_owner(payment_id):
    async with _connect() as db:
        cur = await db.execute('SELECT user_id FROM payments WHERE payment_id = ?', (payment_id,))
        row = await cur.fetchone()
        return row[0] if row else None


async def get_recent_pending_payments(max_age=2 * 3600):
    async with _connect() as db:
        cur = await db.execute(
            'SELECT payment_id FROM payments WHERE status = ? AND created_at > ?',
            ('pending', int(time.time()) - max_age))
        return [r[0] for r in await cur.fetchall()]


async def confirm_payment(payment_id):
    """Зачисляет деньги ровно один раз. Возвращает (user_id, amount) или None, если уже зачислен."""
    async with _connect() as db:
        await db.execute('BEGIN IMMEDIATE')
        try:
            cur = await db.execute(
                'UPDATE payments SET status = ? WHERE payment_id = ? AND status = ?',
                ('paid', payment_id, 'pending'))
            if cur.rowcount != 1:
                await db.rollback()
                return None
            cur = await db.execute('SELECT user_id, amount FROM payments WHERE payment_id = ?', (payment_id,))
            user_id, amount = await cur.fetchone()
            await db.execute('INSERT OR IGNORE INTO users (user_id) VALUES (?)', (user_id,))
            await db.execute('UPDATE users SET balance = balance + ? WHERE user_id = ?', (amount, user_id))
            await db.commit()
            return user_id, amount
        except Exception:
            await db.rollback()
            raise


async def cancel_payment(payment_id):
    async with _connect() as db:
        await db.execute(
            'UPDATE payments SET status = ? WHERE payment_id = ? AND status = ?',
            ('canceled', payment_id, 'pending'))
        await db.commit()


# ── settings (оформление, которое админ меняет с телефона) ───────────
async def get_settings() -> dict:
    async with _connect() as db:
        cur = await db.execute('SELECT key, value FROM settings')
        return {k: v for k, v in await cur.fetchall()}


async def set_setting(key, value):
    async with _connect() as db:
        await db.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (key, value))
        await db.commit()


async def delete_setting(key):
    async with _connect() as db:
        await db.execute('DELETE FROM settings WHERE key = ?', (key,))
        await db.commit()


async def credit_stars_payment(charge_id: str, user_id: int, amount_rub: int) -> bool:
    """Зачисляет оплату звёздами ровно один раз (charge_id уникален). True = зачислено сейчас."""
    pid = f'stars:{charge_id}'
    async with _connect() as db:
        await db.execute('BEGIN IMMEDIATE')
        try:
            cur = await db.execute(
                'INSERT OR IGNORE INTO payments (payment_id, user_id, amount, status, created_at) '
                'VALUES (?, ?, ?, ?, ?)', (pid, user_id, amount_rub, 'paid', int(time.time())))
            if cur.rowcount != 1:
                await db.rollback()
                return False
            await db.execute('INSERT OR IGNORE INTO users (user_id) VALUES (?)', (user_id,))
            await db.execute('UPDATE users SET balance = balance + ? WHERE user_id = ?', (amount_rub, user_id))
            await db.commit()
            return True
        except Exception:
            await db.rollback()
            raise
