import sqlite3
import dotenv
import os
dotenv.load_dotenv()  # Load environment variables from .env file

def init_qna_db():
    db_path = os.getenv("QnA_DB_PATH", "questions.db")
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.executescript("""
                CREATE TABLE IF NOT EXISTS qna_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trace_id TEXT NOT NULL UNIQUE,
                    customer_id INTEGER NOT NULL,
                    thread_id TEXT NOT NULL,
                    request TEXT NOT NULL,
                    response TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (
                        strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    ),
                    answer_type TEXT,
                    citations TEXT,
                    tools_invoked TEXT,
                    applied_rules TEXT,
                    conflicts_detected TEXT,
                    assumptions TEXT,
                    explanation TEXT,
                    as_of_date TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_customer_thread
                ON qna_history(customer_id, thread_id, id);
            """)
    conn.commit()
    conn.close()

def get_qna_db_connection():
    db_path = os.getenv("QnA_DB_PATH", "questions.db")
    conn = sqlite3.connect(db_path)
    return conn