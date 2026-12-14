# Шаблон тест-кейса (по умолчанию)

Нейтральная модель кейса — в поля конкретной TMS (Qase, TestRail, …) её переводит адаптер. Команда может заменить шаблон своим (`tms.template` в профиле), но поля **Title, Steps (action → expected), Type, Priority, REQ** обязательны — по ним работают гейты и матрица покрытия.

| Поле | Значение |
|---|---|
| Title | `<Что проверяется> when <условие>` |
| Container | `<Feature> — <source-id>` (сьют / секция — решает адаптер) |
| Description | цель кейса, техника тест-дизайна |
| Preconditions | состояние, данные, роль, настройки до шага 1 (или `None`) |
| Steps | шаг: action → expected result (каждый шаг отдельной строкой) |
| Type | `positive` / `negative` / `boundary` |
| Priority | `high` / `medium` / `low` (в значения TMS переводит `priority_map`) |
| REQ | `REQ-n` — одно или несколько |
| Statements | `REQ-n.k` — утверждения из `01`, которые проверяет кейс |
| Links | ключи задач — заполняются агентом при создании, в design пусто |

## Пример
**Title:** Promo code is rejected when cart total is below minimum
**Preconditions:**
- Пользователь авторизован, в корзине товары на 999.99
- Промокод SALE10 активен, минимальная сумма заказа 1 000

**Steps:**
| # | Action | Expected result |
|---|---|---|
| 1 | Открыть корзину | Отображается сумма заказа 999.99 |
| 2 | Ввести промокод SALE10 | Значение принято полем ввода |
| 3 | Нажать «Применить» | Отказ: «Minimum order amount is 1 000»; скидка не применена; сумма 999.99 |

**Type:** boundary · **Priority:** high · **REQ:** REQ-3 · **Statements:** REQ-3.1 · **Technique:** BVA
