from member4.config import get_qna_db_connection
from member4.schemas import AskRequest, AskResponse
import uuid
import json

def save_qna_history(request: AskRequest, response: AskResponse):
    conn = get_qna_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO qna_history (trace_id, customer_id, thread_id, request, response)
        VALUES (?, ?, ?, ?, ?)
    """, (
        str(response.trace_id),
        request.customer_id,
        str(request.thread_id),
        request.model_dump_json(),
        response.model_dump_json()
    ))
    conn.commit()
    conn.close()

def get_qna_history(customer_id: int, thread_id: str):
    conn = get_qna_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT request, response FROM qna_history
        WHERE customer_id = ? AND thread_id = ?
        AND request NOT IN ('Initial registration', 'Initial registration request')
        ORDER BY created_at ASC, id ASC
    """, (customer_id, thread_id))
    rows = cursor.fetchall()
    conn.close()

    return [
        {
            "request": json.loads(row[0]),
            "response": json.loads(row[1])
        }
        for row in rows
    ]

def get_qna_history_by_trace_id(trace_id: str):
    conn = get_qna_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM qna_history
        WHERE trace_id = ?
    """, (trace_id,))
    row = cursor.fetchone()
    conn.close()
    return row

def get_customer_threads(customer_id: int):
    conn = get_qna_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT thread_id FROM qna_history
        WHERE customer_id = ?
        AND request NOT IN ('Initial registration', 'Initial registration request')
        GROUP BY thread_id
        ORDER BY MAX(created_at) DESC
    """, (customer_id,))
    rows = cursor.fetchall()
    conn.close()
    return [row[0] for row in rows]

def check_customer_id(customer_id: int):
    conn = get_qna_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 1 FROM qna_history
        WHERE customer_id = ?
        LIMIT 1
    """, (customer_id,))
    exists = cursor.fetchone() is not None
    return exists

def register_customer(customer_id: int):
    conn = get_qna_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO qna_history (trace_id, customer_id, thread_id, request, response)
        VALUES (?, ?, ?, ?, ?)
    """, (
        str(uuid.uuid4()),
        customer_id,
        str(uuid.uuid4()),
        "Initial registration",
        "Customer registered successfully"
    ))
    conn.commit()
    conn.close()