# QueueX Workshop Demo Script

**Target time:** about 5 minutes  
**Data rule:** use synthetic demo tokens only. Never enter real student,
financial, or personal information.

## Before the demo

- Open the [QueueX Streamlit demo](https://queuex-gpvw3gzapj8anfsppaktqf.streamlit.app/)
  in a private browser window. Confirm it loads without sign-in.
- Confirm token creation, tracking, and the Demo Admin actions work in the
  current deployment.
- To show AI, confirm the deployed app has its Gemini key configured in
  Streamlit secrets, then test one supported document question and one explicit
  token request. Never display or share the key.
- Start the local FastAPI service in a terminal with
  `python -m uvicorn api:app --reload`. Its interactive docs are local at
  `http://127.0.0.1:8000/docs`; FastAPI is not publicly deployed.
- Use a service with no waiting or serving tokens so the two new tokens are
  first in line. Do not reset a live database. The admin controls are
  demonstration-only and have no authentication.

If a preflight check fails, do not claim that step works. Explain the limitation
and continue only with the steps that pass.

## Timed walkthrough

### 0:00-0:35 - Problem and scope

**Say:** "QueueX is a small college-service queue prototype. It lets a visitor
create a demo token, check its queue status, and lets an unauthenticated demo
counter move tokens through the queue. The service and college information
shown here is sample data, not official guidance."

**Show:** Home screen and its sample-data warning.

### 0:35-1:20 - Create two tokens

**Do:** Open **Get a Token**, select **Admissions**, and create two demo tokens.

**Say:** "The first token is waiting. The queue position and estimated wait
come from the queue data; the wait is only an estimate."

**Show:** The token code and status after each creation. Note both codes for the
tracking and counter steps.

### 1:20-1:50 - Track a token

**Do:** Open **Track Token**, enter the first token code, and submit.

**Say:** "Tracking looks up the status associated with this token code. Use
synthetic demo codes only."

**Show:** Status, queue position, and estimated wait.

### 1:50-2:35 - Demo counter

**Do:** Open **Demo Admin**, select **Admissions**, and show the waiting list.
Choose **Call Next**, then **Complete Current**.

**Say:** "These controls are intentionally labelled demo-only and are not
protected by authentication. Calling and completing a token updates the
SQLite-backed queue."

**Show:** The first token being served and completed, the second remaining in
the waiting list, and the queue overview. Return to **Track Token** to show the
updated state if time allows.

### 2:35-3:20 - Document-grounded answer

**Do:** Open **AI Assistant** and ask: "What documents should I bring for
admission?"

**Say:** "The assistant retrieves passages from the bundled sample documents.
This sample does not list required documents, so the safe answer is to confirm
with the college office."

**Show:** The answer and its source filename. Do not present the sample as an
official college requirement.

### 3:20-4:05 - Explicit AI token request

**Do:** Ask: "Please create a token for Admissions."

**Say:** "The assistant can request only the configured token-generation tool.
I made a direct request, and the backend, not the model, confirms whether a
token was created."

**Show:** The exact token code only if the app reports successful creation.
Track that code if time permits. If the provider is unavailable, the request
is unclear, or success is not reported, say no token was created and skip any
success claim.

### 4:05-4:35 - API documentation

**Do:** Open `http://127.0.0.1:8000/docs` on the presenter's machine.

**Say:** "The local FastAPI service documents `POST /tokens` and
`GET /queue/{service_name}`. It reuses the backend queue rules. This API is
for local demonstration; it is not publicly hosted."

**Show:** The route list and request schema without creating extra tokens.

### 4:35-5:10 - Limitations and close

**Say:** "QueueX is a prototype. Admin controls have no authentication,
SQLite is not intended for multi-instance production hosting, queue times are
approximate, and the included college documents are samples. AI can be
unavailable and must not be treated as an authoritative source. No payment,
appointment, or real college-system integration is provided."

## Team rehearsal checklist

- Rehearse once in a clean private browser session and confirm the current
  public URL, manual token flow, tracking, and counter actions.
- Verify the RAG answer and AI-created token before presenting those steps;
  never show the API key. If either fails, report it honestly and skip the
  success claim.
- Keep the local API terminal available and confirm `/docs` loads before the
  presentation.
- Have each team member explain their owned file and one design decision:
  `app.py` (Streamlit UI), `backend.py` (queue rules), `db.py` (SQLite),
  `ai.py` (retrieval and controlled tool), or `api.py` (local HTTP routes).
