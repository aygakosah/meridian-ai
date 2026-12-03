# Changelog

All notable changes, one entry per weekly tag. Format: [Keep a Changelog](https://keepachangelog.com/).

## [0.1.0] - 2026-12-03 (Week 1)
### Added
- Discovery note (`docs/field/discovery-01.md`) and use-case scoring matrix (`docs/product/use-case-scoring.md`).
- Knowledge assistant system prompt v1 and golden set v0 (8/9; ka-008 known limitation, fix in Week 9).
- `services/knowledge`: FastAPI `/health` + `/ask`, keyless Foundry access via Entra ID, per-call token/cost/latency log.
- Dockerfile, CI (gitleaks, ruff, mypy, pytest, docker build), pre-commit hooks.
