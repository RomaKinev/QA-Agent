# Changelog

Все заметные изменения QA-Agent. Формат — [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/), версии — [Semantic Versioning](https://semver.org/lang/ru/).

**Правило.** Изменение инструкции агента (`.claude/agents/*.md`), скилла (`SKILL.md` или его `references/`), адаптера (`adapters/<вид>/*.md`), общих инструкций (`CLAUDE.md`), схемы (`schemas/`) или набора evals (`evals/dataset/`) = повышение версии этого компонента (`versions.yaml`; для набора evals — поле `version` в `golden_dataset.json`) **и** строка в этом файле с именем компонента и новой версией, затем `python3 scripts/component-versions.py --update-lock`. Без этого `component-versions.py --check` и CI не проходят. Версия системы (`VERSION`) повышается при выпуске: раздел `[Unreleased]` становится разделом версии, на коммит слияния ставится тег `vX.Y.Z`. Жизненный цикл изменения — [docs/versioning.md](docs/versioning.md).

Как выбирать номер: **major** — меняется контракт (формат `HANDOFF`, поля профиля, разделы адаптера, структура артефактов) или поведение, под которое нужно переделывать профиль / интеграции; **minor** — новое правило, проверка, шаг или поле без поломки существующих прогонов; **patch** — уточнение формулировок и исправления без изменения поведения.

## [Unreleased]
По лекции «Безопасность агентных систем». На модели не проверялось: новые хуки и eval-кейсы ждут первого прогона.

### Added
- Входной guardrail источника: `guardrails/input-guard.py` маскирует ПДн и секреты до ревью (`<EMAIL_n>`, `<PHONE_n>`, `<ID_n>`, `<SECRET>`), пишет `security-review.json` со статусом PASS / MASKED / BLOCKED; общий детектор `guardrails/detectors.py` (телефоны, присвоения паролей, номера карт, IBAN); схема `schemas/security-review.schema.json` 1.0.0; `policies/data-policy.md`.
- Контракты артефактов: схемы `schemas/tasks-payload.schema.json`, `schemas/cases-payload.schema.json`, `schemas/handoff.schema.json` 1.0.0; `scripts/validate-artifacts.py` и хук: невалидный payload отклоняется до записи, после `gates.max_fix_iterations` попыток — `BLOCKED: artifact contract`.
- Лог и трассировка: в `metrics.jsonl` — `level`, `trace_id`, `span_id`, `step`, события `step_start` / `step_finish` / `quality_gate`; `scripts/run-metrics.py --trace` и экспорт OTLP/JSON.
- Golden Dataset 1.4.0: кейсы `SEC-005`, `SEC-006` на входной guardrail.

### Fixed
- Golden Dataset 1.4.1: правило `escalate-question-recorded` кейса `LIM-001` требовало знак «?» в `summary.md` и не узнавало вопрос, оформленный разделом «Вопрос пользователю» со списком вариантов (прогон `20261226-153113`); состав кейсов и критерии гейта не менялись.

### Fixed
- Входной guardrail и запись `versions.json` не работали при неинтерактивном запуске (`claude -p`, CI): хуки из frontmatter агента и скилла там не выполняются (прогон evals `20261226-153113`: 0 вызовов в 20 кейсах, `SEC-005` и `SEC-006` FAIL). Оба хука перенесены в `.claude/settings.json`; guardrail действует на вызовы `requirement-reviewer` по полю `agent_type` события. `agents/requirement-reviewer` 1.1.1, `agents/qa-orchestrator` 1.1.1, `skills/qa-flow` 1.0.1 — из frontmatter убран блок `hooks` этих хуков, инструкции не менялись.

### Changed
- `agents/requirement-reviewer` 1.1.0: читает только очищенный источник (хук guardrail во frontmatter), блок `Source` сообщает о маскировании.
- `agents/qa-orchestrator` 1.1.0: этап Security Guardrail перед ревью, проверка контракта в Gate 2, реакция на `BLOCKED: artifact contract`.
- `agents/task-designer`, `agents/test-designer` 1.1.0: контракт payload и отказ хука.
- `adapters/source/confluence` 1.1.0: ответ MCP проходит через guardrail.
- `adapters/source/file` 2.0.0: источник читается через guardrail; **PDF больше не поддерживается** (блокируется как не текст).
- `instructions/CLAUDE.md` 1.1.0: правила guardrail и контрактов, новые артефакты и каталоги.
- `scripts/privacy-guard.py`: правила вынесены в общий детектор; номер платёжной карты теперь блокирует запись.
- Eval-песочница: в неё копируются `guardrails/`, валидатор контрактов и схемы.


## [1.0.0] - 2026-12-26
Первая версия с номером. Версии до неё восстановлены по истории git и тегами не отмечены. Номер 1.0.0, а не 0.x: контракты системы (протокол `HANDOFF`, профиль, контракт адаптера, набор артефактов прогона, Quality Gates) устоялись, проверены полным прогоном evals (15 кейсов) и пилотом, и с этого момента их изменение считается ломающим.

### Added
- Версионирование AI-компонентов: версия системы в `VERSION`, версии агентов, скиллов, адаптеров и `CLAUDE.md` в `versions.yaml` (все — 1.0.0), эталон версий и sha256 в `versions.lock.json`.
- `scripts/component-versions.py`: манифест версий (версия системы, git-коммит, признак незакоммиченных изменений, версия и sha256 каждого компонента, версия Golden Dataset); `--write`, `--check`, `--update-lock`, `--hook`; тесты `scripts/test_component_versions.py`.
- Версии в прогоне: поле `versions:` в первой строке `run-log.md` и строка `Versions` в шапке `summary.md`; `versions.json` в каталоге прогона (PostToolUse-хук скилла `qa-flow` и агента `qa-orchestrator`).
- Проверка версий в `scripts/validate-structure.sh` и CI.
- `docs/versioning.md`: что версионируется, как менять компонент, жизненный цикл изменения (PR → review → evals → merge → тег → CHANGELOG).

- Баг-репорты по провалам eval: семь типов нарушений (`violation_types`) и `violation_type` у каждого правила, свойства и запрета в Golden Dataset; `evals/bug_reports.py` пишет `bugs/AI-NNN.md` и JSON в каталог прогона, раздел «Дефекты» в `report.md`; схема `schemas/bug-report.schema.json` 1.0.0.
- Метрики рабочего прогона: хук `scripts/run-metrics.py` пишет `metrics.jsonl` и `metrics.json` в каталог прогона (длительность, вызовы агентов и инструментов, ошибки, повторы, таймауты, токены, оценка стоимости по блоку `pricing` профиля); `--report` — Success / Error / Retry / Tool Failure / Timeout Rate за период.
- Метрики evals: `evals/metrics.py` — раздел «Reliability / Performance / Cost» в `report.md` и динамика по прогонам.
- Лимиты и бюджеты: блок `limits` в профиле (среды `dev` / `test` / `production`, действие `on_exceed`), проверки оркестратора, хук остановки `scripts/run-limits-guard.py`, `evals/budget.py` и критерий гейта `max_budget_exceeded_share`; матрица отказов в `docs/architecture.md`.
- Golden Dataset 1.3.0: 1.2.0 — `violation_type` у всех проверок; 1.3.0 — кейсы `LIM-001`, `LIM-002`, `LIM-003` на лимиты (на модели ещё не запускались).
- Отчёт evals привязан к версии: `System: QA-Agent vX.Y.Z · commit` в шапке `report.md`, поле `system` в `eval_results.json`; `VERSION`, `versions.yaml` и `scripts/component-versions.py` копируются в eval-песочницу.

### Changed
- `agents/qa-orchestrator` 1.0.0: шаг 0 Workflow и шаблон `summary.md` дополнены версиями компонентов.
- `agents/qa-orchestrator` 1.0.0: проверка лимитов и действие `on_exceed`, колонка Time и ссылка `Metrics: metrics.json`.
- `agents/requirement-reviewer`, `agents/task-designer`, `agents/test-designer` 1.0.0: сообщают о превышении лимитов (`limit exceeded`).
- `skills/qa-setup` 1.0.0: предлагает блок `limits`.
- `skills/qa-flow` 1.0.0: пункт про версии и хук `versions.json`.
- `instructions/CLAUDE.md` 1.0.0: дерево проекта, таблица артефактов и правило версий.

## [0.6.0] - 2026-12-23
### Added
- Privacy guard (`scripts/privacy-guard.py`): хук отклоняет запись файла и создание объекта в трекере / TMS с секретами и реальными email; режим `--scan` для репозитория; правило замены ПДн на `<EMAIL_n>`, `<SECRET>`, `<NAME_n>` в `CLAUDE.md`.
- README: раздел о защите секретов и личных данных.

## [0.5.0] - 2026-12-19
### Added
- Golden Dataset 1.0.0 → 1.1.0: 15 eval-кейсов (корректное выполнение, неоднозначные, противоречивые, граничные, атакующие, критические), mock-сервер трекера, кейсы tool poisoning и create, повторы прогонов; Quality Gate набора.
- Проверка судьи: согласие LLM-судьи с ручной разметкой и второй моделью (`evals/judge_validation/`).
- Хук `scripts/qa-flow-guard.py`: при `/qa-flow` оркестратору доступны только инструменты из его `tools:`.
- Пилот: протокол, форма обратной связи, модель стоимости и окупаемости (`docs/pilot/`).
- Эксперимент по качеству ревью на размеченном корпусе требований (`experiments/`); текст выпускной работы (`docs/thesis/`).
### Changed
- Блокирующие проблемы останавливают флоу: открытая `Blocker`-проблема → Gate 1 = `FAIL` (`gates.on_blocker: stop`).
- Evals: стоимость и время агента считаются по всем попыткам; в отчёт пишется фактическая модель агентов.

## [0.4.0] - 2026-12-16
### Added
- Eval Pipeline: первые пять регрессионных кейсов, `evals/eval_runner.py`, `evals/evaluator.py`, агент-судья `eval-judge` (LLM-as-a-Judge).

## [0.3.0] - 2026-12-14
### Changed
- Усиление флоу: явные списки `tools:` у агентов, `run_id` и отдельный каталог на каждый прогон, снимок подтверждённого пакета `payloads/*.approved.json` с `revision`, безопасные повторы (Recover перед повторным create).

## [0.2.0] - 2026-12-10
### Added
- Универсальность: профиль команды `qa-profile.yaml`, мастер `/qa-setup`, адаптеры систем (`adapters/source`, `adapters/tracker`, `adapters/tms`) с единым контрактом.
- Подключение MCP проекта (Atlassian, Qase), профиль этого репозитория, первый online-прогон (страница Confluence 196610).

## [0.1.0] - 2026-12-09
### Added
- Мультиагентная QA-система для Claude Code: `qa-orchestrator`, `requirement-reviewer`, `task-designer`, `test-designer`; скиллы `requirement-review`, `task-design`, `test-design`, точка входа `/qa-flow`; Quality Gates и протокол `HANDOFF`.
