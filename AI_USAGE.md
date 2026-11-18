# AI assistance record — draft for later Word disclosure

Tool: Hermes Agent; session model reported as gpt-6.1-sol (OpenAI Codex provider).

## Assistance already provided
- Explained the brief and lecture/notebook material; proposed role split, assets,
  evaluation periods, architecture and interfaces. These remain recommendations,
  not lecturer instructions or empirical findings.
- Created the private GitHub repository and initial documentation scaffold.
- Removed the initial README/interface document and later the optional folders
  at the user's request. Earlier versions remain in Git history.
- Inspected supplied notebooks and finance scripts; ran notebook core cells.
- Created this minimal startup UI, proposed settings, unimplemented function
  contracts, offline scaffold tests and setup notes.

## Verification responsibility
The assistant will run scaffold tests before publishing this revision; retain
actual terminal results. Team members have not yet independently reviewed or
validated the implementation or financial methods. Do not declare otherwise.
The original scaffold had no market download, optimizer or backtest.
Part A was subsequently implemented as described below; the optimizer is still pending.

## Part A implementation
- User requested direct implementation after guided local exercises. NAS was
  unavailable; user authorized a local scratch clone and separate feature branch.
- AI authored data validation/download, estimation-only EDA, close-to-close
  backtesting, offline tests, a real-data demonstration runner and documentation.
- Normal and malformed data, costs, timing, weights, metrics and period separation
  were exercised with synthetic fixtures. A real Yahoo Finance download and
  equal-weight pipeline run succeeded. This does not establish MPT performance.
- Assets, split dates, USD currency assumption, annualization and hypothetical
  execution costs need human review. Team approval and independent review remain pending.
- The student must review, understand, adapt and disclose accepted code assistance.

## File consolidation
- At the user's request, merged EDA into data.py and all five Part A test
  modules into test_part_a.py. Removed the superseded modules after testing.
- Preserved load_prices and run_backtest interfaces and retained the standalone
  runner until frontend integration. Full suite still passes all 116 cases.
- Re-ran the real-data pipeline successfully after consolidation.

## Continue this record
For each subsequent use, record tool/model, purpose, affected files, accepted or
rejected output, human changes and actual tests. Use the lecturer's required
format in the final Word report. This file is not a claim of independent student
authorship or of approval beyond the user's statement that AI is allowed.
