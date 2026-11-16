# COM3115 Robo-Advisor

Three-person educational portfolio-optimization project. **Planning scaffold only: no functioning advisor or completed financial analysis yet.**

## Team
- **A — Jacky:** market data acquisition/cleaning, EDA, portfolio backtesting and benchmark comparison.
- **B — teammate TBD:** questionnaire scoring, MPT optimization, constraints and algorithm tests.
- **C — teammate TBD:** user interface, orchestration and integration tests.
- Shared: regulatory research, report, presentation, review and demonstration.

## Proposed stack (pending team agreement)
Python, pandas, SciPy and Streamlit. Confirm whether the lecturer requires a separate trained ML component; MPT is not itself ML.

## Structure
- `modules/`: reusable Python functions; ownership and proposed interfaces in `docs/interfaces.md`.
- `tests/`: offline unit and integration tests to be written with implementations.
- `notebooks/`: experiments only; move reusable logic into modules.
- `data/`: local downloads only, excluded from Git except its README.
- `docs/`: team agreement, Part A checklist and research/report material.

## Get started
1. Accept the repository invitation, then clone this private repository.
2. Read `docs/team-agreement.md` and agree on scope and interfaces before implementation.
3. Use Python 3.11 or 3.12; create an environment with `python -m venv .venv`.
4. Activate it (macOS/Linux: `source .venv/bin/activate`; Windows PowerShell: `.venv\Scripts\Activate.ps1`).
5. Dependencies are not locked yet. Agree on and test package versions before adding `requirements.txt`.
6. There is no application launch command yet: `app.py` will be implemented by C.

## Collaboration
Start from updated `main`, create a short-lived feature branch, commit only your changes, push and open a pull request. Another member reviews; integrate frequently. Do not change public function signatures without team agreement. Branch protections are not configured yet.

Suggested feature branches: `feature/data-loader`, `feature/optimizer`, `feature/dashboard`.

Do not commit API keys, `.env`, virtual environments, downloaded market datasets, lecturer PDFs, prior coursework or personal documents. Attribute any authorized adapted code. Do not relicense third-party material.

## Completion gates
- Confirmed assets, provider, currency, price adjustment and train/test dates.
- Core modules tested offline; provider errors handled explicitly.
- End-to-end integration with real computations, no disguised demo outputs.
- No look-ahead leakage; explicit execution, rebalancing and cost assumptions.
- Benchmark comparison, regulatory discussion, reproducible setup and demo.

Educational prototype only; not investment advice and not approved for real-money trading.
