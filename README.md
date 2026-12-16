# QueueX

QueueX is a college queue-management prototype. Students can create demo
service tokens and check queue progress. A demo counter screen can call and
complete tokens, and the AI assistant can answer questions using the approved
sample college documents in `data/`.

> **Demo and privacy notice:** Use sample, synthetic, or public information
only. Do not enter real student records, personal documents, financial
information, or payment details. QueueX is not a production college system.

## Requirements

- Windows 10/11 with PowerShell (commands below use PowerShell syntax).
- Python 3.11 or newer and Git.
- Internet access to install the pinned Python dependencies.
- Optional: a Gemini API key to use AI features. Token, queue, and local API
  features do not require a Gemini key.

The direct dependencies and pinned versions are listed in `requirements.txt`.
The project has no separate automated test suite; follow the smoke-test steps
below to verify the app and API.

## Get the project running

### 1. Clone and enter the project

Replace `<repository-url>` with the URL shared by your team:

```powershell
git clone <repository-url>
Set-Location QueueXMiniProject
```

### 2. Create and activate a virtual environment

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If PowerShell blocks activation, allow it only for the current terminal and
activate again:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process
.\.venv\Scripts\Activate.ps1
```

Confirm the application dependencies import:

```powershell
python -c "import streamlit, fastapi, uvicorn, dotenv, openai; print('QueueX dependencies are ready.')"
```

### 3. Configure Gemini (optional)

Make a local environment file from the harmless template:

```powershell
Copy-Item .env.example .env
notepad .env
```

To enable AI answers and AI-assisted token requests, replace the placeholder
value with your private Gemini API key:

```text
GEMINI_API_KEY=your_private_key
```

Save `.env` locally and never commit or share it. The app also supports
`GEMINI_API_KEY` from Streamlit secrets when deployed. Without a configured
key, AI screens show a safe message; core queue functionality remains usable.

### 4. Start the Streamlit app

In the activated environment:

```powershell
python -m streamlit run app.py
```

Open the **Local URL** printed in the terminal (normally
`http://localhost:8501`). Keep this terminal open while using the app.

### 5. Start the FastAPI service (optional)

Open a second PowerShell terminal, enter the project directory, and activate
the same environment:

```powershell
Set-Location QueueXMiniProject
.\.venv\Scripts\Activate.ps1
python -m uvicorn api:app --reload
```

The API is available locally at `http://127.0.0.1:8000`. Open
`http://127.0.0.1:8000/docs` to try its endpoints in the interactive API docs.
The API and Streamlit app run as separate local processes; the Streamlit queue
workflow uses the backend directly and does not require the API process.

## Screenshots

These screenshots were captured from the running QueueX Streamlit app. They
show the sample-data warning and demo controls; no API key or personal data is
displayed.

### Home

![QueueX Home screen](docs/queuex-home.png)

### Demo counter

![QueueX Demo Admin screen](docs/queuex-admin.png)

## Use QueueX

The sidebar navigates between the screens:

- **Home:** introduction and links to the main student tasks.
- **Get a Token:** choose an active service and create a synthetic demo token.
  The result shows the token code, status, queue details, and estimated wait.
- **Track Token:** enter a token code (for example `ADM-0001`) to view its
  current status and queue information.
- **AI Assistant:** ask a question about the approved sample documents or
  clearly request a demo token. The assistant cites document sources when
  available. AI output is not authoritative; verify college requirements with
  the college office.
- **Demo Admin:** view a selected service's waiting list, call the next token,
  complete the serving token, and see an overview across services. These
  controls have **no authentication** and are demonstration-only.

Queue wait times are approximate estimates, not guaranteed service times.
Demo tokens and queue information are stored in the local SQLite database
`queuex.db`, created and initialized by the application.

## Smoke tests

### Streamlit workflow

1. Open **Get a Token**, select Admissions, and create a demo token. Confirm a
   token code (such as `ADM-0001`) and its details appear.
2. Open **Track Token**, enter that token code, and check its status.
3. Create another Admissions token, then open **Demo Admin**.
4. Select Admissions and verify the waiting list. Choose **Call Next** and
   confirm that the first token becomes serving.
5. Choose **Complete Current**. Verify the first token is completed and the
   second remains waiting. Check both tokens in **Track Token**.
6. Open **AI Assistant**. With no key, confirm a safe configuration message
   appears. With a valid key, try a question supported by a sample document and
   confirm sources are shown. An unsupported question should return a
   verification response rather than invented college facts.

### API workflow

With the FastAPI service running, create a token from PowerShell:

```powershell
$created = Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/tokens `
  -ContentType 'application/json' `
  -Body '{"service_name":"Admissions"}'
$created
```

Confirm a successful response and token code, then retrieve the service queue:

```powershell
Invoke-RestMethod -Method Get `
  -Uri http://127.0.0.1:8000/queue/Admissions
```

Try an unknown service for each endpoint. `POST /tokens` should return HTTP 400
and `GET /queue/Nope` should return HTTP 404:

```powershell
try {
  Invoke-RestMethod -Method Post `
    -Uri http://127.0.0.1:8000/tokens `
    -ContentType 'application/json' `
    -Body '{"service_name":"Nope"}'
} catch {
  $_.Exception.Response.StatusCode.value__
}

try {
  Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8000/queue/Nope
} catch {
  $_.Exception.Response.StatusCode.value__
}
```

Expected output for the final two commands is `400` and `404`.

## Architecture

| File/folder | Responsibility |
|---|---|
| `app.py` | Streamlit UI and user-facing messages |
| `backend.py` | Queue validation, token creation, status, and counter rules |
| `db.py` | SQLite schema, seed services, and parameterized database operations |
| `ai.py` | Gemini client, approved-document retrieval, and the controlled token tool |
| `api.py` | FastAPI routes that reuse backend functions |
| `data/` | Approved sample college information documents |
| `docs/QueueX.md` | Software requirements and API contract |

SQLite is local to the running application. The app initializes the schema and
sample services on startup; seed data is safe to initialize more than once.

## Prototype limitations

- This is a student demonstration, not production software.
- Service data and information documents are samples; verify real requirements
  with official college sources.
- Demo Admin has no authentication and must not be exposed as an operational
  counter interface.
- SQLite is suitable for local demonstration, not multi-instance production
  hosting or concurrent hosted persistence.
- Estimated waits are approximate. No real appointment, payment, notification,
  or college-system integration is provided.
- The Streamlit app can be deployed to Streamlit Community Cloud with secrets
  configured in its dashboard. The FastAPI service is documented for local
  use only; no public API deployment is claimed.
#   Q u e u e X  
 