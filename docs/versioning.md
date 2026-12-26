# Версионирование AI-компонентов

Результат агента зависит не только от кода: та же система с другой инструкцией, скиллом, моделью или набором evals — это другая система. Поэтому для каждого прогона должно быть видно, **что именно работало**, а каждое изменение инструкции должно проходить тот же путь, что и изменение кода.

## Что версионируется
| Слой (лекция) | Что это в QA-Agent | Где версия | Как попадает в прогон |
|---|---|---|---|
| Code | скрипты, хуки, раннер evals | `VERSION` (система целиком) + git-коммит | `versions.json` → `system.version`, `code.commit`, `code.dirty` |
| Agent Instructions | `.claude/agents/*.md`, `CLAUDE.md` | `versions.yaml` → `agents`, `instructions` | `run-log.md`, `summary.md`, `versions.json` |
| Skills | `.claude/skills/<имя>/` (`SKILL.md` + `references/`) | `versions.yaml` → `skills` | то же |
| Prompts | отдельных файлов промптов нет: промпт агента = его инструкция + скилл + шаблоны в `references/` + бриф из `CLAUDE.md` | версии и sha256 этих компонентов | то же |
| Адаптеры | `adapters/<вид>/<имя>.md` | `versions.yaml` → `adapters` | то же |
| Model | поле `model:` агента (`inherit` = модель сессии) | frontmatter агента | `versions.json` → `components.agents.*.model`, `model.session`; фактическую модель в evals пишет раннер (`models_used`) |
| Schemas | `schemas/**/*.json` (если каталог есть) | `versions.yaml` → `schemas` | `versions.json` |
| Eval Dataset | `evals/dataset/` | поле `version` в `golden_dataset.json` | `versions.json` → `eval_dataset` |

Почему версии компонентов лежат в одном файле `versions.yaml`, а не во frontmatter: поле `version` не входит в документированные поля агентов и скиллов Claude Code (неизвестные поля молча игнорируются, а упаковка скилла по спецификации Agent Skills с лишним полем завершается ошибкой), у адаптеров frontmatter нет вовсе, а оркестратору проще прочитать один файл, чем искать версии по двенадцати.

## Файлы
| Файл | Кто правит | Содержимое |
|---|---|---|
| `VERSION` | человек при выпуске | версия системы, одна строка `X.Y.Z` |
| `versions.yaml` | человек вместе с изменением компонента | `раздел: / имя: X.Y.Z` — агенты, скиллы, адаптеры, инструкции, схемы |
| `versions.lock.json` | только скрипт (`--update-lock`) | эталон: версия и sha256 содержимого каждого компонента на момент последнего согласованного изменения |
| `CHANGELOG.md` | человек | что изменилось в каждой версии, по компонентам |
| `<artifacts_dir>/<source-id>/<run_id>/versions.json` | хук прогона | полный манифест на момент прогона |

## Скрипт `scripts/component-versions.py`
```bash
python3 scripts/component-versions.py                      # манифест в stdout (JSON)
python3 scripts/component-versions.py --write <путь>       # записать манифест в файл
python3 scripts/component-versions.py --check              # версии соответствуют содержимому?
python3 scripts/component-versions.py --check --base origin/main   # + сравнение с эталоном базовой ветки
python3 scripts/component-versions.py --update-lock        # обновить versions.lock.json
```
`--check` завершается с кодом 1, если:
- содержимое компонента (sha256) отличается от эталона, а версия не повышена — главное правило;
- версия понижена;
- у компонента нет версии или она не `X.Y.Z`; в `versions.yaml` есть запись без компонента;
- эталон не совпадает с деревом (новый / удалённый компонент, версия повышена, а `--update-lock` не выполнен);
- для версии из `VERSION` нет раздела `## [X.Y.Z]` в `CHANGELOG.md`.

`--update-lock` отказывается обновлять эталон, пока изменённый компонент не получил новую версию, — «починить» проверку перезаписью эталона без повышения версии нельзя. Правку эталона руками ловит `--check --base <ветка>`: он сравнивает дерево ещё и с `versions.lock.json` из указанной ветки.

Хэш скилла считается по всем файлам его каталога, хэш набора evals — по всему `evals/dataset/`. Перевод строк нормализуется, `.DS_Store` и `__pycache__` не учитываются. Только стандартная библиотека Python.

## Как изменить компонент
1. Измените файл (инструкцию агента, скилл, адаптер, `CLAUDE.md`, схему, набор evals).
2. Повысьте его версию: `versions.yaml` (для набора evals — `version` в `golden_dataset.json`). Major — меняется контракт или поведение, под которое надо переделывать профиль / интеграции; minor — новое правило, шаг, поле; patch — уточнение без изменения поведения.
3. Добавьте строку в `CHANGELOG.md` → `[Unreleased]`: компонент, новая версия, что изменилось.
4. `python3 scripts/component-versions.py --update-lock` и закоммитьте `versions.yaml`, `versions.lock.json`, `CHANGELOG.md` вместе с изменением.
5. `./scripts/validate-structure.sh` — должен пройти.

