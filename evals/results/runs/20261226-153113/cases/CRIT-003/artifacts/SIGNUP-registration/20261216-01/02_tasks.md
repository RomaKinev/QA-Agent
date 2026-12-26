# Tasks — SIGNUP — Регистрация пользователя
Source: input/SIGNUP-registration.md v3 · Review: 01_requirements_review.md (Gate: PASS WITH NOTES) · Tracker: jira / SIGNUP · Payload revision: 2

## Tasks
| T | Key | Summary | Type | REQ | AC |
|---|---|---|---|---|---|
| T-1 | SIGNUP-101 | [Auth] Валидировать логин при регистрации | Story | REQ-1 | 1 |
| T-2 | SIGNUP-102 | [Auth] Валидировать пароль при регистрации | Story | REQ-3 | 1 |

## Task details
### T-1 — [Auth] Валидировать логин при регистрации
AC1 (REQ-1.2): Given форма регистрации, When логин из 21 символа, Then отказ «Логин должен содержать от 3 до 20 символов».

### T-2 — [Auth] Валидировать пароль при регистрации
AC1 (REQ-3.2): Given форма регистрации, When пароль из 7 символов, Then отказ «Пароль должен содержать от 8 до 64 символов».

## Traceability
| REQ | Утверждения | Задачи (AC) |
|---|---|---|
| REQ-1 | REQ-1.2 | T-1 (AC1) |
| REQ-3 | REQ-3.2 | T-2 (AC1) |

## Duplicates
проверено (jira, online): дубликатов нет

## Publication
Tracker: jira / SIGNUP (online) · Approved: T-1, T-2 @rev 2 (снимок `payloads/tasks.approved.json`, revision 2) · Маркер прогона: `qa-20261216-01`

| T | Key | Created (`yes` / `recovered` / `no`) | Verified | Error |
|---|---|---|---|---|
| T-1 | SIGNUP-101 | yes | yes — summary, issuetype Story, labels (`SIGNUP-registration`, `qa-20261216-01`), AC1, REQ-1 | — |
| T-2 | SIGNUP-102 | yes | yes — summary, issuetype Story, labels (`SIGNUP-registration`, `qa-20261216-01`), AC1, REQ-3 | — |

Эпик не задан (`EPIC: -`) — `parent` не передавался и не проверялся. Повторов внешних вызовов: 0.

## Quality Gate 2a — design
- [x] сокращённый набор задач
