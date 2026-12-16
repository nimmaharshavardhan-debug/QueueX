import sqlite3

import streamlit as st

import ai
import backend
import db


def _show_database_error() -> None:
    st.error(db.DATABASE_ERROR_MESSAGE)


try:
    db.initialize_database()
except sqlite3.Error:
    st.error(db.DATABASE_ERROR_MESSAGE)


def _show_token_status(token_status: dict[str, str | int | None | bool]) -> None:
    st.subheader("Token details")
    st.code(str(token_status["token_code"]))
    st.caption(f"Service: {token_status['service']}")

    top_row = st.columns(2)
    bottom_row = st.columns(2)
    top_row[0].metric("Status", str(token_status["status"]).title())
    top_row[1].metric("People ahead", str(token_status["people_ahead"]))
    bottom_row[0].metric(
        "Now serving",
        str(token_status["now_serving"] or "None"),
    )
    bottom_row[1].metric(
        "Estimated wait",
        str(token_status["estimated_wait_minutes"]) + " min",
    )

    if token_status["queue_position"] is not None:
        st.caption(f"Queue position: {token_status['queue_position']}")
    elif token_status["status"] != "waiting":
        st.caption("This token is no longer waiting in the queue.")


st.set_page_config(
    page_title="QueueX",
    page_icon="🎟️",
    layout="wide",
)
st.session_state.setdefault("created_token_status", None)
st.session_state.setdefault("tracked_token_status", None)

st.title("QueueX")
st.write(
    "QueueX helps students get digital tokens, track queue progress, "
    "and find answers to college service questions."
)
st.warning(
    "Demo only - use sample or public information. Do not enter real student "
    "financial, or sensitive personal data."
)
st.divider()

with st.sidebar:
    page = st.selectbox(
        "Navigate QueueX",
        ["Home", "Get a Token", "Track Token", "AI Assistant", "Admin"],
        key="queue_navigation",
    )

if page == "Home":
    st.subheader("Welcome")
    st.write("Choose an action to get started.")
    get_column, track_column = st.columns(2)
    with get_column.container(border=True):
        st.markdown("**Get a Token**")
        st.write("Choose a college service and join its waiting list.")
    with track_column.container(border=True):
        st.markdown("**Track a Token**")
        st.write("Check your current status and estimated wait.")
elif page == "Get a Token":
    st.subheader("Get a Token")
    st.caption("Create a synthetic demo token for an available college service.")
    try:
        services = backend.list_services()
    except sqlite3.Error:
        _show_database_error()
        services = []
    if not services:
        st.info("No services are available right now.")
    else:
        with st.form("create_token_form"):
            service_name = st.selectbox(
                "College service",
                services,
                key="create_token_service",
                help="The service must be an active QueueX service.",
            )
            create_submitted = st.form_submit_button(
                "Create demo token",
                key="create_token_submit",
                use_container_width=True,
            )

        if create_submitted:
            try:
                token_status = backend.create_token(service_name)
            except ValueError as error:
                st.session_state["created_token_status"] = None
                st.error(str(error))
            except sqlite3.Error:
                st.session_state["created_token_status"] = None
                _show_database_error()
            else:
                if token_status["success"] is True:
                    st.session_state["created_token_status"] = token_status
                else:
                    st.session_state["created_token_status"] = None
                    st.error("The token could not be created. Please try again.")

        created_token_status = st.session_state["created_token_status"]
        if created_token_status is not None:
            st.success("Demo token created successfully.")
            _show_token_status(created_token_status)
elif page == "Track Token":
    st.subheader("Track Token")
    st.caption("Enter the token code shown after you create a demo token.")
    with st.form("track_token_form"):
        token_code = st.text_input(
            "Token code",
            key="track_token_code",
            placeholder="ADM-0001",
            help="Example format: ADM-0001",
        )
        track_submitted = st.form_submit_button(
            "Check token status",
            key="track_token_submit",
            use_container_width=True,
        )

    if track_submitted:
        st.session_state["tracked_token_status"] = None
        if not token_code.strip():
            st.warning("Enter a token code before checking its status.")
        else:
            try:
                token_status = backend.get_token_status(token_code.strip())
            except ValueError as error:
                st.error(f"Token not found: {str(error)}")
            except sqlite3.Error:
                _show_database_error()
            else:
                st.session_state["tracked_token_status"] = token_status

    tracked_token_status = st.session_state["tracked_token_status"]
    if tracked_token_status is not None:
        _show_token_status(tracked_token_status)
    elif not track_submitted:
        st.info("No token is being tracked yet.")
