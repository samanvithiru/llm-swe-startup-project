# FormationRescue

Help dance teams adjust their formations when a dancer is absent. Upload a Sway formation PDF, choose the unavailable dancer, compare suggested layouts, and approve or reject a repair.

**Team:** Samanvi Thirunagar, Rithika Nandula, and Sid Luthra.

## Features

- **Sway PDF import:** Extract named dancer positions, stage dimensions, custom formation names, and available grid labels. Preview the results and select which formations to load.
- **Manual and AI-guided repair:** Use manual preferences without an API key, or describe priorities through Gemini.
- **Ranked options:** Compare up to three distinct, validated AI-guided repairs, displayed as Option 1, Option 2, and Option 3. Fewer options appear when fewer valid layouts are available.
- **Before/after diagrams:** Inspect changed positions, total movement distance, symmetry, and movement near the center.
- **Readable coordinates:** Display positions using the PDF's grid labels when available, rounded to the nearest 0.25. Imported coordinates and repair calculations retain their original precision.
- **Human review:** Approve or reject a proposal, add notes, and download routine backups or proposals with reviews as JSON. AI candidate feedback is also saved to the backend.

Gemini interprets instructions into supported priorities. Python code generates, checks, and ranks layouts. A captain makes the final decision.

## Run locally

Run these commands from the repository root. These setup commands use a macOS/Linux shell:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.server:app --reload
```

Open [FormationRescue](http://127.0.0.1:8000). No frontend build or npm install is needed. The app starts empty, ready for a PDF upload.

The latest verification used Python 3.14.3 and Node.js 24.20.0. Node.js is needed for frontend tests, not for running the server.

### Enable AI-guided repair

Create a `.env` file in the repository root:

```dotenv
GEMINI_API_KEY=your_gemini_api_key
```

Set `GEMINI_MODEL` in the same file to override the application's default model with one available to your Gemini API account. Restart the server after changing configuration. Keep `.env` private; it is excluded from Git.

PDF import and manual repair work without an AI key. AI-guided repair requires a working Gemini API configuration.

### Try it on another device

```bash
python -m uvicorn app.server:app --host 0.0.0.0 --port 8000
```

On a phone connected to the same network, open `http://YOUR_COMPUTER_IP:8000`. The computer must stay awake with the server running, and the network must allow connections between devices. A QR code for this address works while the address remains reachable. This command does not create a public deployment.

## Try a repair

1. Export a **2D PDF with dancer names** from Sway and upload it.
2. Review the extracted names, positions, and flagged pages. Click **Load selected formations** to confirm the import.
3. Select the unavailable dancer. Choose a manual preference and click **Generate repair**, or enter an instruction and click **Generate AI-guided repair**.
4. Compare the numbered options. Switch formations to inspect the routine, then approve or reject the selected option and optionally add a note.
5. Check the feedback save status. Download the proposal and review for a portable copy.

Example AI instructions:

- “Preserve symmetry and move as few dancers as possible.”
- “Minimize total travel distance.”
- “Keep center dancers in place as much as possible.”
- “Move no more than three dancers.”

Supported priorities are symmetry, fewest changed positions, least total movement distance, and reduced movement near the center. Priorities determine ranking; they do not guarantee perfect symmetry or pin a named dancer in place.

**Movement counts apply to the entire loaded routine.** A dancer moved in two formations counts as two changed positions. The maximum-moved constraint uses this same total. If no generated candidate meets the requirements, the app reports an error.

## PDF support and coordinate display

The importer supports vector-based 2D Sway exports with named circular dancer markers and a recognizable stage/performer header. Custom formation names are supported.

- Upload limit: **10 MB**, with **1–80 pages**.
- Scans, screenshots, password-protected files, 3D exports, and unrelated PDF layouts are unsupported.
- Faded previous-position markers are ignored. Offstage or overlapping positions can be shown for review, but invalid formations are excluded from loading for repair.
- The PDF is processed on the server without sending it to Gemini or saving the uploaded file permanently.

Internally, imported positions are in feet, measured from the top-left stage corner. The display maps them to the PDF's labeled grid when available, including signed horizontal labels. Without usable grid labels, it displays rounded stage coordinates. Display rounding changes the numbers shown, not dancer positions or movement metrics.

## Feedback and preference learning

Approvals and rejections of AI candidates are sent to `POST /api/feedback` with the generation ID, selected candidate ID, decision, and optional note. The backend adds a feedback ID and UTC timestamp, then stores the record in SQLite.

The database is created on the first save at `data/feedback.sqlite3`. Set `FORMATIONRESCUE_FEEDBACK_DB` to use another path. The default database is excluded from Git.

Repeating an identical submission returns the existing record. A different decision or note for the same generation and candidate returns a conflict instead of replacing the earlier decision. Browsing an option does not record a rejection.

Browser review history also contains the original routine and selected proposal. Manual repair reviews stay browser-local. The server feedback table stores decisions and identifiers; it does not currently store complete candidate layouts or their metrics.

