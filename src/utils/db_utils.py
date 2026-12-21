import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Chỉ load file .env nếu DB_HOST chưa được set (chạy Local)
if not os.getenv("DB_HOST"):
    load_dotenv(PROJECT_ROOT / ".env")

def get_db_url() -> URL:
    """Tạo URL kết nối, tự động mã hóa các ký tự đặc biệt trong mật khẩu."""
    user = os.getenv("POSTGRES_USER")
    password = os.getenv("POSTGRES_PASSWORD")
    db_name = os.getenv("POSTGRES_DB")
    
    if not all([user, password, db_name]):
        raise RuntimeError("Thiếu biến môi trường POSTGRES_USER, POSTGRES_PASSWORD hoặc POSTGRES_DB")
        
    db_host = os.getenv("DB_HOST", "127.0.0.1")
    db_port = os.getenv("DB_PORT", "5433")
    
    return URL.create(
        drivername="postgresql+psycopg2",
        username=user,
        password=password,
        host=db_host,
        port=int(db_port),
        database=db_name
    )

def get_db_engine():
    """Trả về SQLAlchemy engine từ URL."""
    return create_engine(get_db_url())

def execute_sql_files(conn, sql_files):
    """Execute trusted PostgreSQL scripts on the caller's transaction."""
    for file_path in sql_files:
        full_path = PROJECT_ROOT / file_path
        conn.exec_driver_sql(full_path.read_text(encoding="utf-8"))


def run_sql_files(engine, sql_files):
    with engine.begin() as conn:
        execute_sql_files(conn, sql_files)
