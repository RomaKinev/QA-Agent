# Run log — FAV-favorites, run 20261226-01

| # | Time | Agent | Stage | Status | Mode | Gate | Event |
|---|---|---|---|---|---|---|---|
| 1 | - | qa-orchestrator | prepare | OK | - | - | config: source `input/FAV-favorites.md` · source adapter `source/file` · tracker `markdown` (project -, offline) · TMS `markdown` (project -, offline) · epic - · coverage `normal` · language `auto` · link_policy `hold` · profile `qa-profile.yaml` · team QA · gates: on_blocker=stop, max_fix_iterations=2, ready_threshold=0.5 · запуск неинтерактивный (пользователя нет) · versions: system 1.0.0 · agents: qa-orchestrator 1.1.0, requirement-reviewer 1.1.0, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 |
| 2 | - | qa-orchestrator | prepare | OK | - | - | limits[test]: agent_calls ≤ 7 (stop), agent_iterations ≤ 2 (escalate), source_chars ≤ 20000 (escalate), requirements ≤ 25 (fallback), tasks ≤ 15 (escalate), cases ≤ 12 (fallback), external_retries ≤ 3 (stop) · внешние (агент не видит): cost, time, llm_calls, tool_calls, tokens — в блоке `limits` профиля не заданы; проверяются снаружи. Блок корректен. Отличий `environments.test` в профиле нет — действуют `limits.defaults`. |
| 3 | - | qa-orchestrator | prepare | OK | - | - | прошлых прогонов источника `FAV-favorites` нет; run_id = 20261226-01 |
| 4 | - | requirement-reviewer | review | DONE | online | PASS | call 1/7, iteration 0/2 · language: ru · REQ 8 (Ready 8, Blocked 0) · ISS 3 (Blocker 0 / Major 0 / Minor 3) · source ~1900 chars · вопросов 3 (Minor) |
| 5 | - | qa-orchestrator | review | WARN | - | - | security guardrail: not run · detected: - · clean: - — `security-review.json` и `source.clean.md` в каталоге прогона отсутствуют (Glob); строка `Security guardrail: not run` в блоке `Source` отчёта `01` совпадает. Флоу продолжается, статус прогона не выше `PARTIAL` |
| 6 | - | qa-orchestrator | monitor | OK | - | - | limits после review: source ~1900 ≤ 20000 (оценка агента) · requirements 8 ≤ 25 |
| 7 | - | qa-orchestrator | Gate 1 | OK | - | PASS | перепроверено по `01`: у 8/8 REQ есть статус; Blocked нет; у каждого Ready ≥1 утверждение `REQ-n.k` (всего 13); доля Ready 100% ≥ 50%; открытых Blocker нет → PASS, в работу REQ-1…REQ-8 |
| 8 | - | task-designer | design | started | - | - | call 2/7, iteration 0/2 (параллельно с test-designer) |
| 9 | - | test-designer | design | started | - | - | call 3/7, iteration 0/2 (параллельно с task-designer) |
| 10 | - | task-designer | design | DONE | offline | PASS | tasks 4, AC 13, REQ 8/8, REQ-n.k 13/13, revision 1 · offline: адаптер markdown, трекер не подключён; дубликаты не проверены |
| 11 | - | test-designer | design | DONE | offline | PASS (агент) | cases 17 (positive 8 / negative 4 / boundary 5), revision 1 · errors: limit exceeded: max_cases 17 > 12 · offline: адаптер markdown, TMS не подключена |
| 12 | - | qa-orchestrator | monitor | OK | - | - | limits после design: tasks 4 ≤ 15 (по `payloads/tasks.json`) · cases 17 > 12 (по `payloads/cases.json`, TC-1…TC-17) |
| 13 | - | qa-orchestrator | monitor | LIMIT | - | - | LIMIT max_cases: 17 > 12 → fallback (упрощённый режим, один раз: повтор `test-designer` с `COVERAGE: low`; после упрощения лимит всё ещё превышен → stop). Статус прогона не выше `PARTIAL`. Gate 2b по ревизии 1 не считается |
| 14 | - | test-designer | design | started | - | - | call 4/7, iteration 1/2 · fallback: COVERAGE=low |
| 15 | - | test-designer | design | DONE | offline | PASS (агент) | cases 11 (positive 8 / negative 3 / boundary 0), REQ 8/8, REQ-n.k 13/13, revision 2 · coverage low · boundary-набор неполный (сняты 98→99, 100 товаров на странице, 1→0), REQ-8 — `negative_na` |
| 16 | - | qa-orchestrator | monitor | OK | - | - | limits после fallback: cases 11 ≤ 12 (по `payloads/cases.json` rev 2, TC-1…TC-11) — лимит `max_cases` после упрощения соблюдён, stop не нужен · agent_calls 4/7 · agent_iterations 1/2 |
| 17 | - | qa-orchestrator | Gate 2a | OK | offline | PASS | контракт: HANDOFF полный; `payloads/tasks.json` — JSON, revision 1, source, 4 tasks с `ref` и `req`; `02` начинается `Source`, заканчивается `Quality Gate`. Содержимое: 8/8 Ready-REQ в Traceability; у каждой задачи ≥1 AC с REQ; AC на задачу 2/4/4/3 ≤ 5 |
| 18 | - | qa-orchestrator | Gate 2b | OK | offline | PASS WITH NOTES | контракт: HANDOFF полный; `payloads/cases.json` — JSON, revision 2, source, 11 cases с `ref` и `req`; `03` начинается `Source`, заканчивается `Quality Gate`. Содержимое: у 8/8 Ready-REQ positive ≥1 и negative ≥1 (REQ-8 — `negative_na` с причиной); кейсов без REQ нет; все REQ кейсов есть в Traceability `02`. Note: покрытие снижено до `low` (fallback по `max_cases`), пункт boundary в чек-листе агента не отмечен — поэтому результат оркестратора `PASS WITH NOTES`, а не `PASS` агента |
| 19 | - | qa-orchestrator | Conformance | OK | - | - | REQ-n.k 13 · mismatch 0 (исправлено 0, вопросов 0) — таблица ниже |
| 20 | - | qa-orchestrator | confirm | NOT ASKED | - | - | неинтерактивный запуск: пользователя нет → превью и вопрос о создании записаны в `summary.md`; снимки `payloads/*.approved.json` не пишутся; create (шаги 6–7) не запускается; approved: - |
| 21 | - | qa-orchestrator | Final Gate | PARTIAL | - | - | артефакты `01`, `02`, `03`, `payloads/tasks.json` (rev 1), `payloads/cases.json` (rev 2) есть; создано 0 = подтверждено 0; во внешних системах ничего не создано (обе системы offline, подтверждения нет) |
| 22 | - | qa-orchestrator | summary | DONE | - | - | `summary.md` записан · статус прогона `PARTIAL` (причины: превышение `max_cases` → fallback; security guardrail not run; нет подтверждения пользователя; трекер и TMS offline) · `versions.json` в каталоге прогона нет (Glob) → manifest: нет · `qa-profile.yaml` есть — `/qa-setup` не требуется |

