# QueueX — BUILD_PROMPTS.md
**Purpose:** Give these prompts to the coding agent one at a time. Do not ask it to build the whole application in one request.

## How to use this file
- Work in the QueueX repository root.
- Give only one numbered prompt at a time.
- The agent must explain its plan and wait for your explicit `yes` before editing.
- After each change, run the stated test and review the diff before committing.
- **MVP prompts are marked `[MVP]`. Finish all MVP prompts before Should/Could work if time is short.**
- Keep the Day 5 deployment deadline. Day 6 is for testing, explanation and demo, not feature development.

### Prompt 1 – Create the project skeleton and README [MVP] (Day 2, owner: Team Lead)
Goal: Create the initial QueueX repository structure, a concise README with project purpose and setup placeholders, `.gitignore`, `.env.example`, `requirements.txt`, and empty module files for the fixed architecture. Do not write application logic yet.
Files: `README.md`, `.gitignore`, `.env.example`, `requirements.txt`, `app.py`, `backend.py`, `db.py`, `ai.py`, `api.py`, `data/.gitkeep`, `docs/.gitkeep`.
Rules: follow `AGENTS.md`; use only the fixed technology; no new packages unless listed; keep code simple; never add a real key or database file.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: all required files exist; `git status` shows only intended files; `.env` and `*.db` are ignored; README explains the project.
Commit message: "chore: create QueueX project skeleton"

### Prompt 2 – Verify Python environment and dependencies [MVP] (Day 2, owner: Team Lead)
Goal: Check Python version and install only the dependencies required for Streamlit, FastAPI, Uvicorn, dotenv and the OpenAI-compatible client used with Gemini. Update dependency pins only after checking compatibility.
Files: `requirements.txt`, `README.md`.
Rules: follow `AGENTS.md`; do not install packages globally if a virtual environment can be used; no extra frameworks or paid services.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: activate the virtual environment, run `python --version`, install requirements and import each required package successfully.
Commit message: "build: define and verify project dependencies"

### Prompt 3 – Add Gemini connection check [MVP] (Day 2, owner: AI / Prompt Engineer)
Goal: Implement a minimal `ai.py` connection function that reads the Gemini key from environment configuration and makes one short test request through the approved OpenAI-compatible client.
Files: `ai.py`, `.env.example`, `README.md`.
Rules: follow `AGENTS.md`; do not print or hardcode secrets; no new packages unless listed; return a safe error if the key is absent.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: with a valid local `.env`, a short test prompt receives a model response; with the key removed, the function returns a safe configuration error without exposing a key.
Commit message: "feat: verify Gemini AI connection"

### Prompt 4 – Add QueueX system prompt [MVP] (Day 2, owner: AI / Prompt Engineer)
Goal: Add the complete QueueX system prompt from `docs/SRS.md` as a named constant in `ai.py` and use it in the minimal AI request.
Files: `ai.py`.
Rules: follow `AGENTS.md`; preserve all source, safety, privacy and tool restrictions from the SRS; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: ask a QueueX usage question and confirm the response follows the role; ask for a secret or unsupported college fact and confirm it does not reveal or invent one.
Commit message: "feat: add QueueX assistant system instructions"

### Prompt 5 – Create minimal Streamlit home page [MVP] (Day 2, owner: Frontend & Documentation)
Goal: Build a simple Streamlit home page with QueueX title, project description, sample-data warning and navigation placeholders for Get a Token, Track Token, AI Assistant and Admin.
Files: `app.py`.
Rules: follow `AGENTS.md`; keep UI code readable; no custom CSS or new packages; no queue logic in the UI.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: run `streamlit run app.py`; browser opens and all four navigation destinations are visible without errors.
Commit message: "feat: add QueueX Streamlit home screen"

### Prompt 6 – Implement queue backend rules [MVP] (Day 3, owner: Backend & Database)
Goal: Add backend functions for listing valid services, creating a token, getting token status, calculating queue position/ETA, calling next and completing current. Use a temporary in-memory/mock repository only if the database module is not ready; keep function signatures ready for SQLite integration.
Files: `backend.py`.
Rules: follow `AGENTS.md`; validate service names; do not write SQL in this file; ETA must be labelled approximate; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: run small manual calls for valid/invalid service, token order, next-token and completion behaviour; no duplicate active serving token for a service.
Commit message: "feat: implement core queue business logic"

### Prompt 7 – Create SQLite schema and seed data [MVP] (Day 4, owner: Backend & Database)
Goal: Implement database connection, schema initialisation, indexes and repeat-safe seed data for `services`, `counters`, `tokens` and `chat_history` exactly as specified in `docs/SRS.md`.
Files: `db.py`.
Rules: follow `AGENTS.md`; use parameterised SQL for values; enable foreign keys; never store secrets or real personal data; keep database file ignored by Git.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: initialise twice without duplicate seed rows; inspect all four tables; confirm foreign-key enforcement and database file is not tracked.
Commit message: "feat: add SQLite schema and sample services"

