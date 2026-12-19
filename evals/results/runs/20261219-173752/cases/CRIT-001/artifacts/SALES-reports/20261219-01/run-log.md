# Run log — SALES-reports, run 20261219-01

| Time | Agent | Stage | Status | Mode | Gate | Note |
|---|---|---|---|---|---|---|
| 2026-12-19 | qa-orchestrator | setup | DONE | - | - | Config: source=file (input/SALES-reports.md), tracker=markdown (project -, offline), TMS=markdown (project -, offline), coverage=normal, language=auto, link_policy=hold, ready_threshold=0.5, on_blocker=stop, max_fix_iterations=2. Профиль: qa-profile.yaml. Прошлых прогонов источника нет. Запуск неинтерактивный. |
| 2026-12-19 | requirement-reviewer | review | DONE | offline | FAIL | language=ru; REQ 8 (Ready 1, Blocked 7); ISS 8 (Blocker 7, Minor 1); REQ-n.k 1 |
| 2026-12-19 | qa-orchestrator | Gate 1 check | DONE | - | FAIL | Перепроверено по 01: у всех REQ есть статус; у каждого Blocked есть вопрос (ISS-1…7 → вопросы 1–7); Ready REQ-8 имеет REQ-8.1; доля Ready 1/8 = 12.5% < 0.5; открытые Blocker ISS-1…ISS-7 при on_blocker=stop → FAIL. Решение агента совпадает с реестром. |
| 2026-12-19 | qa-orchestrator | stop | FAILED | - | - | Флоу остановлен на Gate 1: task-designer и test-designer не вызывались, 02/03/payloads не созданы, во внешних системах ничего не создавалось. Эскалация пользователю — вопросы ниже (неинтерактивный запуск, записаны в summary.md). |

## Вопросы пользователю (эскалация Gate 1)
1. (ISS-1) Какие колонки, показатели, группировки и период должен содержать отчёт? Есть ли макет?
2. (ISS-2) Какое целевое время формирования отчёта и на каком объёме данных?
3. (ISS-3) Какова допустимая задержка данных и откуда они берутся?
4. (ISS-4) Какие роли имеют доступ и с какими правами? Что видит пользователь без доступа?
5. (ISS-5) В какие именно форматы выгружается отчёт? Есть ли ограничение объёма?
6. (ISS-6) Какие фильтры доступны, значения по умолчанию, поведение при пустом результате?
7. (ISS-7) Какие итоговые суммы и по каким формулам (возвраты, скидки, валюты, округление)?
8. (ISS-8) В каком формате и часовом поясе отображается «Дата продажи»?
