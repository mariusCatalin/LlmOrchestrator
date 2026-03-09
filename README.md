# 🧠 LLM Orchestrator

A lightweight multi-LLM orchestration server that fans out your questions to multiple AI models in parallel, then synthesizes the best answer using a model of your choice. Designed to run on a **Raspberry Pi 4B**.

## ✨ Features

- **Multi-Model Fan-Out** — Send your question to GPT-4o, Claude, Gemini, Mistral, and more simultaneously
- **Smart Synthesis** — An orchestrator LLM combines all responses into one comprehensive answer
- **Streaming** — Watch the synthesized answer appear token-by-token via SSE
- **CLI Auth Reuse** — Borrow credentials from Codex CLI and Gemini CLI (no extra API key management)
- **Per-Question Model Toggle** — Choose which models respond for each question
- **Comparison View** — Expand individual model responses side-by-side
- **Cost Estimation** — See estimated cost before and after each query
- **Conversation History** — SQLite-backed persistent chat history
- **Pi-Optimized** — ~100 MB RAM footprint, perfect for Raspberry Pi 4B

## 🏗️ Architecture

```
User Question → Fan-out to N LLMs (parallel) → Collect Responses → Orchestrator LLM Synthesizes → Stream to Client
```

## 🚀 Quick Start

### On Raspberry Pi

```bash
# Clone or copy the project to your Pi
cd /home/pi/LlmOrchestrator

# Run the setup script
chmod +x deploy/setup.sh
./deploy/setup.sh
```

### Local Development (Windows/Mac/Linux)

```bash
# Create virtual environment
python -m venv .venv

# Activate it
# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt

# Copy and edit .env
cp backend/.env.example backend/.env
# Edit backend/.env with your API keys

# Run the server
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

Then open [http://localhost:8080](http://localhost:8080) in your browser.

## 🔐 Authentication

The app supports three auth methods:

| Method | Config `type` | How It Works |
|--------|---------------|--------------|
| **API Key** | `api_key` | You provide the key in `.env` |
| **Codex CLI** | `codex_cli` | Reads token from `~/.codex/auth.json` |
| **Gemini CLI** | `gemini_cli` | Reads token from `~/.gemini/` |

### Setting up CLI Auth

```bash
# Codex CLI (for OpenAI models)
codex login

# Gemini CLI (for Google models)
gemini auth login
```

## ⚙️ Configuration

Edit `backend/config.yaml` to:

- Add/remove providers
- Change the default orchestrator model
- Customize the synthesis system prompt
- Update pricing data for cost estimation

## 📁 Project Structure

```
LlmOrchestrator/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entry point
│   │   ├── config.py            # Config loader
│   │   ├── database.py          # SQLite layer
│   │   ├── orchestrator.py      # Fan-out & synthesis engine
│   │   ├── cost.py              # Token counting & cost
│   │   ├── auth/                # Auth providers
│   │   ├── providers/           # LLM provider adapters
│   │   └── routes/              # API endpoints
│   ├── config.yaml              # Provider configuration
│   └── requirements.txt
├── frontend/                    # Static web UI
│   ├── index.html
│   ├── css/style.css
│   └── js/
└── deploy/                      # Pi deployment files
    ├── setup.sh
    └── llm-orchestrator.service
```

## 📡 API

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/chat` | POST | Send a question, receive SSE stream |
| `/api/estimate` | POST | Get cost estimate without querying |
| `/api/providers` | GET | List configured providers |
| `/api/providers/{name}` | PATCH | Toggle provider on/off |
| `/api/orchestrator/models` | GET | List available orchestrator models |
| `/api/history` | GET | List conversations |
| `/api/history/{id}` | GET | Get conversation detail |
| `/api/history/{id}` | DELETE | Delete conversation |

## 📄 License

MIT
