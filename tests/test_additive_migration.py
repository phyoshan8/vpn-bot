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
    migrate("72cb5f83a17d")
    with sqlite3.connect(db) as conn:
        conn.execute("""INSERT INTO customers (id,telegram_user_id,display_name,locale,trial_used,is_admin)
                     VALUES(1,7,'Fixture','en',0,0)""")
        conn.execute("""INSERT INTO subscriptions (id,customer_id,plan_code,status,quota_gb,duration_days,used_gb,
            expires_at,subscription_link,cycle,created_at,updated_at)
            VALUES(14,1,'','active',0,0,0,'2030-02-01 10:00:00','fixture',1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        conn.execute("""INSERT INTO subscription_node_access (subscription_id,node_code,enabled,remote_client_id)
                     VALUES (14,'test',1,'fixture')""")
        conn.commit()
        with sqlite3.connect(tmp_path / "backup.db") as backup:
            conn.backup(backup)
            assert backup.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    migrate("head")
    migrate("head")
    with sqlite3.connect(db) as conn, sqlite3.connect(tmp_path / "backup.db") as backup:
        for name in ("customers", "subscriptions", "orders", "subscription_node_access"):
            columns = ",".join(row[1] for row in backup.execute(f"PRAGMA table_info({name})"))
            query = f"SELECT {columns} FROM {name}"
            assert conn.execute(query).fetchall() == backup.execute(query).fetchall()
        assert conn.execute("SELECT source,plan_name,traffic_limit_bytes FROM subscriptions").fetchone() == (
            None,
            None,
            None,
        )
        assert conn.execute("SELECT COUNT(*) FROM key_audit").fetchone() == (0,)
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("b7e91c5a2d40",)

    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT * FROM orders").fetchall() == before
        assert conn.execute("SELECT * FROM order_work").fetchall() == []
        for table in ("admin_messages", "message_receipts", "message_exclusions"):
            assert conn.execute(f"SELECT * FROM {table}").fetchall() == []
