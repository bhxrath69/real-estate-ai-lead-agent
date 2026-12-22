
# Real Estate AI Lead Qualification Agent

An AI-powered real estate lead qualification agent built using Python and Gemini.

## Features

- AI-powered customer conversations
- Lead qualification: budget, timeline and purpose
- SQLite-based lead management
- Site visit slot availability checking
- Site visit booking with capacity validation
- Duplicate booking prevention
- Human handoff for restricted queries
- Conversation tracing and tool-call logging
- Brochure-based RAG knowledge retrieval (under development)
- Gradio interface

## Tech Stack

- Python
- Google Gemini API
- SQLite
- Gradio
- Sentence Transformers
- PyPDF
- Faster Whisper (planned voice integration)

## Architecture

Customer
   |
   v
Gradio Interface
   |
   v
Agent Orchestrator
   |
   +---- Gemini API
   |
   +---- Tool Dispatcher
   |       |
   |       +---- Lead Lookup
   |       +---- Qualification
   |       +---- Slot Checking
   |       +---- Booking
   |       +---- Human Handoff
   |
   +---- SQLite Database
   |
   +---- Knowledge Base / RAG

## Setup

### 1. Clone the repository

git clone YOUR_REPOSITORY_URL
cd lead_agent

### 2. Create virtual environment

python -m venv .venv

### 3. Activate environment

Windows PowerShell:

.venv\Scripts\Activate.ps1

### 4. Install dependencies

pip install -r requirements.txt

### 5. Configure API key

Copy .env.example to .env and add your Gemini API key.

Note: Configure environment variables as required by config.py.

### 6. Add the brochure

Place your authorised brochure PDF in the project root as brochure.pdf.

### 7. Run offline tests

python test_offline.py

### 8. Launch the application

python ui.py

## Testing

The offline test suite currently contains 27 checks covering:

- Tool validation
- Database operations
- Booking capacity
- Duplicate booking prevention
- Agent tool dispatch
- Retrieval utilities
- Output safety guards

## Project Status

Milestone 1: Agent and tool integration completed.

Milestone 2: RAG knowledge base in progress.

Milestone 3: Evaluation and analytics planned.

Milestone 4: Voice integration planned.
