# Interview AI (POC)

A text-only AI interview for open roles at ACSE Solutions LLC:

- Oracle OTM/GTM & Descartes OnDemand Consultant (USA, Mexico / South America, India)
- Oracle Order Management Consultant (Pune, India, 4+ years)

A candidate picks a role, pastes their CV, takes the interview, and sees their evaluation as soon as it ends.

## Run

In a container (needs Docker Desktop running):

```
start_container.bat          :: builds the image, runs it on http://localhost:8010 and opens the browser
start_container.bat 9000     :: same, on another port
```

The container reads `.env` at start-up (nothing secret goes into the image), and keeps the database in `.\data` on the host. Running the script again rebuilds the image and replaces the container. Your data stays.

Without Docker:

```
pip install -r requirements.txt
python -m uvicorn backend.main:app --port 8010
```

The attempts dashboard is at `/#dashboard`. It lists every interview with its overall score, CV grade and level fit. **View** opens an attempt's evaluation and transcript, **Delete** removes one attempt, and **Reset simulation** deletes them all.

## Simulated interviews

`scripts/simulate.py` runs complete interviews against the running app. Gemini 2.5 Flash plays the candidate as well as the interviewer. Each persona has its own synthetic CV and answering style: `bad` (vague, bluffs, wrong facts), `avg` (solid OTM functional work, honest gaps) and `good` (deep OTM/GTM, Descartes and Piyovi experience) apply for the OTM/GTM & Descartes role. `om` (competent mid-level O2C consultant) applies for the Oracle Order Management role.

```
python scripts/simulate.py --base http://localhost:8010            # all four, in parallel
python scripts/simulate.py good --base http://localhost:8010       # one persona
python scripts/simulate.py --reset --base http://localhost:8010    # wipe stored attempts first
```

OCI credentials and the model come from `.env` in this folder (`CHAT_MODEL_ID=google.gemini-2.5-flash`; change it to `google.gemini-2.5-pro` to try Pro, then rerun `start_container.bat`).

## Adding a role

1. Write its prompt in `prompts/`. Copying an existing one is easiest: keep the closing line, the SCORING JSON format and the three placeholders, because the app depends on them.
2. Add an entry to `ROLES` in `backend/roles.py`. The setup form picks it up from there.

## How it works

- `prompts/`: one interviewer prompt per role. `{experience_level}`, `{work_location}` and `{cv_text}` are filled in when a session starts.
- `backend/roles.py`: the roles on offer, each with its title, prompt file, experience levels and locations.
- `backend/`: FastAPI app. `interview.py` runs the turns. When the model says "Interview has ended", it pulls out the SCORING JSON. If that JSON doesn't parse, it asks the model once more for the JSON alone.
- `frontend/`: static HTML/CSS/JS with four screens: setup, chat, evaluation and the attempts dashboard.
- `data/interview.db`: SQLite database.
  - `sessions`: candidate details, the role applied for and the exact system prompt used.
  - `messages`: every turn in order. `raw_content` holds the model's unedited output, and hidden turns have `visible = 0`.
  - `evaluations`: the parsed SCORING JSON and the raw model output.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/sessions` | Start: `{name, role, level, location, cv}` returns the first question |
| POST | `/api/sessions/{id}/messages` | Send an answer: `{text}` |
| POST | `/api/sessions/{id}/end` | End early and get scored |
| GET | `/api/sessions` | All attempts with summary scores (dashboard) |
| DELETE | `/api/sessions/{id}` | Delete one attempt (session, transcript, scores) |
| DELETE | `/api/sessions` | Reset: delete every attempt |
| GET | `/api/sessions/{id}` | Status |
| GET | `/api/sessions/{id}/evaluation` | Scores plus averages per category |
| GET | `/api/sessions/{id}/transcript` | Visible transcript |