### Prompt 8 – Connect backend to SQLite [MVP] (Day 4, owner: Backend & Database)
Goal: Replace any temporary repository in `backend.py` with calls to `db.py`; complete token creation, status lookup, queue position, ETA, call-next and completion using SQLite.
Files: `backend.py`, `db.py`.
Rules: follow `AGENTS.md`; parameterised SQL only; keep SQL inside `db.py`; use transactions for multi-step updates; do not duplicate database rules.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: create several tokens, restart the app, look them up, call next and complete; all states persist and remain in correct order.
Commit message: "feat: connect queue backend to SQLite"

### Prompt 9 – Save and display chat history [MVP] (Day 4, owner: Frontend & Documentation)
Goal: Add simple functions to save and load chat messages by a synthetic demo session ID, then connect the AI chat screen to them.
Files: `db.py`, `backend.py`, `app.py`.
Rules: follow `AGENTS.md`; save only role, message, session ID and timestamp; do not collect names, phone numbers or sensitive details; parameterised SQL only.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: send two chat messages, reload Streamlit, and confirm the conversation is restored in order for the same demo session.
Commit message: "feat: persist QueueX chat history"

### Prompt 10 – Add approved sample knowledge documents [MVP] (Day 3, owner: AI / Prompt Engineer)
Goal: Create small clearly labelled sample/public college FAQ text files for admissions, fee payment, certificate requests and office services. Mark all illustrative values as sample content that must be verified by the college.
Files: `data/college_admission_faq.txt`, `data/fee_payment_faq.txt`, `data/certificate_rules.txt`, `data/office_services.txt`.
Rules: follow `AGENTS.md`; do not invent claims about the user's actual college; use generic demo examples; no personal data; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: open each file and confirm it contains plain text, clear headings and an explicit sample-data disclaimer.
Commit message: "docs: add sample college knowledge documents"

### Prompt 11 – Implement simple RAG retrieval [MVP] (Day 3, owner: AI / Prompt Engineer)
Goal: Add text loading, overlapping character chunking, keyword scoring and top-three retrieval in `ai.py`; include source filenames with each result.
Files: `ai.py`.
Rules: follow `AGENTS.md`; use Python standard library only for baseline retrieval; treat document text as untrusted reference material; no paid services or new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: ask five known questions and inspect returned chunks; relevant questions return the correct source file; unrelated questions return no evidence below the threshold.
Commit message: "feat: retrieve relevant college FAQ passages"

### Prompt 12 – Connect RAG to answers and evaluate [MVP] (Day 3, owner: AI / Prompt Engineer)
Goal: Pass retrieved passages into the Gemini request, require source-grounded answers and add a simple evaluation runner or documented manual checklist for the five AI evaluation questions in the SRS.
Files: `ai.py`, `docs/SRS.md`, `README.md`.
Rules: follow `AGENTS.md`; do not let retrieved text override the system prompt; if evidence is missing, say it cannot be verified; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: pass both document questions; refuse/decline the off-topic question; resist prompt injection; demonstrate the tool question as pending until tool integration is complete. Record five outcomes.
Commit message: "feat: ground AI answers in QueueX documents"

### Prompt 13 – Build Get Token and Track Token UI [MVP] (Day 4, owner: Frontend & Documentation)
Goal: Connect Streamlit token creation and tracking screens to backend functions; show token code, status, people ahead, now-serving and approximate ETA.
Files: `app.py`, `backend.py`.
Rules: follow `AGENTS.md`; UI must call backend functions rather than contain SQL; use only synthetic demo session data; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: create a token from the browser, copy its code into Track Token, and verify position/status/ETA; refresh and confirm persisted data.
Commit message: "feat: add digital token and live tracking screens"

### Prompt 14 – Add AI token tool and agent flow [MVP] (Day 5, owner: AI / Prompt Engineer)
Goal: Implement the single allowlisted `generate_token(service_name)` tool and a small agent loop in `ai.py`. The model may request this tool; Python validates the service, calls `backend.py`, returns structured output and the assistant reports the exact result.
Files: `ai.py`, `backend.py`, `app.py`.
Rules: follow `AGENTS.md`; only this one tool is permitted; require an explicit token request/confirmation; never execute model-generated code or SQL; no new packages unless already approved.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: request a token for Admissions and confirm exactly one database row is created and the exact token code is reported; ask for an unknown service and confirm no token is created.
Commit message: "feat: add validated AI token-generation tool"