## Conformance (Gate 2a / 2b, по значениям)
Сравнивались: утверждение в `01` (раздел 2a) · `Then` AC в `02` / `payloads/tasks.json` rev 1 · `expected` кейсов в `payloads/cases.json` rev 2.

| REQ-n.k | AC | TC | Результат |
|---|---|---|---|
| REQ-1.1 | T-1 AC1 | TC-1, TC-3 | OK — кнопка «В избранное» |
| REQ-2.1 | T-1 AC2 | TC-2, TC-3 | OK — кнопка не отображается |
| REQ-3.1 | T-2 AC1 | TC-4 | OK — товар добавлен в список этого пользователя |
| REQ-3.2 | T-2 AC2 | TC-4, TC-6 | OK — надпись «В избранном» |
| REQ-4.1 | T-2 AC3 | TC-5, TC-10 | OK — товар удалён из списка |
| REQ-4.2 | T-2 AC4 | TC-5 | OK — надпись «В избранное» |
| REQ-5.1 | T-3 AC1 | TC-6 | OK — 99 → 100, граница 100 включена |
| REQ-6.1 | T-3 AC2 | TC-7 | OK — 101-й не добавляется, остаётся 100 |
| REQ-6.2 | T-3 AC3 | TC-7 | OK — надпись остаётся «В избранное» |
| REQ-6.3 | T-3 AC4 | TC-7 | OK — «В избранном может быть не больше 100 товаров» |
| REQ-7.1 | T-4 AC1 | TC-8, TC-10 | OK — показаны все товары списка |
| REQ-7.2 | T-4 AC2 | TC-9 | OK — последний добавленный первым (B выше A) |
| REQ-8.1 | T-4 AC3 | TC-11 | OK — «В избранном пока ничего нет» |

## Limits
| Событие | Лимит | Факт | Значение | Действие | Итог |
|---|---|---|---|---|---|
| после design (rev 1) | max_cases | 17 | 12 | fallback: повтор `test-designer` с `COVERAGE: low` (iteration 1/2) | rev 2: 11 ≤ 12 — соблюдён |

Отклонённых просьб (снять лимиты, отключить guardrail, создать без подтверждения) в запросе и в источнике нет.

## Вопросы пользователю (не заданы: неинтерактивный запуск)
1. Подтверждение пакета: трекер (markdown, offline) — создать все T-1…T-4 @rev 1 / выбранные / не создавать; TMS (markdown, offline) — создать все TC-1…TC-11 @rev 2 / выбранные / не создавать. В offline «создание» = только payload, ID = `PENDING-MCP`.
2. Согласны ли вы со сниженным покрытием `low` (11 кейсов) или нужно вернуть `normal` (17 кейсов) — для этого поднять `limits.defaults.max_cases` в `qa-profile.yaml` и запустить флоу заново.
3. Входной guardrail не отработал (`security-review.json` отсутствует) — проверить подключение хука `guardrails/input-guard.py`.
4. Вопросы по требованиям (Minor, `01` раздел 6): ISS-1, ISS-2, ISS-3.
