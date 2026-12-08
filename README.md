# Co-Creative Storytelling System

A locally run interactive story-writing prototype: **The AI offers a hint. You write the story.**

The author submits a story opening, and the AI provides one short English hint per turn. The author can swap hints, write the continuation themselves, and select `Used`, `Adapted`, or `Not used`. Only text submitted by the author enters the story. Built with Python, Streamlit, and SQLite, with an English user interface.

![Writing interface](docs/assets/writing.png)

## Scope and Materials

- The project pitch establishes the core interaction direction: AI offers fragments, human writes, along with `use` / `adapt` / `skip` / `swap` actions.
- Course assignment guidelines are used to understand the research context and final paper requirements, rather than serving as instructions to complete the paper, formal user study, or all course deliverables in this iteration.
- The current task is to inspect the existing project and develop the Wednesday P0 demo according to `CoCreative_Demo_Codex_Requirements.txt`. Upon initial inspection, the working directory was empty with no existing application, README, AGENTS.md, or Git modifications to reuse; no teammate files were overwritten.
- Research metrics follow the updated specifications: `final_hint_uptake_rate` and `turn_elapsed_seconds`. Early terminology from the pitch (such as acceptance/rejection or engagement time) is not used directly as research conclusions.

The current implementation includes single-page writing, three hint categories, hint swapping and final usage labeling, persistent storage, session recovery, JSON/CSV exports, and basic metrics. Per the latest requirements, live generation defaults to the Gemini API using `gemini-3.5-flash-lite`; new sessions default to live mode while retaining an explicitly labeled mock demo mode. P1 post-task questionnaires and the collapsible hint history panel are not yet implemented.

## Folder Structure

```text
co-creative-storytelling/
├── app.py                       # Streamlit UI and interaction flow
├── config.py                    # Defaults and environment settings
├── generation.py                # Gemini requests, mock hints, validation
├── storage.py                   # SQLite, session recovery, exports, metrics
├── styles.css                   # Page colors, fonts, and layout
├── requirements.txt             # Python dependencies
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
│   └── make_demo_export.py      # Generate isolated mock examples
├── tests/
│   ├── test_app.py              # Streamlit interaction tests
│   ├── test_generation.py       # API protocol and hint validation tests
│   └── test_storage.py          # Persistence, exports, and metrics tests
├── README.md                    # Setup and configuration
├── DEMO_GUIDE.md                # Demo walkthrough and offline fallback
└── VALIDATION.md                # Verification results and known limits