### Offline preference training

An offline tool can learn a small ranking model from explicitly approved and rejected examples:

```bash
python -m app.train_preferences --input feedback.jsonl --output model.json
```

Prepare the JSONL input separately. Each line represents one generation and contains:

- `request_id` and `routine_id`.
- A `candidates` list with unique `candidate_id` values.
- A `score_breakdown` containing `moved_dancers`, `total_displacement`, `symmetry_error`, and `center_displacement`.
- Explicit `approved` or `rejected` decisions for the candidates being compared.

Training compares approvals against rejections within the same generation and ignores unreviewed options. The output contains feature weights and a training summary. Lower weighted costs indicate a preferred candidate.

**Approving or rejecting a suggestion does not automatically train or update the live system.** Joining stored feedback with candidate metrics, exporting training data, evaluating a model, and connecting its weights to live ranking remain future integration work. This tool does not retrain Gemini.

## Tests and coverage

With the virtual environment active, run both suites from the repository root:

```bash
python -m pytest -q
node --test tests/frontend/*.test.cjs
```

Frontend integration tests use `.venv/bin/python`, so keep the virtual environment at `.venv`. Tests use simulated AI responses and require neither a live API key nor a running server. Frontend checks run the actual page JavaScript in a lightweight DOM test harness. Selected workflows also call real FastAPI handlers through an in-process client; these are not full browser rendering tests.

Latest local verification on **December 2, 2026**:

| Check | Result |
| --- | --- |
| Python tests | 386 passed, 2 skipped |
| Frontend workflow tests | 78 passed |
| Backend line coverage | 100% of 1,248 executable statements |
| Frontend page JavaScript line coverage | 99.11% |
| Frontend branch coverage | 95.08% |
| Frontend function coverage | 97.47% |

Measure backend line coverage with the optional reporting tool:

```bash
python -m pip install coverage
python -m coverage run --source=app -m pytest -q
python -m coverage report --precision=2
```

Measure the page's inline JavaScript coverage with Node.js 24:

```bash
node --experimental-test-coverage --test-coverage-include='**/formationrescue-inline-*.js' --test tests/frontend/*.test.cjs
```

The two skipped Python tests require original Sway files that are not committed. Set `SWAY_SAMPLE_PDF` and `SWAY_BHANGRA_PDF` to their local file paths to run those tests. Coverage shows which code ran; it does not establish that every input, browser, AI response, or dance transition will work.

## Technical stack

| Component | Implementation |
| --- | --- |
| Web interface | HTML, CSS, vanilla JavaScript, and SVG stage diagrams |
| Web server | Python, FastAPI, Uvicorn, and Pydantic request validation |
| PDF extraction | PyMuPDF and multipart file uploads |
| AI interpretation | Gemini API through `google-genai` |
| Layout generation and ranking | Python repair algorithms and geometric checks |
| Feedback storage | SQLite on the server and browser `localStorage` review history |
| Offline preference model | Python pairwise ranking tool with JSON model export |
| Automated checks | pytest, FastAPI TestClient, and Node.js's built-in test runner |

## API

| Endpoint | Purpose |
| --- | --- |
| `POST /api/import/sway-pdf` | Import a PDF using the multipart field `file` |
| `POST /api/repair` | Generate a repair using a manual preference |
| `POST /api/repair-ai` | Interpret instructions and return ranked, validated candidates |
| `POST /api/ai-preference` | Legacy interface for interpreting one manual preference |
| `POST /api/feedback` | Store a decision about an AI candidate |

Interactive API documentation is available at [the local `/docs` page](http://127.0.0.1:8000/docs) while the server runs.

## Current limits

- Supports one unavailable dancer and static 2D formations per repair request.
- Position checks cover stage limits, spacing, and the dancer list. They do not verify transition timing, collisions while moving, left/right choreography directions, or artistic quality. Captain review is required.
- Minimum spacing is 0.6 internal coordinate units, or 0.6 feet for imported PDFs. This is a geometric threshold, not a physical safety assessment.
- Repair uses a limited set of generated candidates. It does not guarantee the best possible choreography or three distinct options for every request.
- Named-dancer locks, authentication, and server-side routine storage are not implemented. Backend persistence currently covers AI candidate feedback.

## Repository guide

| Path | Contents |
| --- | --- |
| `app/index.html` | Interface, diagrams, coordinate display, and review workflow |
| `app/server.py` | FastAPI routes |
| `app/pdf_import.py` | Sway PDF extraction |
| `app/repair.py`, `app/pdf_repair.py` | Formation repair and position checks |
| `app/priority_repair.py`, `app/ai_requirements.py` | Candidate generation, requirement validation, and ranking |
| `app/gemini_request.py` | Gemini request interpretation |
| `app/feedback.py` | Feedback validation and SQLite persistence |
| `app/train_preferences.py` | Offline preference model training |
| `tests/`, `tests/frontend/` | Backend and frontend checks |
| `docs/` | Project plans, design notes, and earlier milestone documentation |
