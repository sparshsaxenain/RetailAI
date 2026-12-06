from fastapi import FastAPI, HTTPException
from member4.schemas import AskRequest, AskResponse
import sqlite3
import dotenv
from member4.audit import (
    check_customer_id,
    register_customer,
    save_qna_history,
    get_customer_threads,
    get_qna_history
)
from member4.config import get_qna_db_connection, init_qna_db
import uuid

dotenv.load_dotenv()

app = FastAPI()
init_qna_db()

@app.post("/ask", response_model=AskResponse)
async def ask_question(request: AskRequest):
    response = AskResponse(
        answer="This is a mock answer.",
        answer_type="retrieved_fact",
        citations=["https://example.com/citation1", "https://example.com/citation2"],
        tools_invoked=["Tool A", "Tool B"],
        applied_rules=["Rule 1", "Rule 2"],
        trace_id=uuid.uuid4(),
        thread_id=request.thread_id,
        conflicts_detected=[],
        assumptions=["Assumption 1", "Assumption 2"],
        explanation="The answer was derived based on the provided question and relevant data sources.",
        as_of_date=request.as_of_date
    )

    # Save the question and response to Sqlite database
    save_qna_history(request, response)

    # Return the response as a JSON object
    return response

@app.get("/health")
async def health_check():
    try:
        conn = get_qna_db_connection()
        conn.close()
        return {"status": "healthy"}
    except sqlite3.Error as e:
        return {"status": "unhealthy", "error": str(e)}

@app.get("/customer_ids/{customer_id}")
async def check_customer(customer_id: int):
    exists = check_customer_id(customer_id)
    return {"customer_id": customer_id, "exists": exists}

@app.post("/register_customer/{customer_id}")
async def register_customer_endpoint(customer_id: int):
    if check_customer_id(customer_id):
        raise HTTPException(
            status_code=409,
            detail="Customer ID already exists."
        )

    register_customer(customer_id)

    return {"status": "success", "message": "Customer registered successfully."}

@app.get("/customer_threads/{customer_id}")
async def customer_threads_endpoint(customer_id: int):
    threads = get_customer_threads(customer_id)
    return {"customer_id": customer_id, "threads": threads}

@app.get("/qna_history/{customer_id}/{thread_id}")
async def qna_history_endpoint(customer_id: int, thread_id: str):
    history = get_qna_history(customer_id, thread_id)
    return {"customer_id": customer_id, "thread_id": thread_id, "history": history}