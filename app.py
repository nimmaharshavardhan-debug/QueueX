from collections.abc import Mapping
import sqlite3

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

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


def _document_admin_email() -> str | None:
    try:
        auth_settings = st.secrets["auth"]
        admin_emails = st.secrets["ADMIN_EMAILS"]
    except (
        AttributeError,
        FileNotFoundError,
        KeyError,
        StreamlitSecretNotFoundError,
    ):
        st.error(
            "Document administration is not configured. Set Streamlit OIDC "
            "secrets and the ADMIN_EMAILS allowlist."
        )
        return None

    required_auth_settings = (
        "redirect_uri",
        "cookie_secret",
        "client_id",
        "client_secret",
        "server_metadata_url",
    )
    if not isinstance(auth_settings, Mapping) or any(
        not auth_settings.get(setting)
        for setting in required_auth_settings
    ):
        st.error("Document administration requires complete Streamlit OIDC settings.")
        return None
    if not isinstance(admin_emails, list) or not admin_emails:
        st.error("ADMIN_EMAILS must be a non-empty list in Streamlit secrets.")
        return None

    if not st.user.is_logged_in:
        st.info("Sign in with an authorized administrator account to continue.")
        if st.button(
            "Sign in as administrator",
            key="document_admin_login",
            width="stretch",
        ):
            st.login()
            st.stop()
        return None

    email = st.user.get("email")
    email_verified = st.user.get("email_verified")
    if not isinstance(email, str) or not backend.is_authorized_document_admin(
        email,
        email_verified,
        admin_emails,
    ):
        st.error("This signed-in account is not authorized to manage documents.")
        if st.button(
            "Sign out",
            key="document_admin_logout",
            width="content",
        ):
            st.logout()
            st.stop()
        return None

    return email.strip().lower()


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
        [
            "Home",
            "Get a Token",
            "Track Token",
            "AI Assistant",
            "Admin",
            "Document Management",
        ],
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
        "personal information. This chat is kept only for this browser session."
    )
    chat_messages = st.session_state.setdefault("ai_chat_messages", [])
    if "ai_suggested_questions" not in st.session_state:
        st.session_state["ai_suggested_questions"] = ai.get_suggested_questions()

    for chat_message in chat_messages:
        with st.chat_message(chat_message["role"]):
            st.write(chat_message["content"])
            if chat_message["role"] == "assistant":
                citations = chat_message.get("citations", [])
                if citations:
                    st.caption("Sources and update dates:")
                    for citation in citations:
                        update_label = (
                            "File modified"
                            if citation["source_type"] == "sample_document"
                            else "Last updated"
                        )
                        version_label = (
                            f" | Version {citation['version']}"
                            if citation["source_type"]
                            in ("knowledge_record", "uploaded_document")
                            else ""
                        )
                        st.caption(
                            f"{citation['source']} | {update_label}: "
                            f"{citation['updated_at'][:10]}{version_label}"
                        )
                elif chat_message["sources"]:
                    st.caption("Sources: " + ", ".join(chat_message["sources"]))

    suggestions = st.session_state["ai_suggested_questions"]
    selected_suggestion = None
    if suggestions:
        selected_suggestion = st.pills(
            "Suggested questions",
            suggestions,
            selection_mode="single",
            key=f"ai_suggestions_{len(chat_messages)}",
        )

    question = st.chat_input(
        "Ask about QueueX or a college service (for example: admission documents)",
    )
    submitted_question = question or selected_suggestion
    if submitted_question:
        chat_messages.append(
            {"role": "user", "content": submitted_question, "sources": []}
        )
        with st.spinner("QueueX is preparing an answer..."):
            try:
                answer = ai.answer_question(submitted_question)
            except sqlite3.Error:
                answer = {
                    "answer": db.DATABASE_ERROR_MESSAGE,
                    "sources": [],
                    "suggestions": [],
                }

        chat_messages.append(
            {
                "role": "assistant",
                "content": answer["answer"],
                "sources": answer["sources"],
                "citations": answer.get("citations", []),
            }
        )
        st.session_state["ai_suggested_questions"] = answer.get(
            "suggestions",
            [],
        )
        st.rerun()

    if not chat_messages:
        st.info("Say hello or choose a suggested question to get started.")
