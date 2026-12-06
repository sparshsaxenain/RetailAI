import streamlit as st
import requests
import uuid

st.set_page_config(page_title="RetailAI", page_icon=":guardsman:", layout="wide")

BASE_URL = "http://localhost:8000"

if "customer_id" not in st.session_state:
    st.switch_page("ui.py")

if "thread_id" not in st.session_state:
    st.session_state["thread_id"] = str(uuid.uuid4())

def show_response(response):
    with st.chat_message("assistant"):
        st.write(response["answer"])

        with st.expander("Response Metadata"):
            for key, value in response.items():
                if key != "answer":
                    st.write(f"**{key.replace('_', ' ').title()}:**", value)

with st.sidebar:
    st.title("Settings")
    st.text_input("Customer ID", value=str(st.session_state["customer_id"]), disabled=True)
    logout = st.button("Logout")

    if logout:
        st.session_state.clear()
        st.switch_page("ui.py")

    st.divider()

    if st.button("New Thread"):
        st.session_state["thread_id"] = str(uuid.uuid4())

    st.subheader("Threads")

    # show the list of threads for the logged-in customer as buttons
    try:
        threads = requests.get(f"{BASE_URL}/customer_threads/{st.session_state['customer_id']}").json()

        for thread_id in threads["threads"]:
            if st.button(str(thread_id), key=str(thread_id), type="primary" if thread_id == st.session_state.get("thread_id") else "secondary"):
                st.session_state["thread_id"] = thread_id
                st.rerun()

    except requests.RequestException:
        st.error("Unable to connect to the backend.")

st.title("RetailAI - Ask Your Questions")

thread_id = st.session_state["thread_id"]

try:
    response = requests.get(f"{BASE_URL}/qna_history/{st.session_state['customer_id']}/{thread_id}")

    if response.status_code == 200:
        history = response.json()["history"]

        for row in history:
            st.chat_message("user").write(row["request"]["question"])
            show_response(row["response"])

    else:
        st.error("Unable to retrieve thread history.")

except requests.RequestException:
    st.error("Unable to connect to the backend.")

if prompt := st.chat_input("Ask a question..."):
    st.chat_message("user").write(prompt)

    try:
        response = requests.post(
            f"{BASE_URL}/ask",
            json={
                "customer_id": st.session_state["customer_id"],
                "thread_id": thread_id,
                "question": prompt
            }
        )

        if response.status_code == 200:
            st.rerun()
        else:
            st.error("Error getting response from the backend.")

    except requests.RequestException:
        st.error("Unable to connect to the backend.")