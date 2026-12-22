# DecisionLens

**DecisionLens** is a document-grounded analysis application that lets users upload PDF and TXT files, ask questions about their contents, and receive concise answers generated from relevant document excerpts.

The application combines a React frontend with a FastAPI backend. Uploaded text is extracted and split into chunks, relevant chunks are retrieved with TF-IDF similarity, and a locally running **Ollama Llama 3** model generates the response.

> **Implementation note:** This README documents the code currently present in the repository. The active retrieval path is in-memory TF-IDF and the active generation path calls Ollama. Although the repository contains older references and artifacts for Gemini and FAISS, those are not used by the current upload-to-chat pipeline.

---

## Table of Contents

- [Features](#features)
- [Technology Stack](#technology-stack)
- [Architecture](#architecture)
- [Application Workflow](#application-workflow)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Getting Started](#getting-started)
  - [1. Clone the repository](#1-clone-the-repository)
  - [2. Configure the backend](#2-configure-the-backend)
  - [3. Install and configure Ollama](#3-install-and-configure-ollama)
  - [4. Configure the frontend](#4-configure-the-frontend)
  - [5. Start the application](#5-start-the-application)
- [Environment Variables](#environment-variables)
- [Database](#database)
- [API Reference](#api-reference)
- [Authentication and Security](#authentication-and-security)
- [Important Implementation Details](#important-implementation-details)
- [Testing and Build](#testing-and-build)
- [Deployment Notes](#deployment-notes)
- [Known Limitations](#known-limitations)
- [Roadmap](#roadmap)
- [License](#license)

---

## Features

- **Account registration and login** using email and password.
- **PDF and TXT uploads** with a 50 MB per-file limit.
- **Background document processing** so uploads can be accepted before extraction and indexing finish.
- **Text extraction and cleaning** for PDF and plain-text files.
- **Sentence-aware text chunking** before retrieval.
- **Document-grounded question answering** using TF-IDF retrieval and a local Ollama Llama 3 model.
- **Document status tracking** with `processing`, `ready`, and `error` states.
- **Per-user document listing** through an authenticated API.
- **Chat history in the browser**, saved in local storage.
- **Chat export to PDF** from the chat interface.
- **Light and dark theme state** stored in browser local storage.
- **Interactive dashboard** showing document-related activity.

The current backend accepts PDF and TXT files only. Other file types advertised in some landing-page copy are not accepted by the upload endpoint.

## Technology Stack

| Area | Technologies used by the current implementation |
|---|---|
| Frontend | React 19, React Router 7, Vite 6 |
| Styling and UI | Tailwind CSS 4, Framer Motion, Lucide React |
| Frontend HTTP client | Axios |
| Backend API | FastAPI, Uvicorn |
| Backend language | Python |
| Data validation | Pydantic, email-validator |
| ORM and database | SQLAlchemy, SQLite by default |
| Authentication | JWT via `python-jose`, bcrypt password hashing |
| Document extraction | `pdfplumber` for PDF; Python file I/O for TXT |
| NLP preprocessing | spaCy (`en_core_web_sm`) |
| Retrieval | scikit-learn `TfidfVectorizer` and cosine similarity |
| Text generation | Ollama HTTP API, configured in code for `llama3` |
| PDF export | jsPDF and html2canvas |

**Not part of the active request pipeline:** Gemini, FAISS, and sentence-transformer embeddings. The repository includes some related dependencies, configuration, or generated artifacts, but the current backend chat path does not use them.

## Architecture

```mermaid
flowchart LR
    U[User] --> FE[React application]
    FE -->|Axios /api requests| V[Vite development proxy]
    V --> API[FastAPI]
    API --> AUTH[JWT authentication]
    API --> DB[(SQLite database)]
    API --> UP[Upload and document processing]
    UP --> FS[Local uploads directory]
    UP --> NLP[Text extraction, cleaning and chunking]
    NLP --> IDX[In-memory TF-IDF index]
    FE -->|Question and optional document IDs| API
    API --> RET[TF-IDF retrieval]
    IDX --> RET
    RET -->|Top relevant chunks| LLM[Ollama - Llama 3]
    LLM --> API
    API -->|Answer, key points, explanation, sources| FE
```

The database stores user and document records. The retrieval index is separate from the database and currently lives in backend process memory. **Important isolation gap:** the chat route passes requested document IDs directly to the global retrieval service, and an omitted document ID list searches every document in that process-wide index. The current retrieval layer does not enforce per-user document ownership. Do not use this implementation with mutually untrusted users or sensitive multi-user documents until document ownership is enforced inside retrieval.

## Application Workflow

```mermaid
flowchart TD
    A[Register or log in] --> B[Receive JWT tokens]
    B --> C[Open AI Chat]
    C --> D[Upload PDF or TXT]
    D --> E[Validate type and file size]
    E --> F[Save file and create document record]
    F --> G[Background processing]
    G --> H[Extract and clean text]
    H --> I[Split text into chunks]
    I --> J[Index chunks with TF-IDF]
    J --> K[Mark document ready]
    K --> L[Submit a question]
    L --> M[Retrieve up to five relevant chunks]
    M --> N[Send excerpts and question to Ollama]
    N --> O[Return generated answer and source filenames]
```

1. A user registers or logs in. Protected API routes require a bearer access token.
2. The user uploads a PDF or TXT file. The backend validates its extension and size, stores it under `backend/uploads/`, and creates a database record.
3. A FastAPI background task extracts the text, normalizes whitespace, splits it into chunks, and adds those chunks to the in-memory retrieval service.
4. The frontend checks document status periodically while processing is in progress.
5. When the user submits a question, the backend retrieves up to five relevant chunks from the selected documents, or from all indexed documents if no document IDs are supplied.
6. The retrieved excerpts and question are sent to the local Ollama endpoint. The generated answer is returned to the frontend.

## Project Structure

The following is the relevant application source structure. Generated environments, installed packages, local databases, uploaded user files, and build output are intentionally omitted.

```text
decision-lens-main/
├── backend/
│   ├── api/
│   │   ├── auth.py                 # Registration, login and token refresh
│   │   ├── chat.py                 # Authenticated question-answering endpoint
│   │   ├── documents.py            # Current user's document list
│   │   └── upload.py               # File upload and background processing
│   ├── models/
│   │   ├── user.py                 # User database model
│   │   └── document.py             # Document database model
│   ├── schemas/
│   │   ├── auth_schema.py          # Authentication schemas
│   │   └── chat_schema.py          # Chat request and response schemas
│   ├── services/
│   │   ├── auth_service.py         # Current-user JWT dependency
│   │   ├── document_processor.py   # Extraction, cleaning and chunking
│   │   ├── document_service.py     # Document processing service
│   │   ├── llm_service.py          # Ollama client and prompt construction
│   │   ├── rag_service.py          # Retrieval and generation orchestration
│   │   └── retrieval_service.py    # In-memory TF-IDF index and search
│   ├── utils/
│   │   ├── file_handler.py         # Local upload persistence
│   │   └── security.py             # Password hashing and JWT helpers
│   ├── rag/                        # Additional/legacy RAG helper modules
│   ├── uploads/                    # Uploaded files (created at runtime)
│   ├── config.py                   # Backend settings
│   ├── database.py                 # SQLAlchemy engine and sessions
│   ├── main.py                     # FastAPI application entry point
│   ├── requirements.txt            # Python dependencies
│   └── .env.example                # Backend environment template
├── src/
│   ├── components/                 # Shared UI components
│   ├── context/                    # Theme and sidebar contexts
│   ├── hooks/                      # Authentication context
│   ├── layouts/                    # Public, auth and dashboard layouts
│   ├── pages/                      # Landing, auth, dashboard and chat pages
│   ├── services/api.js             # Axios API client
│   ├── App.jsx                     # Routes and application providers
│   └── main.jsx                    # React entry point
├── .env.example                    # Root environment template
├── firebase.json                   # Firebase Hosting rewrite configuration
├── index.html
├── package.json
├── package-lock.json
└── vite.config.ts                  # Vite configuration and /api proxy
```

## Prerequisites

Install the following before running the application:

- **Python 3.10 or newer**
- **Node.js 18 or newer** and npm
- **Ollama**, with the `llama3` model downloaded
- Git, if cloning the repository

The backend uses spaCy's English small model, `en_core_web_sm`. The setup below installs it explicitly.

## Getting Started

### 1. Clone the repository

```bash
git clone <your-repository-url>
cd decision-lens-main
```

If you downloaded the ZIP archive instead, extract it and open a terminal in the `decision-lens-main` project directory.

### 2. Configure the backend

Create and activate a virtual environment from the `backend/` directory.

**Windows PowerShell**

```powershell
cd backend
py -m venv venv
.\venv\Scripts\Activate.ps1
```

**Windows Command Prompt**

```cmd
cd backend
py -m venv venv
venv\Scripts\activate
```

**macOS / Linux**

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
```

Install the backend dependencies:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

The current `requirements.txt` does not list `structlog`, although `backend/main.py` imports it. Install it explicitly in the environment:

```bash
pip install structlog
```

Install the spaCy English model:

```bash
python -m spacy download en_core_web_sm
```

Create `backend/.env` by copying `backend/.env.example`:

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
cp .env.example .env
```

The default SQLite database URL and CORS origins in the example are suitable for local development. Replace `SECRET_KEY` with a long, random value before using the application beyond local development.

> The backend creates the `uploads/` directory automatically when the FastAPI application starts. You do not need to create it manually.

### 3. Install and configure Ollama

The active generation service sends requests to:

```text
http://localhost:11434/api/generate
```

It currently uses the model name `llama3`, which is hard-coded in `backend/services/llm_service.py`.

1. Install Ollama using the instructions for your operating system at [ollama.com](https://ollama.com/).
2. Download the model:

   ```bash
   ollama pull llama3
   ```

3. Ensure the Ollama service is running. If it is not already running as a background service, start it with:

   ```bash
   ollama serve
   ```

Keep Ollama running while using document chat. The backend does not currently read `OLLAMA_URL` or `OLLAMA_MODEL` from the `.env` file; changing those template values alone will not change the endpoint or model used by the active LLM client.

### 4. Configure the frontend

Open a second terminal at the project root (the directory containing `package.json`) and install the Node dependencies:

```bash
npm install
```

The frontend uses relative `/api` requests. In development, `vite.config.ts` proxies those requests to `http://localhost:8000`, so a separate frontend API URL variable is not required.

No frontend `.env` file is required for the current API flow. Do not put backend secrets or JWT signing keys in frontend environment variables.

### 5. Start the application

Run the backend and frontend in separate terminals.

**Terminal 1 — FastAPI backend**

From the `backend/` directory with the virtual environment activated:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

The API will be available at:

- Application: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- Health check: `http://localhost:8000/health`

**Terminal 2 — React frontend**

From the project root:

```bash
npm run dev:frontend
```

Open [http://localhost:3000](http://localhost:3000).

> The `dev:backend` npm script in `package.json` points directly to a Windows virtual-environment executable path. The manual backend command above is the portable option for Windows, macOS, and Linux.

### Use the application

1. Open the frontend and choose **Sign Up**.
2. Register with an email address and password.
3. Sign in.
4. Open **AI Chat** from the dashboard.
5. Upload a PDF or TXT document (maximum 50 MB).
6. Wait for its status to become `ready`.
7. Ask a question about the uploaded material.

---

## Environment Variables

### Backend: `backend/.env`

The checked-in `backend/.env.example` contains the following variables:

| Variable | Example/default in template | Purpose and implementation notes |
|---|---|---|
| `SECRET_KEY` | `your_secret_key_here` | Used to sign and validate JWTs. Replace with a strong random secret. |
| `DATABASE_URL` | `sqlite:///./decisionlens.db` | SQLAlchemy database connection. SQLite is the configured local default. |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Comma-separated CORS origins. The Vite app in this repository runs on port `3000`. |
| `OLLAMA_URL` | `http://localhost:11434/api/generate` | Present in the template, but the active LLM client currently hard-codes its URL. |
| `OLLAMA_MODEL` | `llama3` | Present in the template, but the active LLM client currently hard-codes its model name. |

Additional settings are defined in `backend/config.py`, including `ENV`, `REDIS_URL`, `MODEL_NAME`, `RATE_LIMIT_PER_MINUTE`, `MAX_UPLOAD_SIZE_MB`, and `LOG_LEVEL`. Some are not consumed by the active application path or are not included in the example file. In particular, the LLM client does not currently read the Ollama settings from `config.py`.

### Root: `.env`

The root `.env.example` contains the same backend-oriented settings. Vite loads root environment variables, but the current frontend-to-backend flow uses the `/api` proxy and does not require a frontend API key.

**Never commit real `.env` files, API keys, passwords, signing secrets, or production database credentials.**

## Database

The backend uses SQLAlchemy with SQLite by default.

| Table | Fields represented in the model | Purpose |
|---|---|---|
| `users` | `id`, `email`, `hashed_password`, `is_active`, `refresh_token` | Stores account and authentication data. |
| `documents` | `id`, `filename`, `file_path`, `user_id`, `upload_date`, `file_type`, `status` | Stores uploaded document metadata and processing status. |

In non-production mode, `backend/main.py` calls `Base.metadata.create_all()` during startup. With the default SQLite URL, the database file is created relative to the backend working directory:

```text
backend/decisionlens.db
```

No migration framework or migration scripts are present in the inspected project.

The SQLAlchemy engine has a non-SQLite connection-pool configuration, but the repository's dependency list does not include a PostgreSQL driver. PostgreSQL deployment should therefore be treated as **not yet verified** until a compatible driver, schema migration process, and production configuration are added.

## API Reference

All application routers are mounted under `/api`. Protected endpoints require:

```http
Authorization: Bearer <access_token>
```

| Method | Endpoint | Authentication | Purpose |
|---|---|---|---|
| `POST` | `/api/auth/register` | No | Create an account using email and password. |
| `POST` | `/api/auth/login` | No | Authenticate using form-encoded `username` (email) and `password`; returns access and refresh tokens. |
| `POST` | `/api/auth/refresh` | No bearer token; refresh token in body | Exchange a valid refresh token for a new token pair. |
| `POST` | `/api/upload/` | Yes | Upload a PDF or TXT file for processing. |
| `GET` | `/api/documents/` | Yes | List the authenticated user's documents. |
| `POST` | `/api/chat/` | Yes | Ask a question using indexed document content. |
| `GET` | `/health` | No | Return API health status. |
| `GET` | `/` | No | Return a basic API welcome message. |

### Request examples

**Register**

```http
POST /api/auth/register
Content-Type: application/json
```

```json
{
  "email": "developer@example.com",
  "password": "replace-with-a-strong-password"
}
```

The registration schema accepts `email` and `password`. Although the frontend registration form displays a name field, the current API schema and user model do not persist a name.

**Login**

```http
POST /api/auth/login
Content-Type: application/x-www-form-urlencoded
```

Form fields:

```text
username=developer@example.com
password=your-password
```

**Upload a document**

```http
POST /api/upload/
Authorization: Bearer <access_token>
Content-Type: multipart/form-data
```

Form field: `file` (PDF or TXT, maximum 50 MB).

A successful upload response includes the document `id`, `filename`, and initial `status` (`processing`). Processing continues in a background task.

**List documents**

```http
GET /api/documents/
Authorization: Bearer <access_token>
```

**Ask a question**

```http
POST /api/chat/
Authorization: Bearer <access_token>
Content-Type: application/json
```

```json
{
  "query": "What are the main points in this document?",
  "document_ids": [1]
}
```

`document_ids` is optional. If omitted or empty, the backend searches all documents currently present in the process-wide in-memory retrieval index. The current chat route does not enforce ownership of requested document IDs at retrieval time; see [Authentication and Security](#authentication-and-security). The backend response schema contains:

- `summary` — generated answer
- `key_points` — generated key points, including labels added by the backend
- `explanation` — explanation/reasoning text
- `sources` — source filenames

Interactive API documentation is generated by FastAPI at `/docs` and `/redoc` while the backend is running. Those pages are the best place to inspect the exact live schemas and validation responses.

## Authentication and Security

- Passwords are hashed with bcrypt before they are stored.
- Access and refresh tokens are JWTs signed with the configured `SECRET_KEY`.
- The access-token lifetime is configured in `backend/config.py` as seven days; refresh tokens are issued for 30 days.
- Protected routes use the `get_current_user` dependency to validate the bearer token and resolve the user.
- Document listing is scoped to the authenticated user's database records.
- Uploads are restricted by extension (`.pdf` and `.txt`) and a 50 MB backend size limit.
- **Critical multi-user isolation limitation:** the retrieval index is global to the backend process. The chat endpoint does not consistently constrain retrieval to the current user's documents; a caller can potentially request another indexed document ID or search across the full in-memory index. Fix this before deploying for multiple users or processing confidential documents.
- CORS origins are read from `ALLOWED_ORIGINS`.

**Deployment caution:** This codebase should be treated as a development project until its security controls have been reviewed. Tokens are stored by the frontend in browser local storage, refresh tokens are stored in the user record, and the repository does not show a production secrets-management or token-revocation strategy beyond refresh-token matching. Use HTTPS, a strong secret, restrictive CORS settings, secure deployment configuration, and a security review before exposing it to real users. In particular, enforce `user_id` ownership in the retrieval service and validate every requested document ID against the authenticated user before searching.

## Important Implementation Details

### Retrieval is TF-IDF, not a vector database

The active `RetrievalService` uses scikit-learn's `TfidfVectorizer` with unigram/bigram features and cosine similarity. It normalizes queries with spaCy lemmas, filters low-scoring matches, removes highly overlapping chunks, and returns up to five chunks.

The index is held in a Python dictionary in process memory. It is not persisted to disk and is not restored from the database after a restart.

### Generation uses local Ollama

`backend/services/llm_service.py` sends a non-streaming HTTP request to Ollama's `/api/generate` endpoint using the `llama3` model. The prompt includes the question and retrieved excerpts. Ollama must be installed and running locally (or made reachable at the hard-coded endpoint) for generated answers to work.

### Chat history is browser-side

The chat UI stores conversation history in the browser's `localStorage` under the key `decisionlens_chat_history`. This history is not stored in the backend database and is specific to the browser profile.

### Document status and processing

New document records begin with `processing`. The background task updates the record to `ready` after successful extraction, chunking, and indexing, or `error` if processing fails. The frontend polls the document-list endpoint while an upload is processing.

## Testing and Build

No automated test suite or test directory was found in the inspected source tree. `backend/test_genai.py` is a standalone Gemini connectivity experiment; it is not a test suite for the current Ollama-based RAG pipeline.

### Frontend production build

From the project root:

```bash
npm run build
```

Preview the generated Vite build locally with:

```bash
npm run preview
```

The `lint` script currently runs TypeScript's `tsc --noEmit`; it is not an ESLint configuration or a full test command. A production build was not confirmed during this review because the ZIP's bundled `node_modules` did not contain the Linux-specific Rollup native package required by the inspection environment. Install dependencies cleanly on your own platform with `npm install` before running the build.

### Backend smoke checks

With the backend running, check:

```bash
curl http://localhost:8000/health
```

Expected response:

```json
{
  "status": "ok"
}
```

For endpoint-level checks, use the interactive Swagger UI at `http://localhost:8000/docs`.

## Deployment Notes

The repository contains a `firebase.json` file configured to serve the Vite `dist/` directory and rewrite application routes to `index.html`. This is a frontend hosting configuration only; it does not deploy or configure the FastAPI backend or the Ollama model.

A complete deployment therefore needs separately hosted backend infrastructure and an accessible Ollama service (or a deliberately implemented replacement LLM provider). Configure the frontend hosting origin in the backend's `ALLOWED_ORIGINS` setting and ensure the frontend's `/api` requests are routed to the deployed backend. The current Vite proxy is a development-server setting and is not a production API proxy.

The included `backend/docker-compose.yml` should not be treated as a ready-to-run deployment recipe: it references a backend Docker build context without a corresponding backend Dockerfile in the project, maps a container port that does not match the local FastAPI entry point, and supplies placeholder database credentials. It also does not configure the active Ollama service. A production Docker setup needs to be completed and validated before use.

No verified live application URL or deployed backend URL is included in the project files.

## Known Limitations

- **In-memory retrieval index:** restarting the backend clears the active retrieval index. Existing database records and uploaded files do not automatically rebuild it.
- **Local model dependency:** chat generation depends on Ollama being available at the endpoint hard-coded in `llm_service.py`.
- **Configuration mismatch:** `OLLAMA_URL` and `OLLAMA_MODEL` appear in the environment templates but are not read by the active LLM client.
- **Missing declared dependency:** `structlog` is imported by the backend but is absent from `requirements.txt`; install it separately or add it to the dependency file.
- **spaCy model setup:** `en_core_web_sm` is required by document processing. Install it during environment setup.
- **No automated tests:** a maintained backend and frontend test suite is not present in the inspected project.
- **No document deletion API:** the current API exposes document upload, listing, and chat routes, but no document deletion endpoint.
- **Production database setup is incomplete:** PostgreSQL support is not verified because the project does not declare a PostgreSQL driver or migrations.
- **Production deployment is incomplete:** the Docker Compose configuration is not self-contained and the Firebase configuration covers frontend hosting only.
- **No screenshots or live demo URL:** no application screenshot assets or verified public demo URL were included in the archive.

## Roadmap

Potential next steps based on the current implementation:

- Persist document chunks and rebuild the retrieval index after backend restarts.
- Make the Ollama URL and model configurable through validated application settings.
- Add the missing backend dependencies to `requirements.txt` and pin dependency versions.
- Add automated tests for authentication, uploads, document processing, retrieval, and chat.
- Add document deletion and corresponding file/index cleanup.
- Introduce database migrations and complete PostgreSQL support if required.
- Add production-ready deployment configuration for the frontend, API, database, and model service.
- Add source-level citations or chunk references to generated answers.
- Review token storage, refresh-token handling, upload validation, logging, and production security settings.

## License

No `LICENSE` file was present in the inspected project archive. Until a license is added, the repository should not be presented as having an open-source license. Add a license file and update this section when the project owner has selected the intended terms.
