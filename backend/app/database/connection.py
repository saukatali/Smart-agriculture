import os
import logging
from typing import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

from app.core.config import settings

logger = logging.getLogger("uvicorn.error")

# Determine default system / bundle CA path
DEFAULT_CA_PATH = None
try:
    import certifi
    DEFAULT_CA_PATH = certifi.where()
except ImportError:
    pass

if not DEFAULT_CA_PATH or not os.path.exists(DEFAULT_CA_PATH):
    linux_ca = "/etc/ssl/certs/ca-certificates.crt"
    if os.path.exists(linux_ca):
        DEFAULT_CA_PATH = linux_ca


def build_ssl_args() -> dict:
    """
    Build SSL arguments for PyMySQL / SQLAlchemy.
    Automatically enables TLS for cloud providers (TiDB Cloud, AWS, Aiven, etc.)
    using standard certifi/system CA roots without requiring manual secret file uploads.
    """
    # Explicitly disabled
    if settings.DB_SSL_MODE is False:
        return {}

    # Check for custom certificate file
    if settings.DB_SSL_CA and settings.DB_SSL_CA.strip():
        ca_candidate = settings.DB_SSL_CA.strip()
        ca_path = os.path.abspath(ca_candidate) if not os.path.isabs(ca_candidate) else ca_candidate
        if os.path.exists(ca_path):
            return {
                "ssl_ca": ca_path,
                "ssl_verify_cert": True,
                "ssl_verify_identity": True,
            }
        logger.warning(
            f"⚠️ [Database] Configured DB_SSL_CA certificate file '{ca_candidate}' was not found. "
            f"Falling back to system/certifi CA bundle."
        )

    # Remote database (e.g. TiDB Cloud *.tidbcloud.com, AWS RDS, Render, etc.) or explicitly requested
    is_tidb = "tidbcloud.com" in (settings.effective_db_host or "").lower()
    if settings.DB_SSL_MODE is True or settings.is_remote_db or is_tidb:
        if DEFAULT_CA_PATH and os.path.exists(DEFAULT_CA_PATH):
            return {
                "ssl_ca": DEFAULT_CA_PATH,
                "ssl_verify_cert": True,
                "ssl_verify_identity": True,
            }
        return {
            "ssl": True,
        }

    return {}


ssl_args = build_ssl_args()
has_ssl = bool(ssl_args)

engine = create_engine(
    settings.database_url,
    connect_args=ssl_args,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=3,
    max_overflow=5,
    echo=False,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _get_table_columns(conn, table_name: str) -> dict[str, dict]:
    rows = conn.execute(
        text(
            "SELECT COLUMN_NAME, DATA_TYPE, COLUMN_TYPE "
            "FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = :table_name"
        ),
        {"table_name": table_name},
    ).fetchall()
    return {
        row[0]: {
            "data_type": (row[1] or "").lower(),
            "column_type": (row[2] or "").lower(),
        }
        for row in rows
    }


def _add_missing_columns(conn, table_name: str, cols: dict[str, dict], specs: dict[str, str]) -> set[str]:
    added: set[str] = set()
    for col_name, col_def in specs.items():
        if col_name not in cols:
            conn.execute(text(f"ALTER TABLE `{table_name}` ADD COLUMN `{col_name}` {col_def}"))
            added.add(col_name)
    return added


def _ensure_enum_values(
    conn,
    table_name: str,
    col_name: str,
    cols: dict[str, dict],
    required_values: tuple[str, ...],
    new_enum_def: str,
) -> None:
    meta = cols.get(col_name)
    if not meta or meta["data_type"] != "enum":
        return
    col_type = meta["column_type"]
    if any(f"'{val}'" not in col_type for val in required_values):
        conn.execute(text(f"ALTER TABLE `{table_name}` MODIFY COLUMN `{col_name}` {new_enum_def}"))


def ensure_order_tracking_columns(target_engine=engine) -> None:
    """
    Idempotently upgrades existing MySQL 8.0 / TiDB schemas (including older `schema.sql`
    installations) scoped strictly to `DATABASE()` while preserving all existing rows.
    """
    with target_engine.begin() as conn:
        orders_cols = _get_table_columns(conn, "orders")
        if orders_cols:
            _add_missing_columns(
                conn,
                "orders",
                orders_cols,
                {
                    "cancellationReason": "TEXT NULL",
                    "itemsJson": "LONGTEXT NULL",
                },
            )
            _ensure_enum_values(
                conn,
                "orders",
                "status",
                orders_cols,
                ("processing", "rejected"),
                "ENUM('pending', 'confirmed', 'processing', 'shipped', 'delivered', 'cancelled', 'rejected') NOT NULL DEFAULT 'pending'",
            )
            _ensure_enum_values(
                conn,
                "orders",
                "paymentStatus",
                orders_cols,
                ("refund_pending",),
                "ENUM('pending', 'paid', 'refund_pending', 'refunded', 'failed') NOT NULL DEFAULT 'pending'",
            )

        order_item_cols = _get_table_columns(conn, "order_items")
        if order_item_cols:
            added_items = _add_missing_columns(
                conn,
                "order_items",
                order_item_cols,
                {
                    "unitPrice": "FLOAT NOT NULL DEFAULT 0",
                    "subtotal": "FLOAT NOT NULL DEFAULT 0",
                },
            )
            if "unitPrice" in added_items and "price" in order_item_cols:
                conn.execute(text("UPDATE `order_items` SET `unitPrice` = COALESCE(`price`, 0)"))
            if "subtotal" in added_items and "total" in order_item_cols:
                conn.execute(text("UPDATE `order_items` SET `subtotal` = COALESCE(`total`, 0)"))

        payment_cols = _get_table_columns(conn, "payments")
        if payment_cols:
            _ensure_enum_values(
                conn,
                "payments",
                "status",
                payment_cols,
                ("refund_pending",),
                "ENUM('pending', 'completed', 'paid', 'refund_pending', 'refunded', 'failed') NOT NULL DEFAULT 'pending'",
            )
            _add_missing_columns(
                conn,
                "payments",
                payment_cols,
                {
                    "refundId": "VARCHAR(255) NULL",
                    "refundActorUserId": "INT NULL",
                    "refundNote": "TEXT NULL",
                    "refundConfirmedAt": "DATETIME NULL",
                },
            )


def check_db_connection() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        print(f"⚠️ [Database] Connection check failed to {settings.effective_db_host}:{settings.effective_db_port}: {e}")
        return False