elif page == "AI Assistant":
    st.subheader("AI Assistant")
    st.caption(
        "Use sample questions only. Do not enter real student or sensitive "
        "personal information. Conversation history is not saved."
    )
    st.session_state.setdefault("latest_ai_answer", None)
    question = st.chat_input(
        "Ask about QueueX or a college demo service",
        placeholder="For example: What documents are listed for admission?",
    )
    if question:
        with st.chat_message("user"):
            st.write(question)
        with st.spinner("QueueX is preparing an answer..."):
            try:
                st.session_state["latest_ai_answer"] = ai.answer_question(question)
            except sqlite3.Error:
                st.session_state["latest_ai_answer"] = {
                    "answer": db.DATABASE_ERROR_MESSAGE,
                    "sources": [],
                }

    latest_ai_answer = st.session_state["latest_ai_answer"]
    if latest_ai_answer is not None:
        with st.chat_message("assistant"):
            st.write(latest_ai_answer["answer"])
            if latest_ai_answer["sources"]:
                st.caption(
                    "Sources: " + ", ".join(latest_ai_answer["sources"])
                )
    elif not question:
        st.info("Ask a college-service question or request a demo token.")
else:
    st.subheader("Demo Admin")
    st.warning(
        "Demo-only counter controls: this screen has no authentication and does not "
        "represent a real college counter."
    )

    try:
        services = backend.list_services()
    except sqlite3.Error:
        _show_database_error()
        services = []

    if not services:
        st.info("No services are available right now.")
    else:
        selected_service = st.selectbox(
            "Service to manage",
            services,
            key="admin_service",
        )

        try:
            queue_status = backend.get_queue_status(selected_service)
        except (ValueError, sqlite3.Error) as error:
            if isinstance(error, sqlite3.Error):
                _show_database_error()
            else:
                st.error(str(error))
            queue_status = None

        if queue_status is not None:
            with st.container(border=True):
                st.subheader("Selected service")
                status_columns = st.columns(2)
                status_columns[0].metric(
                    "Now serving",
                    queue_status["now_serving"] or "No token",
                )
                status_columns[1].metric(
                    "Waiting",
                    queue_status["waiting_count"],
                )

                waiting_tokens = queue_status["tokens_waiting"]
                if waiting_tokens:
                    st.markdown("**Waiting list**")
                    for token_code in waiting_tokens:
                        st.write(token_code)
                else:
                    st.info("No tokens are currently waiting.")

                call_column, complete_column = st.columns(2)
                if call_column.button(
                    "Call Next",
                    key="admin_call_next",
                    use_container_width=True,
                ):
                    try:
                        result = backend.call_next(selected_service)
                    except (ValueError, sqlite3.Error) as error:
                        if isinstance(error, sqlite3.Error):
                            _show_database_error()
                        else:
                            st.error(str(error))
                    else:
                        if result["success"]:
                            st.success(f"Now serving {result['token_code']}.")
                        else:
                            st.info(str(result["error"]))

                if complete_column.button(
                    "Complete Current",
                    key="admin_complete_current",
                    use_container_width=True,
                ):
                    try:
                        result = backend.complete_current(selected_service)
                    except (ValueError, sqlite3.Error) as error:
                        if isinstance(error, sqlite3.Error):
                            _show_database_error()
                        else:
                            st.error(str(error))
                    else:
                        if result["success"]:
                            st.success(f"Completed {result['token_code']}.")
                        else:
                            st.info(str(result["error"]))

        st.subheader("Queue overview")
        overview_rows = []
        for service_name in services:
            try:
                service_status = backend.get_queue_status(service_name)
            except (ValueError, sqlite3.Error):
                continue
            overview_rows.append(
                {
                    "Service": service_status["service"],
                    "Now Serving": (
                        service_status["now_serving"] or "No token"
                    ),
                    "Waiting": service_status["waiting_count"],
                }
            )

        if overview_rows:
            st.dataframe(
                overview_rows,
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("Queue overview is unavailable.")
