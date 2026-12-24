import os
import sqlite3
import subprocess
import sys


def test_migration_preserves_existing_order(tmp_path):
    db = tmp_path / "migration.db"

    def migrate(target):
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", target],
            check=True,
            env={**os.environ, "VPN_BOT_DB_URL": f"sqlite+aiosqlite:///{db}", "VPN_BOT_ENV": "test"},
        )

    migrate("52836ef6624a")
    with sqlite3.connect(db) as conn:
        conn.execute("""INSERT INTO orders (id,customer_id,plan_code,order_status,payment_status,
            provisioning_status,operation,delivery_status,delivery_attempts,created_at)
            VALUES(9,1,'30d_50gb','awaiting_payment','pending','not_started','new','pending',0,CURRENT_TIMESTAMP)""")
        before = conn.execute("SELECT * FROM orders").fetchall()
    migrate("head")
    migrate("head")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT * FROM orders").fetchall() == before
        assert conn.execute("SELECT * FROM order_work").fetchall() == []
        for table in ("admin_messages", "message_receipts", "message_exclusions"):
            assert conn.execute(f"SELECT * FROM {table}").fetchall() == []
