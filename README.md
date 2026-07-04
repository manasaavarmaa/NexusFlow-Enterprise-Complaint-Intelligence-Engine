# NexusFlow – Enterprise Complaint Intelligence Engine 📬

An AI-powered complaint management system that monitors your Gmail inbox in real time, automatically extracts structured ticket data from incoming emails using a local LLM, orchestrates the entire processing pipeline through a **LangGraph multi-agent state machine**, stores everything in a synchronized SQLite + Excel database, and presents it all through an interactive Streamlit dashboard.

No cloud AI APIs. No subscriptions. Runs entirely on your machine.

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [LangGraph Agent Pipeline](#langgraph-agent-pipeline)
- [Project Structure](#project-structure)
- [How It Works — Step by Step](#how-it-works--step-by-step)
- [Data Model](#data-model)
- [Dashboard Pages](#dashboard-pages)
- [Two-Way Data Sync](#two-way-data-sync)
- [Gmail Listener Modes](#gmail-listener-modes)
- [Configuration](#configuration)
- [Setup & Installation](#setup--installation)
- [Running the Project](#running-the-project)
- [Testing with Sample Emails](#testing-with-sample-emails)
- [File Descriptions](#file-descriptions)
- [Tech Stack](#tech-stack)
- [Dependencies](#dependencies)

---

## Overview

MailDesk solves a common problem in support teams: complaint emails arrive in an inbox, someone has to manually read them, create a ticket, assign a priority, and log it somewhere. This system does all of that automatically.

When an email arrives in your Gmail inbox, MailDesk:
1. Detects it instantly (push) or within 30 seconds (polling fallback)
2. Feeds the raw email into a **LangGraph StateGraph** as the initial state
3. The graph routes the email through 5 sequential agent nodes — each node is a pure function that reads and updates a shared `EmailState`
4. The LLM (Llama 3.1 8B via Ollama) extracts: ticket ID, priority, server/system name, issue description, customer name, and status
5. Conditional edges in the graph handle duplicate detection and validation failures — routing straight to `END` without storing
6. Valid complaints are saved to both SQLite and Excel simultaneously
7. The ticket is immediately visible in the Streamlit dashboard

---

## Features

### 🧠 LangGraph Multi-Agent Orchestration
- The entire processing pipeline is a compiled **LangGraph `StateGraph`**
- Each processing step is an independent **agent node** — `preprocess`, `extract`, `check_duplicate`, `validate`, `store`
- A shared **`EmailState`** TypedDict is passed between nodes, carrying the email, intermediate results, and a `status` flag
- **Conditional edges** route the flow based on node outcomes — duplicates and validation failures exit the graph immediately via `END` without reaching the store node
- The graph is compiled once at startup and reused for every email — zero overhead per invocation
- Clean separation of concerns: each node has a single responsibility and can be modified or replaced independently

### 🤖 AI-Powered Extraction
- Uses **Ollama** running **Llama 3.1 8B** locally — no OpenAI API key, no cost, no data leaving your machine
- Structured JSON extraction via a carefully crafted prompt template
- Extracts: ticket ID, priority level, affected server/system, issue summary, customer name, and current status
- Handles vague or informal email language gracefully
- Temperature set to 0.3 for consistent, deterministic outputs

### 📧 Always-On Gmail Monitoring
- **Push mode**: Registers a Gmail `watch()` with Google Cloud Pub/Sub — new emails trigger processing within seconds via a local HTTP webhook
- **Polling fallback**: If no Pub/Sub topic is configured, automatically falls back to polling Gmail every 30 seconds in a background thread — works out of the box with zero extra setup
- Processes existing unread emails on startup before entering watch mode
- Marks emails as read after successful processing
- Runs as a persistent background process — just leave `python main.py` running

### 🧹 Email Preprocessing
- Strips all HTML tags using BeautifulSoup
- Removes email signatures (detects `--` markers, "Sent from my iPhone", etc.)
- Removes forwarded email history and quoted reply chains
- Cleans excessive whitespace and blank lines
- Only the core complaint content is sent to the LLM, improving extraction accuracy

### 🔍 Duplicate Detection
- Before saving any complaint, checks the last 20 open tickets in the database
- Two-level check:
  - **Exact match**: identical issue text + same customer → graph exits via `END`
  - **Fuzzy match**: uses `SequenceMatcher` with an 85% similarity threshold → graph exits via `END`
- Prevents the same issue from being logged multiple times if a customer sends follow-up emails

### ✅ Data Validation & Normalization
- Validates that required fields (`ticket_id`, `issue`) are present before saving
- Normalizes priority values: maps "urgent" → "High", "info" → "Low", etc.
- Normalizes status values: maps "resolved" → "Closed", "pending" → "Open", etc.
- Sanitizes text fields — removes special characters and extra whitespace
- Uses **Pydantic v2** models for strict type validation
- Validation failures set `status = "validation_failed"` on the state — the conditional edge routes to `END`

### 🗄️ Dual Storage with Two-Way Sync
- Every complaint is saved to **both SQLite and Excel simultaneously**
- **Excel → SQLite sync**: If you edit the Excel file directly (e.g. change a status), those changes are automatically detected and applied to SQLite on the next dashboard load
- **SQLite → Excel sync**: Any update made through the dashboard or code is immediately reflected in the Excel file
- SQLite acts as the source of truth after each sync cycle
- Thread-safe writes using a `threading.Lock`
- SQLite has indexed columns (`ticket_id`, `status`, `priority`) for fast queries

### 📊 Interactive Dashboard
- Built with **Streamlit** and **Plotly**
- 7 pages: Overview, Open Complaints, High Priority, By Customer, By Server, Analytics, Settings
- Auto-syncs Excel ↔ SQLite on every page load
- Status management UI — change any ticket from Open → In Progress → Closed directly in the browser with a dropdown + Update button
- CSV export from the Settings page

### 📝 Structured Logging
- Every component logs to both console and `logs/app.log`
- Log level configurable via `.env`
- Timestamps, module names, and log levels on every line

---

## Architecture

```
Gmail Inbox
     │
     ▼
GmailListener (push webhook / polling fallback)
     │
     ▼ email dict
     │
     ▼
╔══════════════════════════════════════════════════════╗
║           LangGraph StateGraph                       ║
║                                                      ║
║  [preprocess] → [extract] → [check_duplicate]        ║
║                    │               │                 ║
║                   END             END                ║
║                 (error)        (duplicate)           ║
║                                   │                  ║
║                              [validate]              ║
║                                   │                  ║
║                                  END                 ║
║                          (validation_failed)         ║
║                                   │                  ║
║                               [store]                ║
║                                   │                  ║
║                                  END                 ║
╚══════════════════════════════════════════════════════╝
     │
     ▼
StorageManager ──────────────────────────────────┐
     │                                            │
     ▼                                            ▼
SQLite (complaints.db)                  Excel (complaints.xlsx)
     │                                            │
     └──────────────── two-way sync ──────────────┘
                              │
                              ▼
                   Streamlit Dashboard
```

---

## LangGraph Agent Pipeline

The core of MailDesk is a compiled LangGraph `StateGraph`. Every email is processed by invoking this graph with an initial `EmailState`.

### EmailState — Shared State Schema

```python
class EmailState(TypedDict):
    email: dict            # Raw email from GmailListener
    cleaned_body: str      # Output of preprocess node
    complaint_dict: dict   # Output of extract node (raw LLM JSON)
    complaint_obj: Any     # Output of validate node (ComplaintData Pydantic model)
    status: str            # "ok" | "error" | "duplicate" | "validation_failed"
    error_message: str     # Set when status != "ok"
```

### Agent Nodes

| Node | Agent Responsibility | Sets on State |
|---|---|---|
| `preprocess` | Strips HTML, signatures, forwarded history from email body | `cleaned_body` |
| `extract` | Calls Ollama LLM, parses JSON response, generates ticket ID | `complaint_dict` |
| `check_duplicate` | Exact + fuzzy match against last 20 open tickets in SQLite | `status = "duplicate"` if found |
| `validate` | Pydantic validation, priority/status normalization, field sanitization | `complaint_obj` |
| `store` | Saves to SQLite + Excel, marks email as read in Gmail | — |

### Graph Edges & Routing

```
preprocess
    │
    └──► extract
              │
              ├── status != "ok" ──► END  (extraction error)
              │
              └──► check_duplicate
                        │
                        ├── status == "duplicate" ──► END
                        │
                        └──► validate
                                  │
                                  ├── status == "validation_failed" ──► END
                                  │
                                  └──► store ──► END
```

Conditional edges are defined using routing functions that inspect `state["status"]`. If any node sets status to anything other than `"ok"`, the graph short-circuits to `END` — no further nodes are executed and the result is tallied as duplicate, validation_failed, or error accordingly.

### Why LangGraph?

- **Explicit state** — every piece of data flowing through the pipeline is visible in `EmailState`, making debugging trivial
- **Conditional routing** — duplicate and validation failures exit cleanly without nested `if/continue` chains
- **Node isolation** — each agent node is a pure function; you can swap, test, or extend any node independently
- **Compiled graph** — the graph is compiled once at startup (`graph.compile()`), validated for correctness, and reused for every email with zero overhead

---

## Project Structure

```
email-complaint-agent/
├── agents/
│   └── complaint_agent.py       # LangGraph StateGraph — nodes, edges, EmailState, agent
├── config/
│   └── settings.py              # All configuration, loaded from .env
├── dashboard/
│   └── streamlit_app.py         # Streamlit UI — 7 pages
├── data/
│   ├── complaints.db            # SQLite database
│   └── complaints.xlsx          # Excel mirror
├── logs/
│   └── app.log                  # Application log file
├── src/
│   ├── models.py                # Pydantic ComplaintData model
│   ├── email_listener.py        # Gmail API — push webhook + polling fallback
│   ├── preprocessing.py         # HTML/signature/history removal
│   ├── complaint_extractor.py   # Ollama LLM integration
│   ├── duplicate_detector.py    # Fuzzy duplicate checking
│   ├── validator.py             # Field validation + normalization
│   └── storage.py               # SQLite + Excel dual storage + two-way sync
├── tests/
│   └── test_pipeline.py
├── utils/
│   ├── helpers.py               # generate_ticket_id, normalize_priority, etc.
│   └── logger.py                # Logger setup
├── .env                         # Environment variables (not committed)
├── main.py                      # Entry point — always-on listener
├── requirements.txt
└── README.md
```

---

## How It Works — Step by Step

### 1. Startup (`main.py`)
- Initializes `ComplaintProcessingAgent` which compiles the LangGraph `StateGraph`
- Immediately fetches and processes any existing unread emails through the graph
- Calls `start_watch()` to begin always-on monitoring
- Blocks indefinitely, waiting for new mail triggers from the Gmail listener

### 2. Email Detection (`email_listener.py`)

**Push mode** (if `GMAIL_PUBSUB_TOPIC` is set):
- Gmail API `watch()` is registered, pointing to a Google Cloud Pub/Sub topic
- A local HTTP server listens on `GMAIL_WEBHOOK_PORT` (default: 8080)
- When Gmail delivers a Pub/Sub notification, the webhook decodes the base64 payload, extracts the new `historyId`, and fetches only the new messages via `users.history.list`
- New messages are passed directly to `agent.process_email_list()`

**Polling fallback** (default, no extra setup needed):
- A background thread polls `users.messages.list?q=is:unread` every 30 seconds
- Tracks already-seen message IDs to avoid reprocessing
- New messages are passed directly to `agent.process_email_list()`

### 3. LangGraph Graph Invocation (`complaint_agent.py`)
- For each email, an `EmailState` is constructed with the raw email dict and `status = "ok"`
- `graph.invoke(initial_state)` runs the compiled StateGraph
- The graph executes nodes sequentially, passing updated state between them
- Conditional edges check `state["status"]` after each node to decide the next step
- The final state is inspected to tally results (successful / duplicate / validation_failed / error)

### 4. Preprocess Node (`preprocessing.py`)
- HTML is parsed with BeautifulSoup; `<script>` and `<style>` tags are removed first
- Signature detection scans line by line for patterns like `--`, "Sent from", "On ... wrote:"
- Everything after the first signature marker is discarded
- Forwarded history (lines starting with `>`, "Original Message" separators) is stripped
- Final whitespace cleanup produces clean, dense complaint text
- Sets `cleaned_body` on the state

### 5. Extract Node (`complaint_extractor.py`)
- The cleaned email body (truncated to 2000 chars) is injected into a prompt template
- The prompt instructs the model to respond with only a JSON object containing 6 fields
- Sent to Ollama's `/api/generate` endpoint with `stream: false` and `temperature: 0.3`
- The response is parsed with a regex to extract the JSON block, then `json.loads`
- Email metadata (`from`, `subject`) is attached after extraction
- Sets `complaint_dict` on the state; sets `status = "error"` if LLM returns nothing

### 6. Check Duplicate Node (`duplicate_detector.py`)
- Queries the 20 most recent non-closed complaints from SQLite
- For each: first checks exact string match (case-insensitive) on issue + customer
- Then computes `SequenceMatcher.ratio()` on the first 100 characters of the issue text
- If similarity ≥ 0.85 and same customer → sets `status = "duplicate"` on the state
- Conditional edge routes to `END` — the store node is never reached

### 7. Validate Node (`validator.py`)
- Checks `ticket_id` and `issue` are present and non-empty
- Runs normalization: priority and status values are mapped to canonical forms
- Text fields are sanitized (collapse whitespace, strip special chars)
- Constructs a `ComplaintData` Pydantic model — type errors set `status = "validation_failed"`
- Sets `complaint_obj` on the state on success

### 8. Store Node (`storage.py`)
- Inserts into SQLite with `INSERT OR IGNORE` (ticket_id is UNIQUE)
- Immediately rewrites the entire Excel file from SQLite after every insert
- Marks the email as read in Gmail via the Gmail API
- On dashboard load, `sync()` is called: reads Excel, upserts any new/changed rows into SQLite, then rewrites Excel

---

## Data Model

Every complaint is stored with these fields:

| Field | Type | Description |
|---|---|---|
| `ticket_id` | TEXT (unique) | Format: `TKT-YYYYMMDDHHMMSS` |
| `priority` | TEXT | `Critical`, `High`, `Medium`, `Low` |
| `server` | TEXT (nullable) | Affected server or system name |
| `issue` | TEXT | Main issue description extracted by LLM |
| `customer` | TEXT (nullable) | Customer or company name |
| `status` | TEXT | `Open`, `In Progress`, `Closed` |
| `email_from` | TEXT (nullable) | Sender email address |
| `email_subject` | TEXT (nullable) | Original email subject line |
| `created_at` | TIMESTAMP | When the ticket was created |
| `updated_at` | TIMESTAMP | Last status update time |

---

## Dashboard Pages

### Overview
- 5 KPI metrics: Total, Open, High Priority, Critical, Closed
- Pie chart: complaints by status
- Bar chart: complaints by priority
- Line chart: daily complaint trend over time
- Table: 5 most recent complaints

### Open Complaints
- Lists all tickets with status = `Open`
- Filter by priority (All / Critical / High / Medium / Low)
- Per-row status dropdown (Open → In Progress → Closed) with an **Update** button
- Changes are saved to SQLite and Excel immediately, page auto-refreshes

### High Priority
- Lists all `Critical` and `High` priority tickets
- Color-coded icons: 🔴 Critical, 🟠 High
- Shows ticket ID, issue summary, and customer

### By Customer
- Bar chart of complaint volume per customer
- Customer selector to drill down into individual customer's tickets

### By Server
- Bar chart of issues per server/system
- Only shown when server data is available

### Analytics
- Side-by-side pie charts for status and priority distribution
- Key metrics: total complaints, average issues per customer, average issues per server

### Settings
- Refresh database button
- Export all complaints to CSV with a one-click download button

---

## Two-Way Data Sync

The sync logic runs every time the dashboard loads and after every write operation.

**Excel → SQLite** (catching manual edits to the Excel file):
- Reads the Excel file row by row
- If a `ticket_id` doesn't exist in SQLite → inserts it as a new complaint
- If it exists and the `status` column differs → updates the status in SQLite

**SQLite → Excel** (after any programmatic change):
- Runs a full `SELECT *` from SQLite
- Overwrites the Excel file completely with the latest data

This means:
- You can open `data/complaints.xlsx`, change a status cell, save the file, and the next dashboard load will pick it up
- Any ticket created by the email pipeline appears in Excel within seconds
- Both files are always consistent with each other

---

## Gmail Listener Modes

### Mode 1: Push Notifications (Recommended for production)

Requires a Google Cloud project with Pub/Sub enabled.

1. Create a Pub/Sub topic in Google Cloud Console
2. Create a push subscription pointing to `http://YOUR_SERVER_IP:8080`
3. Grant `gmail-api-push@system.gserviceaccount.com` the `Pub/Sub Publisher` role on the topic
4. Add to `.env`:
```
GMAIL_PUBSUB_TOPIC=projects/YOUR_PROJECT_ID/topics/YOUR_TOPIC_NAME
GMAIL_WEBHOOK_PORT=8080
```

New emails will trigger processing within 1–3 seconds.

### Mode 2: Polling Fallback (Default, zero setup)

If `GMAIL_PUBSUB_TOPIC` is not set in `.env`, the system automatically polls Gmail every 30 seconds. No Google Cloud setup needed. New emails are processed within 30 seconds of arrival.

---

## Configuration

All configuration is in `.env` at the project root:

```env
# Gmail OAuth credentials file (downloaded from Google Cloud Console)
GMAIL_CREDENTIALS_FILE=/path/to/credentials.json

# Token file — auto-created after first OAuth login
GMAIL_TOKEN_FILE=token.pickle

# Ollama settings
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1:8b

# Storage paths
DB_PATH=data/complaints.db
EXCEL_PATH=data/complaints.xlsx

# Logging: DEBUG, INFO, WARNING, ERROR
LOG_LEVEL=INFO

# How many unread emails to process in one batch on startup
BATCH_SIZE=5

# Gmail push notifications (optional — leave blank to use polling)
GMAIL_PUBSUB_TOPIC=
GMAIL_WEBHOOK_PORT=8080
```

---

## Setup & Installation

### Prerequisites
- Python 3.9+
- [Ollama](https://ollama.com) installed and running
- A Google Cloud project with Gmail API enabled
- OAuth 2.0 credentials (`credentials.json`) downloaded

### Step 1: Install Ollama and pull the model
```bash
# Install Ollama from https://ollama.com
ollama pull llama3.1:8b
ollama serve
```

### Step 2: Set up Gmail API credentials
1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a project → Enable **Gmail API**
3. Go to **APIs & Services → Credentials → Create Credentials → OAuth 2.0 Client ID**
4. Application type: **Desktop App**
5. Download the JSON file → save as `credentials.json` in the project root (or set `GMAIL_CREDENTIALS_FILE` in `.env`)
6. Go to **OAuth consent screen → Test users** → add your Gmail address

### Step 3: Clone and install dependencies
```bash
git clone <repo-url>
cd email-complaint-agent
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Step 4: Configure environment
```bash
cp .env.example .env
# Edit .env with your paths and settings
```

### Step 5: First run (OAuth login)
```bash
python main.py
```
A browser window opens for Gmail OAuth authorization. After approving, `token.pickle` is saved and the app runs without prompting again.

---

## Running the Project

### Always-on email listener (terminal 1)
```bash
cd email-complaint-agent
source venv/bin/activate
python main.py
```

### Dashboard (terminal 2)
```bash
cd email-complaint-agent
source venv/bin/activate
streamlit run dashboard/streamlit_app.py
```

Dashboard is available at `http://localhost:8501`

### Process existing unread emails once and exit
```bash
python main.py once
```

---

## Testing with Sample Emails

Send these to your monitored Gmail address from any email account:

**Critical — Server Down**
```
Subject: URGENT - Production Server APP-01 is Down

Our production server APP-01 has been completely unresponsive since 2:00 AM.
All customers are unable to access the application. This is critically
impacting business operations. Please treat this as highest priority.

John Smith, TechCorp Ltd
```

**High — Feature Bug**
```
Subject: Product Search Not Working

The product search feature on our portal stopped working since yesterday's
update. Customers cannot search by name or category.

Sarah Jones, RetailCo
```

**Medium — Performance Issue**
```
Subject: Slow Dashboard Loading

Our analytics dashboard on server DASH-03 has been loading very slowly
for the past few days — about 30 seconds per load.

Mike Brown, Startup.io
```

---

## File Descriptions

| File | Purpose |
|---|---|
| `main.py` | Entry point — starts always-on listener, processes startup backlog |
| `agents/complaint_agent.py` | LangGraph `StateGraph` definition — `EmailState`, 5 agent nodes, conditional edges, `ComplaintProcessingAgent` |
| `src/email_listener.py` | Gmail API authentication, push webhook server, polling fallback, message fetching |
| `src/preprocessing.py` | Strips HTML, signatures, forwarded history, and whitespace from email bodies |
| `src/complaint_extractor.py` | Builds the LLM prompt, calls Ollama API, parses JSON response |
| `src/duplicate_detector.py` | Exact and fuzzy duplicate detection using SequenceMatcher |
| `src/validator.py` | Required field checks, priority/status normalization, Pydantic model construction |
| `src/storage.py` | SQLite + Excel writes, two-way sync logic, thread-safe locking |
| `src/models.py` | Pydantic v2 `ComplaintData` model definition |
| `config/settings.py` | Loads all settings from `.env` with sensible defaults |
| `dashboard/streamlit_app.py` | 7-page Streamlit dashboard with charts, filters, and status management |
| `utils/logger.py` | Configures console + file logging for all modules |
| `utils/helpers.py` | `generate_ticket_id`, `normalize_priority`, `normalize_status`, `sanitize_string` |

---

## Tech Stack

**AI & Orchestration**
- Ollama + Llama 3.1 8B — local LLM for complaint extraction
- LangGraph — multi-agent StateGraph orchestration
- Pydantic v2 — data validation and state modeling

**Email**
- Gmail API (google-api-python-client) — email fetching and marking as read
- Google Auth OAuth2 — authentication
- Google Cloud Pub/Sub — push notification trigger (optional)

**Storage**
- SQLite — primary database with indexed queries
- Excel (openpyxl + pandas) — human-readable mirror with two-way sync

**Frontend**
- Streamlit — interactive web dashboard
- Plotly — charts and visualizations

**Utilities**
- BeautifulSoup — HTML stripping
- python-dotenv — environment configuration
- threading.Lock — thread-safe concurrent writes

---

## Dependencies

| Package | Purpose |
|---|---|
| `google-api-python-client` | Gmail API client |
| `google-auth-oauthlib` | OAuth 2.0 flow for Gmail |
| `google-auth-httplib2` | HTTP transport for Google auth |
| `langgraph >= 0.2.0` | Multi-agent StateGraph orchestration |
| `beautifulsoup4` | HTML parsing and stripping |
| `html2text` | HTML to plain text conversion |
| `pydantic >= 2.9` | Data validation and modeling |
| `python-dotenv` | `.env` file loading |
| `requests` | HTTP calls to Ollama API |
| `streamlit` | Web dashboard framework |
| `plotly` | Interactive charts |
| `pandas` | DataFrame operations and Excel I/O |
| `openpyxl` | Excel file read/write backend |
| `python-dateutil` | Date parsing utilities |
| `pytest` | Testing framework |
| `typing-extensions >= 4.12` | Backported type hints |

---
