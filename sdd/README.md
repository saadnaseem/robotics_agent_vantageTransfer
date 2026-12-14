# sdd/ — spec-driven development artifacts

- `product/` — the constitution: mission (why), tech-stack (how), roadmap (when), decisions (ADR log).
- `specs/NNN-slug/` — one directory per feature: requirements (what), plan (how/order), validation (done?).
- `standards/` — optional extracted conventions shared across features.

These documents are the source of truth. Code is a build artifact of them.
Change the document first, then the code. Managed with the `/SDD-agent` skill.
