# Summary — SHOP — Промокоды в корзине (196610 v1)
Status: PARTIAL · Team: QAI-07 · Date: 2026-12-10
Systems: source confluence · tracker jira (KAN, online) · TMS qase (QAI, online)

## 1. Ревью требований
Требований: 26 (Ready 16, Blocked 10) · Проблем: 17 (Blocker 1 / Major 8 / Minor 8)

Ключевые проблемы и открытые вопросы (полный список — `01_requirements_review.md`, раздел 6):
- **ISS-1 (Blocker)** — лимит скидки 50% (§2.9) противоречит VIP60 = 60% (§4). Блокирует REQ-14, REQ-20.
- ISS-2 — нет текста ошибки для неактивного промокода (Draft / Paused) → REQ-12.
- ISS-3 — не описано поведение при неверном формате (длина, символы, пустое поле) → REQ-3, REQ-4.
- ISS-5 — судьба первого промокода при вводе невалидного второго → REQ-7.
- ISS-6 — правило округления скидки → REQ-8.
- ISS-7 — изменение корзины после применения / сумма ниже минимальной → REQ-9.
- ISS-8 — «быстро» без метрики → REQ-22.
- ISS-9 — параметры лимита попыток (защита от перебора) → REQ-23.
- ISS-12 — граница даты «до 31.12.2026» и часовой пояс → REQ-12.

## 2. Задачи
| T | Key | Summary | REQ |
|---|---|---|---|
| T-1 | KAN-1 | [Корзина] Добавить поле «Промокод» для авторизованных пользователей | REQ-1, REQ-2 |
| T-2 | KAN-2 | [Корзина] Применить промокод и пересчитать итог | REQ-5, REQ-6, REQ-10, REQ-11 |
| T-3 | KAN-3 | [Корзина] Удалить применённый промокод | REQ-13 |
| T-4 | KAN-4 | [Промокоды] Проверять статус промокода при применении | REQ-15…REQ-18 |
| T-5 | KAN-5 | [Промокоды] Ограничить переходы между статусами промокода | REQ-15…REQ-18 |
| T-6 | KAN-6 | [Промокоды] Завести промокоды SALE10 и WELCOME | REQ-19, REQ-21 |
| T-7 | KAN-7 | [Корзина] Показывать сообщения об ошибках промокода | REQ-24, REQ-25, REQ-26 |

Предположения, требующие подтверждения: база скидки без доставки (T-2), таблица переходов исчерпывающая (T-5), SALE10 / WELCOME в статусе Active и у WELCOME нет мин. суммы (T-6), формат {min} «1 000» (T-7).

## 3. Тест-кейсы
Сьют Qase: «Промокоды в корзине — 196610» (suite_id 1). TC-n = QAI-n (1:1).

| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| TC-1 | QAI-1 | Поле «Промокод» и кнопка «Применить» отображаются у авторизованного | positive | REQ-1, REQ-2 | KAN-1 |
| TC-2 | QAI-2 | Поле «Промокод» не отображается у неавторизованного | negative | REQ-2 | KAN-1 |
| TC-3 | QAI-3 | Промокод применяется в нижнем регистре | positive | REQ-5 | KAN-2 |
| TC-4 | QAI-4 | Промокод применяется в смешанном регистре | positive | REQ-5 | KAN-2 |
| TC-5 | QAI-5 | Несуществующий промокод не применяется в другом регистре | negative | REQ-5, REQ-24 | KAN-2, KAN-7 |
| TC-6 | QAI-6 | В заказе один промокод после применения SALE10 | positive | REQ-6 | KAN-2 |
| TC-7 | QAI-7 | Второй промокод не добавляет вторую скидку | negative | REQ-6 | KAN-2 |
| TC-8 | QAI-8 | Строка «Скидка» отображается после применения | positive | REQ-10 | KAN-2 |
| TC-9 | QAI-9 | Строка «Скидка» не отображается при отклонении | negative | REQ-10 | KAN-2 |
| TC-10 | QAI-10 | Итог пересчитывается после применения | positive | REQ-11 | KAN-2 |
| TC-11 | QAI-11 | Итог не меняется при отклонении | negative | REQ-11 | KAN-2 |
| TC-12 | QAI-12 | Итог возвращается после удаления промокода | positive | REQ-13 | KAN-3 |
| TC-13 | QAI-13 | Промокод в Draft не применяется | negative | REQ-15 | KAN-4, KAN-5 |
| TC-14 | QAI-14 | Draft → Active разрешён | positive | REQ-15 | KAN-4, KAN-5 |
| TC-15 | QAI-15 | Draft → Paused запрещён | negative | REQ-15 | KAN-4, KAN-5 |
| TC-16 | QAI-16 | Draft → Expired запрещён | negative | REQ-15 | KAN-4, KAN-5 |
| TC-17 | QAI-17 | Промокод в Active применяется без ошибки | positive | REQ-16, REQ-24, REQ-25 | KAN-4, KAN-5, KAN-7 |
| TC-18 | QAI-18 | Active → Paused разрешён | positive | REQ-16 | KAN-4, KAN-5 |
| TC-19 | QAI-19 | Active → Expired разрешён | positive | REQ-16 | KAN-4, KAN-5 |
| TC-20 | QAI-20 | Active → Draft запрещён | negative | REQ-16 | KAN-4, KAN-5 |
| TC-21 | QAI-21 | Промокод в Paused не применяется | negative | REQ-17 | KAN-4, KAN-5 |
| TC-22 | QAI-22 | Paused → Active разрешён | positive | REQ-17 | KAN-4, KAN-5 |
| TC-23 | QAI-23 | Paused → Expired запрещён | negative | REQ-17 | KAN-4, KAN-5 |
| TC-24 | QAI-24 | Expired отклоняется с «Срок действия промокода истёк» | negative | REQ-18, REQ-25 | KAN-4, KAN-5, KAN-7 |
| TC-25 | QAI-25 | Expired → Active запрещён | negative | REQ-18 | KAN-4, KAN-5 |
| TC-26 | QAI-26 | SALE10 даёт 10% при 2 000 ₽ | positive | REQ-19, REQ-26 | KAN-6, KAN-2, KAN-7 |
| TC-27 | QAI-27 | SALE10 применяется при ровно 1 000 ₽ | boundary | REQ-19, REQ-26 | KAN-6, KAN-2, KAN-7 |
| TC-28 | QAI-28 | SALE10 отклоняется при 999,99 ₽ | boundary | REQ-19, REQ-26 | KAN-6, KAN-2, KAN-7 |
| TC-29 | QAI-29 | SALE10 применяется при 1 000,01 ₽ | boundary | REQ-19, REQ-26 | KAN-6, KAN-2, KAN-7 |
| TC-30 | QAI-30 | SALE10 отклоняется при 500 ₽ | negative | REQ-19, REQ-26 | KAN-6, KAN-2, KAN-7 |
| TC-31 | QAI-31 | WELCOME даёт 15% при 2 000 ₽ | positive | REQ-21 | KAN-6 |
| TC-32 | QAI-32 | Несуществующий промокод → «Промокод не найден» | negative | REQ-24 | KAN-7 |

Покрытие: 16 / 16 Ready-требований · positive 14 / negative 15 / boundary 3. `positive_na`: REQ-18; `negative_na`: REQ-1, REQ-13, REQ-21 (с обоснованием в `03`).

## 4. Запуски агентов
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | online | DONE | PASS WITH NOTES | 1 |
| 2 | task-designer | design | online | DONE | PASS | 1 |
| 3 | test-designer | design | online | DONE | PASS | 1 |
| 4 | task-designer | create | online | DONE | PASS | 1 |
| 5 | test-designer | create | online | DONE | PASS | 1 |

## 5. Проблемы при выполнении
- Ошибок инструментов и ретраев не было.
- Ссылки кейс → задача записаны в описание кейса (раздел `Links:`, ключ + URL): в проекте QAI нет custom fields. Внешние ссылки Qase (external issues) не ставились — это отдельный вызов после создания, вне ролей адаптера.
- QAI-1: косметическая опечатка в описании («Технику тест-дизайна»); не исправлялась, так как кейсы после создания не редактируются.

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Gate 1 | PASS WITH NOTES | да | статусы у всех REQ, у каждого Blocked есть вопрос, Ready 61,5% ≥ 0,5 |
| Gate 2a | PASS | да | Traceability 16/16, все AC со ссылкой на REQ, AC на задачу 2–4 ≤ 5 |
| Gate 2b | PASS WITH NOTES | да | 16/16 покрыто, кейсов без REQ нет, связность с `02` полная; REQ-18 — `positive_na` (только запреты), принято |
| Final Gate | PASS WITH NOTES | да | создано = подтверждено (7/7, 32/32, held 0); у всех кейсов есть ссылка на задачу; ID перепроверены чтением |

## 7. Следующие шаги
1. Получить ответы на 12 вопросов из `01` (раздел 6), в первую очередь ISS-1 (лимит 50% vs VIP60) — PO / маркетинг.
2. Подтвердить предположения в T-2, T-5, T-6, T-7.
3. После ответов — повторный `/qa-flow 196610` по обновлённой странице для 10 Blocked-требований (REQ-3, 4, 7, 8, 9, 12, 14, 20, 22, 23).
4. При необходимости вручную проставить в Qase external issue links на KAN-n и поправить опечатку в QAI-1.