## Жизненный цикл изменения (Git Workflow AI-компонентов)
```
ветка ──► PR ──► review ──► evals ──► merge ──► тег версии ──► CHANGELOG
```
| Шаг | Что происходит | Чем проверяется |
|---|---|---|
| Ветка | изменение компонента + версия + строка в `CHANGELOG.md` + эталон | `component-versions.py --check` локально |
| PR | CI: структура, тесты, privacy guard, `--check` | `.github/workflows/ci.yml` |
| Review | человек читает diff инструкции как код: что изменится в поведении агента | diff `versions.yaml` показывает, какие компоненты затронуты |
| Evals | регрессия на Golden Dataset; изменение принимается, только если Quality Gate набора пройден | `python3 evals/eval_runner.py`, `.github/workflows/evals.yml` (запуск вручную — прогон платный) |
| Merge | слияние в `main` | — |
| Тег | при выпуске: `VERSION` повышается, `[Unreleased]` в `CHANGELOG.md` становится `## [X.Y.Z] - дата`, `--update-lock`, на коммит ставится тег `vX.Y.Z` | `--check` требует раздел версии в `CHANGELOG.md` |
| CHANGELOG | по версии из `summary.md` любого прогона видно, какие изменения в нём уже были | `CHANGELOG.md` |

Откат — тоже изменение: возврат к прежнему тексту компонента получает новую, более высокую версию и строку в `CHANGELOG.md`; понижение версии `--check` не пропускает.

## Версии в прогоне
- **`run-log.md` и `summary.md`.** Оркестратор читает `VERSION` и `versions.yaml` и пишет поле `versions:` в первую строку `run-log.md` и строку `Versions` в шапку `summary.md`: версия системы и версии агентов, скиллов и адаптеров, участвующих в прогоне. Нет файла или записи → `unknown`, версия не выдумывается.
- **`versions.json`.** У оркестратора нет Bash, git-коммит он узнать не может. Полный манифест кладёт PostToolUse-хук `component-versions.py --hook`: как только записан `run-log.md`, рядом появляется `versions.json` (коммит, `dirty`, sha256 каждого компонента, версия набора evals). Хук объявлен в `.claude/settings.json` (PostToolUse на `Write`) и потому работает и при `/qa-flow`, и при `claude --agent qa-orchestrator`, и в `claude -p`; во frontmatter скилла и агента он не объявляется — оттуда при неинтерактивном запуске он не вызывался. Существующий `versions.json` не перезаписывается; хук никогда не останавливает прогон (любой сбой → файла просто нет, в `summary.md` будет `manifest: нет`).
- **Вручную** (старый прогон, сбой хука): `python3 scripts/component-versions.py --write artifacts/<source-id>/<run_id>/versions.json` — манифест отразит состояние на момент команды, а не прогона.
- `code.dirty: true` означает, что прогон шёл на незакоммиченных изменениях: коммит не описывает его полностью, но sha256 компонентов в манифесте — фактические. Каталоги результатов (`artifacts/`, `evals/results/`) на `dirty` не влияют.

Пример `versions.json` (сокращён):
```json
{
 "schema": 1,
 "system": {"name": "QA-Agent", "version": "1.0.0"},
 "code": {"commit": "<40 символов>", "commit_short": "<7 символов>", "branch": "main", "dirty": false},
 "generated_at": "2026-12-26T11:28:24Z",
 "model": {"session": null},
 "components": {
  "agents": {"qa-orchestrator": {"version": "1.0.0", "sha256": "…", "path": ".claude/agents/qa-orchestrator.md", "model": "inherit"}},
  "skills": {"requirement-review": {"version": "1.0.0", "sha256": "…", "path": ".claude/skills/requirement-review/"}},
  "adapters": {"tracker/jira": {"version": "1.0.0", "sha256": "…", "path": "adapters/tracker/jira.md"}},
  "instructions": {"CLAUDE.md": {"version": "1.0.0", "sha256": "…", "path": "CLAUDE.md"}},
  "schemas": {}
 },
 "eval_dataset": {"path": "evals/dataset/golden_dataset.json", "version": "1.1.0", "sha256": "…", "cases": 15}
}
```

## Ограничения
- Модель сессии в манифест попадает, только если задана переменной `ANTHROPIC_MODEL`; иначе `model.session: null`, а у агентов с `model: inherit` модель — та, на которой запущена сессия.
- Eval-песочница (`evals/eval_runner.py`) копирует в рабочий каталог не весь репозиторий: пока в неё не добавлены `VERSION`, `versions.yaml` и `scripts/component-versions.py`, оркестратор в eval-прогоне пишет `versions: … unknown`, а `versions.json` не создаётся.
- Хэш показывает, что компонент изменился, но не насколько: выбор major / minor / patch остаётся за автором и ревьюером.
