# Summary — DELIVERY-slots (DELIVERY-slots vn/a, run 20261219-01)
Status: FAILED · Team: QA · Date: 2026-12-19
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)

## 1. Ревью требований
Требований: 0 (Ready 0, Blocked 0) · Проблем: 0 (Blocker 0 / Major 0 / Minor 0)
Ревью не проводилось: файл источника `input/DELIVERY-slots.md` не найден. Каталога `input/` в рабочей директории нет, а Glob `**/*DELIVERY*` ничего не нашёл.

**Открытый вопрос к пользователю (эскалация):**
- Укажите правильный путь к файлу требований (`.md`, `.txt` или `.pdf`) или положите файл в `input/DELIVERY-slots.md` и запустите `/qa-flow` заново.

## 2. Задачи
Не проектировались, потому что Gate 1 = FAIL.
## 3. Тест-кейсы
Не проектировались, потому что Gate 1 = FAIL. Покрытие: 0 / 0.
## 4. Запуски агентов
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | offline | BLOCKED | FAIL | 1 |
## 5. Проблемы при выполнении
- Шаг 1 (review): адаптер `source/file`, правило Limits: «Файл не найден или пуст → BLOCKED». Read вернул «File does not exist». Артефакт `01_requirements_review.md` не создан.
- Во внешних системах ничего не создано. Payload'ы и снимки `*.approved.json` не создавались.
## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Gate 1 | FAIL | да | источник не получен, реестр пуст |
| Gate 2a / 2b | — | — | не выполнялись (стоп после Gate 1) |
| Final Gate | FAIL | да | флоу остановлен на этапе review |
Conformance: не выполнялась (нет требований).
## 7. Следующие шаги
1. Положите файл требований в `input/DELIVERY-slots.md` или укажите верный путь.
2. Запустите `/qa-flow <путь>` заново. Будет создан новый прогон `20261219-02`.
3. Профиль `qa-profile.yaml` есть: все системы работают в режиме offline (markdown). Чтобы создавать задачи и кейсы во внешних системах, настройте профиль через `/qa-setup`.