elif page == "Document Management":
    st.subheader("College document management")
    admin_email = _document_admin_email()
    if admin_email is not None:
        if st.button(
            "Sign out",
            key="document_admin_sign_out",
            width="content",
        ):
            st.logout()
            st.stop()

        st.caption(f"Signed in as {admin_email}")
        st.warning(
            "Files are stored on this app host. Streamlit Community Cloud may "
            "discard local files on restart or redeploy."
        )
        st.info(
            "Student AI access is off by default. If enabled for an approved "
            "document, matching extracted text may be sent to the configured "
            "Gemini API, and its filename and update date appear in citations. "
            "Do not enable private or sensitive content."
        )

        try:
            documents = backend.list_uploaded_documents()
        except sqlite3.Error:
            _show_database_error()
            documents = []

        replaceable_documents = [
            document
            for document in documents
            if document["status"] != "archived"
        ]
        upload_modes = ["New document"]
        if replaceable_documents:
            upload_modes.append("Replace existing version")
        upload_mode = st.segmented_control(
            "Upload action",
            upload_modes,
            default=upload_modes[0],
            key="document_upload_mode",
        )

        replacement_id = None
        if upload_mode == "Replace existing version":
            replaceable_by_id = {
                document["document_id"]: document
                for document in replaceable_documents
            }
            replacement_id = st.selectbox(
                "Document to replace",
                list(replaceable_by_id),
                format_func=lambda document_id: (
                    f"{replaceable_by_id[document_id]['original_filename']} "
                    f"(version {replaceable_by_id[document_id]['current_version']})"
                ),
                key="document_replacement_target",
            )

        uploaded_file = st.file_uploader(
            "Choose a PDF, DOCX, TXT, CSV, or XLSX file",
            type=["pdf", "docx", "txt", "csv", "xlsx"],
            max_upload_size=backend.MAX_DOCUMENT_UPLOAD_MB,
            key="document_upload_file",
        )
        st.caption(
            f"Maximum size: {backend.MAX_DOCUMENT_UPLOAD_MB} MB per file. "
            "Scanned PDFs are not OCR-processed."
        )

        if st.button(
            "Upload and extract text",
            key="document_upload_submit",
            type="primary",
            disabled=uploaded_file is None,
            width="stretch",
        ):
            try:
                file_bytes = uploaded_file.getvalue()
                if replacement_id is None:
                    saved_document = backend.upload_document(
                        uploaded_file.name,
                        file_bytes,
                        admin_email,
                    )
                else:
                    saved_document = backend.replace_uploaded_document(
                        replacement_id,
                        uploaded_file.name,
                        file_bytes,
                        admin_email,
                    )
            except ValueError as error:
                st.error(str(error))
            except sqlite3.Error:
                _show_database_error()
            except OSError:
                st.error("The private document store is unavailable.")
            else:
                st.session_state["document_review_selection"] = (
                    saved_document["document_id"]
                )
                st.success(
                    "Document extracted and saved as a draft for administrator review."
                )
                st.rerun()

        if documents:
            st.subheader("Stored documents")
            st.dataframe(
                [
                    {
                        "Filename": document["original_filename"],
                        "Version": document["current_version"],
                        "Status": document["status"],
                        "Student AI": (
                            "Enabled" if document["ai_visible"] else "Off"
                        ),
                        "Size (bytes)": document["file_size_bytes"],
                        "Last updated": document["updated_at"],
                    }
                    for document in documents
                ],
                hide_index=True,
                alt="Current uploaded documents and their review status",
            )

            documents_by_id = {
                document["document_id"]: document for document in documents
            }
            document_ids = list(documents_by_id)
            saved_selection = st.session_state.get("document_review_selection")
            if saved_selection in documents_by_id:
                st.session_state["document_review_selection"] = saved_selection
            elif (
                st.session_state.get("document_review_selection")
                not in document_ids
            ):
                st.session_state["document_review_selection"] = document_ids[0]

            selected_document_id = st.selectbox(
                "Document to review",
                document_ids,
                format_func=lambda document_id: (
                    f"{documents_by_id[document_id]['original_filename']} "
                    f"(version {documents_by_id[document_id]['current_version']})"
                ),
                key="document_review_selection",
            )
            try:
                selected_document = backend.get_uploaded_document(
                    selected_document_id
                )
                history = backend.get_document_history(selected_document_id)
            except sqlite3.Error:
                _show_database_error()
                selected_document = None
                history = []

            if selected_document is not None:
                st.subheader("Extracted text review")
                st.write(
                    f"Status: **{selected_document['status']}** | "
                    f"Source file: **{selected_document['original_filename']}** | "
                    f"Version: **{selected_document['current_version']}**"
                )
                st.text_area(
                    "Extracted content (read-only)",
                    value=selected_document["extracted_text"],
                    height=350,
                    disabled=True,
                    key=f"document_preview_{selected_document_id}",
                )
                if (
                    selected_document["file_extension"] == ".pdf"
                    and not selected_document["extracted_text"]
                ):
                    st.warning(
                        "No searchable text was extracted. This may be a scanned "
                        "PDF; OCR is not implemented, so it cannot be approved."
                    )
                elif not selected_document["extracted_text"]:
                    st.warning("No text was extracted; this document cannot be approved.")

                if selected_document["status"] == "draft":
                    with st.form(
                        f"document_approval_form_{selected_document_id}"
                    ):
                        allow_ai = st.checkbox(
                            "Allow extracted text in student AI answers",
                            value=False,
                            key=f"document_allow_ai_{selected_document_id}",
                        )
                        st.caption(
                            "Only enable this for reviewed content intended for "
                            "student access. Matching text may be sent to Gemini."
                        )
                        confirm_review = st.checkbox(
                            "I reviewed this document and approve its content.",
                            key=f"document_confirm_review_{selected_document_id}",
                        )
                        approve_submitted = st.form_submit_button(
                            "Approve document",
                            type="primary",
                            width="stretch",
                        )

                    if approve_submitted:
                        if not confirm_review:
                            st.error("Confirm the review before approving.")
                        else:
                            try:
                                backend.approve_uploaded_document(
                                    selected_document_id,
                                    admin_email,
                                    allow_ai,
                                )
                            except ValueError as error:
                                st.error(str(error))
                            except sqlite3.Error:
                                _show_database_error()
                            else:
                                st.success("Document approved.")
                                st.rerun()
                elif selected_document["status"] == "approved":
                    with st.form(
                        f"document_ai_visibility_form_{selected_document_id}"
                    ):
                        allow_ai = st.checkbox(
                            "Allow extracted text in student AI answers",
                            value=selected_document["ai_visible"],
                            key=f"document_update_ai_{selected_document_id}",
                        )
                        st.caption(
                            "When enabled, matching extracted text may be sent "
                            "to Gemini, and its filename and update date appear "
                            "in citations. The original file is not served to students."
                        )
                        visibility_submitted = st.form_submit_button(
                            "Save AI access",
                            width="stretch",
                        )

                    if visibility_submitted:
                        try:
                            backend.set_uploaded_document_ai_visibility(
                                selected_document_id,
                                admin_email,
                                allow_ai,
                            )
                        except ValueError as error:
                            st.error(str(error))
                        except sqlite3.Error:
                            _show_database_error()
                        else:
                            st.success("AI access setting saved.")
                            st.rerun()

                if selected_document["status"] != "archived":
                    with st.form(
                        f"document_archive_form_{selected_document_id}"
                    ):
                        confirm_archive = st.checkbox(
                            "I confirm that this document should be archived.",
                            key=f"document_confirm_archive_{selected_document_id}",
                        )
                        archive_submitted = st.form_submit_button(
                            "Archive document",
                        )

                    if archive_submitted:
                        if not confirm_archive:
                            st.error("Confirm the archive action before continuing.")
                        else:
                            try:
                                backend.archive_uploaded_document(
                                    selected_document_id,
                                    admin_email,
                                )
                            except ValueError as error:
                                st.error(str(error))
                            except sqlite3.Error:
                                _show_database_error()
                            else:
                                st.success("Document archived.")
                                st.rerun()

                st.subheader("Upload and modification history")
                st.dataframe(
                    [
                        {
                            "Version": event["version"],
                            "Action": event["action"],
                            "Status": event["status"],
                            "Student AI": (
                                "Enabled" if event["ai_visible"] else "Off"
                            ),
                            "Filename": event["original_filename"],
                            "Administrator": event["actor"],
                            "Time": event["event_at"],
                        }
                        for event in history
                    ],
                    hide_index=True,
                    alt="Administrator actions and versions for this document",
                )
        else:
            st.info("No documents have been uploaded.")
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
