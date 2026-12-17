# Co-Creative Storytelling System

**The AI offers a hint. You write the story.**

The author submits a story opening, and the AI provides one short English hint per turn. The author can swap hints, write the continuation themselves, and select `Used`, `Adapted`, or `Not used`. Only text submitted by the author enters the story. One Streamlit page handles writing and the post-session questionnaire.

![Writing interface](docs/assets/writing.png)

## Run locally

Use Python 3.13 or newer. From the project folder on macOS or Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address=127.0.0.1
```

Choose **Offline demo (mock)** for preset hints. For live hints, copy `.env.example` to `.env` if you do not already have one. Set `GEMINI_API_KEY` and `LLM_MODEL`, then restart the app. The example uses `gemini-3.5-flash-lite`. The built-in fallback model name when `LLM_MODEL` is unset is `gemini-3.1-flash-lite`. Live errors never switch to mock.

## Run a study

Follow the [deployment and CSV guide](DEPLOY.md) for Neon PostgreSQL and Streamlit Community Cloud. Keep keys, database URLs, study responses and CSV exports out of Git.

| Mode | Storage | Writer experience |
|---|---|---|
| `COCREATIVE_MODE=demo` (default) | Local SQLite, always demo data | 3–6 rounds, settings, resume by ID and individual downloads. For local use only. |
| `COCREATIVE_MODE=study` | `DATABASE_URL` required, PostgreSQL schema `story_study` | Enter an opening and click **Start writing**. Each story gets a random code and six rounds. Keep the tab open. |

Study mode with `COCREATIVE_DEFAULT_SOURCE=mock` is a marked preview. Only live study sessions are included in [the four export queries](scripts/export_study.sql). One session represents one story. A new visit can start another story, so session counts alone do not measure unique people.

The site allows **500 live hint requests per Amsterdam calendar day** and **30 in any rolling 60 seconds**. Requests from the same story are spaced at least **2 seconds** apart. The app waits briefly if needed. Each live attempt counts, including failed attempts and automatic retries. Swaps share these limits and have no separate cap. Mock hints use no quota. All study workers share the counter in PostgreSQL. A local demo has its own counter in SQLite. See [how to check usage](DEPLOY.md#查看请求用量).

To download the full study, set `STUDY_EXPORT_DATABASE_URL` in your local `.env` and double-click [Export-Study.command](Export-Study.command) on macOS, or run `python scripts/export_study.py` with the project environment active. This reads the deployed PostgreSQL database directly. The timestamped ZIP in `exports/` includes a text report and four CSVs. Partial stories are kept. Add `--include-mock` to include test sessions.

The questionnaire has three required 1–5 ratings (inspiration, agency, ownership) and one optional comment. Old SQLite ratings keep their original names and a legacy tag. Compute final hint uptake as (used + adapted) / completed rounds by hint type. Count swaps separately. Elapsed time includes model latency and time away.

Run `python -m unittest discover -s tests` for local checks. See [DEPLOY.md](DEPLOY.md) for the PostgreSQL tests.

## Folder Structure

```text
co-creative-storytelling/
├── app.py                       # Streamlit UI and interaction flow
├── config.py                    # Defaults and environment settings
├── generation.py                # Gemini requests, mock hints, validation
├── storage.py                   # Shared story operations and local SQLite
├── postgres_storage.py          # Study connection pool and transactions
├── schema.sql                   # Four study tables and the request log
├── styles.css                   # Page colors, fonts, and layout
├── requirements.txt             # Python dependencies
├── Export-Study.command         # macOS shortcut for the research team
├── .env.example                 # Local configuration template
├── .gitignore                   # Local files excluded from Git
├── .gitattributes                # CSV whitespace rules
├── .streamlit/
│   └── config.toml              # Streamlit theme and server settings
├── docs/
│   └── assets/
│       ├── writing.png          # UI preview
│       └── writing.jpg          # Earlier validation screenshot
├── examples/
│   └── demo-mock/
│       ├── session.json         # Full demo session and hint history
│       ├── turns.csv            # One row per turn
│       └── hints.csv            # One row per hint exposure
├── scripts/
│   ├── export_study.py          # Research ZIP and story report
│   ├── export_study.sql         # Four CSV queries for the research team
│   └── make_demo_export.py      # Generate isolated mock examples
├── tests/
│   ├── test_app.py              # Streamlit interaction tests
│   ├── test_generation.py       # API protocol and hint validation tests
│   ├── test_limits.py           # Request limits, timing and retries
│   ├── test_study.py            # Direct start, isolation and PostgreSQL tests
│   └── test_storage.py          # Persistence, exports, and metrics tests
├── README.md                    # Setup and configuration
├── DEPLOY.md                    # Study setup, checks and exports
├── DEMO_GUIDE.md                # Demo walkthrough and offline fallback
└── VALIDATION.md                # Verification results and known limits
```
