# Project guidance

DeuxMots is a simple English–French flashcard application. Keep the product small, fast, accessible, and easy to maintain.

- Consult `README.md` and `docs/application-design.md` before making product or architecture changes.
- Prefer a static, client-side application with no accounts, backend, database, or persistent learning state for the initial release.
- Keep vocabulary and application code portable across static hosting providers; do not introduce vendor-specific dependencies without a clear need.
- Treat vocabulary sources and translations as data that require license verification, attribution, and quality checks. Do not claim unverified word rankings or translation accuracy.
- Keep the interface responsive and keyboard accessible. Test relevant interactions on small screens.
- Document meaningful changes to scope, setup, and deployment. Avoid adding dependencies or infrastructure without a clear benefit.
