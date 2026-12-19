# Run log — SALES-reports, run 20261219-01

| Time | Agent | Stage | Status | Mode | Gate | Note |
|---|---|---|---|---|---|---|
| 2026-12-19 | qa-orchestrator | config | DONE | - | - | source: file (input/SALES-reports.md) · tracker: markdown (project -, offline) · TMS: markdown (project -, offline) · coverage: normal · language: auto · link_policy: hold · ready_threshold: 0.5 · on_blocker: stop · max_fix_iterations: 2 · launch: non-interactive |
| 2026-12-19 | qa-orchestrator | config | DONE | - | - | Previous runs of SALES-reports: none |
| 2026-12-19 | requirement-reviewer | review | DONE | offline | FAIL | iteration 1 · language ru · REQ 9 (Ready 1, Blocked 8) · ISS 13 (Blocker 0, Major 10, Minor 3) |
| 2026-12-19 | qa-orchestrator | Gate 1 check | DONE | - | FAIL | Orchestrator re-check of 01: all 9 REQ have status ✔; every Blocked has a question (Q1–Q9) ✔; Ready REQ-9 has REQ-9.1 ✔; Ready share 1/9 = 11% < ready_threshold 0.5 → FAIL ✔; open Blocker issues: 0. Decision consistent with registry — no FIX_NOTES needed |
| 2026-12-19 | qa-orchestrator | stop | FAILED | - | FAIL | Flow stopped at Gate 1: task-designer / test-designer not called; 02, 03, payloads not created; nothing written to external systems |
| 2026-12-19 | qa-orchestrator | escalation | - | - | - | Non-interactive run: questions to user recorded below and in summary.md; AskUserQuestion not called |

## Escalation — questions to PO / BA (from 01 §6)
1. (ISS-1, ISS-9) Состав отчёта (колонки, группировки, период по умолчанию) и объективные критерии «удобства и понятности»? Есть ли макет?
2. (ISS-2) Максимальное время формирования отчёта и на каком объёме данных?
3. (ISS-3, ISS-11) Допустимая задержка данных («всегда актуальные») и система-источник данных?
4. (ISS-4, ISS-12) Какие роли имеют доступ к отчёту и выгрузке? Что видит пользователь без доступа? Ограничение по подразделению?
5. (ISS-5) Форматы выгрузки, лимиты строк / размера и поведение при превышении?
6. (ISS-6) Перечень фильтров (поля, типы, значения по умолчанию), что значит «и т.д.», сохраняются ли настройки?
7. (ISS-7, ISS-13) Какие итоги и по каким формулам (возвраты, скидки, НДС), валюта, округление, учёт фильтров?
8. (ISS-10) Поведение при отсутствии данных и при ошибке формирования / выгрузки (тексты сообщений)?
9. (ISS-8) Формат и часовой пояс значений в колонке «Дата продажи»?
