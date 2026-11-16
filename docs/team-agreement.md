# Decisions before implementation

- [ ] Identify B/C owners and weekly availability.
- [ ] Confirm deadline, deliverable format, code/AI reuse rules and lecturer access.
- [ ] Ask lecturer whether MPT + EDA + out-of-sample evaluation fulfills MILO (d), or additional trained ML is mandatory.
- [ ] Agree MVP and explicitly excluded features (proposed: no real-money execution, leverage or news prediction).
- [ ] Select assets, provider, currency, common history, adjustments and missing-data policy.
- [ ] Define questionnaire, score, objective, constraints and feasible risk settings.
- [ ] Define estimation/test boundary, execution timing, costs, benchmark and rebalancing.
- [ ] Agree Python/package versions and interface schemas; test all machines.
- [ ] Assign integration coordinator and reviewer; set first integration and final-test dates.
- [ ] Share regulatory research, report and presentation ownership.

Repository is private by default. Invite teammates explicitly; give the lecturer access if needed. Do not make coursework public without team agreement.

First milestone: a clearly labeled offline test fixture passes through agreed module contracts into a simple UI; replace fixtures with real acquisition and actual optimization before claiming a functioning advisor.
