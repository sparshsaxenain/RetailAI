import streamlit as st
import requests

st.set_page_config(
    page_title="RetailAI",
    page_icon=":guardsman:",
    layout="wide"
)

BASE_URL = "http://localhost:8000"

# Redirect if already logged in
if "customer_id" in st.session_state:
    st.switch_page("pages/homepage.py")

st.title("RetailAI")
st.subheader("Login or Register")

with st.form("login_form"):
    customer_id = st.number_input(
        "Enter your Customer ID",
        min_value=1,
        step=1
    )

    submitted = st.form_submit_button("Login")
    register = st.form_submit_button("Register")

    if submitted:
        try:
            response = requests.get(f"{BASE_URL}/customer_ids/{customer_id}",timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data["exists"]:
                    st.session_state["customer_id"] = customer_id
                    st.switch_page("pages/homepage.py")
                else:
                    st.error(
                        "Customer ID does not exist. "
                        "Please register first."
                    )
            else:
                st.error("Error checking Customer ID.")

        except requests.RequestException:
            st.error("Unable to connect to the backend.")

    elif register:
        try:
            response = requests.post(
                f"{BASE_URL}/register_customer/{customer_id}",
                timeout=10
            )

            if response.status_code == 200:
                st.session_state["customer_id"] = customer_id
                st.switch_page("pages/homepage.py")

            elif response.status_code == 409:
                st.error("Customer ID already exists.")

            else:
                st.error("Registration failed.")

        except requests.RequestException:
            st.error("Unable to connect to the backend.")