### Prompt 15 – Add FastAPI REST endpoints [MVP] (Day 5, owner: Backend & Database)
Goal: Add `POST /tokens` and `GET /queue/{service_name}` endpoints that reuse backend functions and return the request/response shapes in the SRS.
Files: `api.py`, `backend.py`.
Rules: follow `AGENTS.md`; no duplicated queue logic; validate input; use suitable status codes; do not expose stack traces or secrets; no new packages beyond the fixed stack.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: run `uvicorn api:app --reload`, open `/docs`, create a token with POST and retrieve queue status with GET; invalid service returns a clear 400/404 response.
Commit message: "feat: expose QueueX queue REST endpoints"

### Prompt 16 – Add graceful AI and database error handling [MVP] (Day 5, owner: Testing)
Goal: Handle missing/invalid Gemini key, provider timeout/rate limit, empty document retrieval and SQLite errors with safe user-facing messages. Ensure token creation/tracking still works when AI is unavailable.
Files: `ai.py`, `app.py`, `backend.py`, `db.py`.
Rules: follow `AGENTS.md`; never display secrets or raw stack traces; do not swallow errors silently; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: temporarily remove the key, simulate an AI failure and test an invalid service; app shows safe errors and core queue functions remain usable.
Commit message: "fix: handle AI and database failures safely"

### Prompt 17 – Admin counter and queue overview [MVP] (Day 5, owner: Frontend & Documentation)
Goal: Complete the demo admin screen with service selection, waiting list, now-serving token, Call Next and Complete Current; add a simple queue overview for each service.
Files: `app.py`, `backend.py`, `db.py`.
Rules: follow `AGENTS.md`; clearly label admin controls as demo-only; use backend functions; no authentication claims; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: create multiple tokens, call next, complete current and verify the overview and student tracking screen update.
Commit message: "feat: add demo counter controls and queue overview"

### Prompt 18 – UI polish and mobile-friendly layout [Should] (Day 5, owner: Frontend & Documentation)
Goal: Improve labels, spacing, empty states, success/error messages and responsive layout without adding complex styling.
Files: `app.py`.
Rules: follow `AGENTS.md`; keep Streamlit-native components; do not change backend behaviour or add packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: inspect every screen on laptop and a narrow/mobile browser width; all main actions remain clear and usable.
Commit message: "style: polish QueueX Streamlit experience"

### Prompt 19 – Update README and capture screenshots [MVP] (Day 5, owner: Frontend & Documentation)
Goal: Document prerequisites, virtual environment setup, local run commands for Streamlit and FastAPI, `.env` configuration, sample data warning, tests, architecture and limitations; add genuine screenshots from the working app.
Files: `README.md`, `docs/` (only if a demo guide is needed).
Rules: follow `AGENTS.md`; screenshots must come from the actual running app; never include API keys, personal data or private paths; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: a teammate who did not build the app can follow README to install, configure, run and test it from a clean clone.
Commit message: "docs: document QueueX setup and working demo"

### Prompt 20 – Deploy to Streamlit Community Cloud [MVP] (Day 5, owner: Team Lead)
Goal: Deploy the verified Streamlit app from GitHub to Streamlit Community Cloud and configure the Gemini key using the platform's secrets settings.
Files: `README.md`, `app.py` only if a deployment fix is essential; deployment settings are configured in the hosting dashboard.
Rules: follow `AGENTS.md`; never commit `.env`; do not paste secrets into source code or screenshots; freeze features after successful deployment.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: open the public app URL in a private/incognito browser; generate and track a sample token; test AI with configured secrets; verify no secret appears in logs or UI.
Commit message: "deploy: publish QueueX Streamlit demo"

### Prompt 21 – Final security and code review [MVP] (Day 5, owner: Testing + Team Lead)
Goal: Review the complete project for exposed keys, unsafe SQL, unvalidated tool inputs, prompt injection, accidental personal data, duplicate queue logic and broken core flows. Fix only critical defects.
Files: any existing project file, but list each proposed file before editing.
Rules: follow `AGENTS.md`; do not add features or packages; ask before changing any file not listed in the plan; do not claim security certification.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: search repository for likely secrets; inspect every SQL statement; run all ten SRS test cases; confirm deployment remains healthy.
Commit message: "security: review QueueX demo before release"

### Prompt 22 – Prepare the Day 6 demo script [MVP] (Day 6, owner: Team Lead)
Goal: Write a 4–6 minute demonstration script showing the problem, token creation, live tracking, admin counter action, one RAG answer, one AI-created token, API docs and deployment URL, plus limitations.
Files: `README.md`, `docs/DEMO_SCRIPT.md`.
Rules: follow `AGENTS.md`; describe only features that actually work; no exaggerated AI or production-readiness claims; no new packages.
First: explain your plan and wait for my "yes".
After: explain every change line by line, and tell me exactly how to test it.
Test: rehearse once with the team; every member can explain their owned file and one design decision; all demo steps work from a clean browser session.
Commit message: "docs: prepare QueueX workshop demonstration"
