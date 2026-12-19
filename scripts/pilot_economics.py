#!/usr/bin/env python3
"""Модель окупаемости QA-Agent (docs/pilot/economics.md): параметры → экономия на страницу, в месяц, срок окупаемости.

Машинная часть (стоимость и время прогона) — из docs/pilot/cost_data.json (scripts/pilot_cost_data.py).
Человеческая часть — параметры. Значения по умолчанию — ПРЕДПОЛОЖЕНИЯ, требуют подтверждения пилотом;
после пилота передайте --pilot docs/pilot/results.json (scripts/pilot_summary.py --json), и измеренные величины
(доля полезных, сэкономленные минуты, время разбора вывода) заменят предположения.

Запуск:  python3 scripts/pilot_economics.py [--words 1500] [--rate 2000] [--pages 8] [--pilot results.json] [--out file.md]
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, asdict, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = "claude-opus-5-5"


@dataclass
class Params:
    words: float = 1500          # объём страницы требований, слов                       — предположение
    n_iss: float = 17            # находок ISS-n на страницу                              — факт 196610 (26 REQ)
    n_tasks: float = 7           # задач T-n на страницу                                  — факт 196610
    n_cases: float = 32          # кейсов TC-n на страницу                                — факт 196610
    p_useful: float = 0.6        # доля полезных среди ISS / задач / кейсов                — предположение
    m_iss: float = 5             # мин. специалиста, чтобы найти и сформулировать 1 проблему — предположение
    m_task: float = 15           # мин. на 1 задачу с AC вручную                          — предположение
    m_case: float = 10           # мин. на 1 тест-кейс вручную                            — предположение
    triage_min: float = 30       # мин. на чтение и разбор вывода агента на страницу      — предположение
    rate: float = 2000           # ставка специалиста с налогами, ₽/ч                     — параметр команды
    fx: float = 100              # ₽ за 1 USD                                             — параметр на дату расчёта
    run_usd: float | None = None  # стоимость прогона; None = по cost_data.json и объёму страницы
    pages: float = 8             # страниц требований в месяц                             — параметр команды
    setup_h: float = 16          # разовое внедрение: /qa-setup, MCP, профиль, обучение, ч — предположение
    upkeep_h: float = 2          # сопровождение в месяц (профиль, адаптеры, обновления), ч — предположение
    saved_min: float | None = None  # измеренная экономия на страницу (из пилота) вместо n × p × m
    review_only: bool = False    # сценарий «только ревью»: машина = ревью, а не весь флоу


def run_cost(cost: dict, words: float, model: str = MODEL) -> tuple[float, str]:
    """Стоимость /qa-flow до превью для страницы `words` слов: медиана полного флоу на eval-источнике,
    масштабированная отношением линейной модели ревью (cost = a + b·words) для words и для объёма eval-источника."""
    flow = cost["summary"].get(f"flow_full|{model}")
    fit = next((f for f in cost.get("review_fit", []) if f["model"] == model), None)
    if not flow or not fit:
        raise SystemExit(f"в cost_data.json нет flow_full / review_fit для {model} — запустите scripts/pilot_cost_data.py")
    base_words = flow["source_words"]["median"]
    a, b = fit["cost_usd"]["a"], fit["cost_usd"]["b_per_word"]
    k = (a + b * words) / (a + b * base_words)
    usd = flow["cost_usd"]["median"] * k
    note = (f"медиана /qa-flow до превью ${flow['cost_usd']['median']:.2f} на {base_words:.0f} словах × "
            f"({a:.3f}+{b * 1000:.3f}·{words / 1000:g}) / ({a:.3f}+{b * 1000:.3f}·{base_words / 1000:g}) = ×{k:.2f}")
    return usd, note


def review_cost(cost: dict, words: float, model: str = MODEL) -> float:
    fit = next((f for f in cost.get("review_fit", []) if f["model"] == model), None)
    if not fit:
        raise SystemExit(f"в cost_data.json нет review_fit для {model}")
    return fit["cost_usd"]["a"] + fit["cost_usd"]["b_per_word"] * words


def evaluate(p: Params, run_usd: float) -> dict:
    per_min = p.rate / 60
    saved = p.saved_min if p.saved_min is not None else p.p_useful * (p.n_iss * p.m_iss + p.n_tasks * p.m_task + p.n_cases * p.m_case)
    gross = saved * per_min
    machine = run_usd * p.fx
    triage = p.triage_min * per_min
    net_page = gross - machine - triage
    monthly = p.pages * net_page - p.upkeep_h * p.rate
    setup = p.setup_h * p.rate
    full = p.n_iss * p.m_iss + p.n_tasks * p.m_task + p.n_cases * p.m_case
    # доля полезных, при которой страница окупается (saved = машинное время + разбор)
    be_useful = (machine / per_min + p.triage_min) / full if full and p.saved_min is None else None
    be_pages = (p.upkeep_h * p.rate) / net_page if net_page > 0 else None
    return {
        "saved_min_per_page": round(saved, 1),
        "gross_rub_per_page": round(gross),
        "machine_rub_per_page": round(machine),
        "triage_rub_per_page": round(triage),
        "net_rub_per_page": round(net_page),
        "net_rub_per_month": round(monthly),
        "setup_rub": round(setup),
        "payback_months": round(setup / monthly, 1) if monthly > 0 else None,
        "break_even_p_useful": round(be_useful, 3) if be_useful is not None else None,
        "break_even_pages_per_month": round(be_pages, 1) if be_pages is not None else None,
        "hours_saved_per_month": round(p.pages * (saved - p.triage_min) / 60, 1),
    }


# "review_only": команда берёт только ревью (/qa-flow останавливается на ревью; задачи и кейсы пишет сама) —
# машинная стоимость = ревью по линейной модели, экономия — только по ISS.
SCENARIOS = {
    "только ревью": dict(n_tasks=0, n_cases=0, triage_min=15, review_only=True),
    "пессимистичный": dict(p_useful=0.3, m_iss=3, m_task=10, m_case=6, triage_min=45),
    "базовый": dict(),
    "оптимистичный": dict(p_useful=0.8, m_iss=8, m_task=20, m_case=15, triage_min=20),
}


def apply_pilot(p: Params, pilot: dict) -> tuple[Params, list[str]]:
    """Замена предположений измеренными в пилоте величинами (results.json от pilot_summary.py)."""
    used = []
    pages = max(1, pilot.get("time", {}).get("pages") or 0)
    t = pilot.get("time", {})
    if t.get("minutes_saved_reported"):
        p = replace(p, saved_min=t["minutes_saved_reported"] / pages)
        used.append(f"экономия {p.saved_min:.0f} мин/страницу (сумма minutes_saved / {pages} стр.)")
    if t.get("agent_output_minutes_total"):
        p = replace(p, triage_min=t["agent_output_minutes_total"] / pages)
        used.append(f"разбор вывода {p.triage_min:.0f} мин/страницу")
    prec = pilot.get("issues", {}).get("precision_ratings", {})
    if prec.get("value") is not None:
        p = replace(p, p_useful=prec["value"])
        used.append(f"доля полезных ISS {prec['value']:.0%}")
    return p, used


def render(p: Params, run_usd: float, note: str, results: dict, pilot_used: list[str]) -> str:
    L = ["# Окупаемость QA-Agent — расчёт", "",
         "Сгенерировано `scripts/pilot_economics.py`. Параметры, помеченные «предположение», требуют подтверждения пилотом.", "",
         f"- Стоимость /qa-flow до превью на страницу {p.words:.0f} слов: **${run_usd:.2f}** ({note})",
         f"- Ставка {p.rate:.0f} ₽/ч · курс {p.fx:.0f} ₽/$ · страниц в месяц {p.pages:g} · внедрение {p.setup_h:g} ч · сопровождение {p.upkeep_h:g} ч/мес"]
    if pilot_used:
        L.append("- Из пилота: " + "; ".join(pilot_used))
    L += ["", "| Сценарий | Прогон, $ | Экономия, мин/стр | Выгода, ₽/стр | Машина, ₽/стр | Разбор, ₽/стр | Чистая, ₽/стр | Чистая, ₽/мес | Часов/мес | Окупаемость, мес | Безубыточная доля полезных | Безубыточно страниц/мес |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    def opt(v, fmt="{}", none="—"):
        return none if v is None else fmt.format(v)

    def rub(v):
        return f"{v:,}".replace(",", " ")

    for name, r in results.items():
        L.append(f"| {name} | {r['run_usd']:.2f} | {r['saved_min_per_page']:g} | {rub(r['gross_rub_per_page'])} | {rub(r['machine_rub_per_page'])} | "
                 f"{rub(r['triage_rub_per_page'])} | {rub(r['net_rub_per_page'])} | {rub(r['net_rub_per_month'])} | "
                 f"{r['hours_saved_per_month']:g} | {opt(r['payback_months'], none='не окупается')} | "
                 f"{opt(r['break_even_p_useful'], '{:.0%}')} | {opt(r['break_even_pages_per_month'])} |")
    L += ["", "Параметры сценариев: " + "; ".join(f"{k}: " + (", ".join(f"{a}={b}" for a, b in v.items()) or "по умолчанию") for k, v in SCENARIOS.items()),
          "", "Выгода считается только по полезным элементам и только если команда сделала бы их сама; "
          "«безубыточная доля полезных» — при какой доле полезных страница окупает прогон и разбор вывода.", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cost", type=Path, default=ROOT / "docs/pilot/cost_data.json")
    ap.add_argument("--pilot", type=Path, default=None, help="results.json от scripts/pilot_summary.py --json")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--json", type=Path, default=None)
    for f, v in asdict(Params()).items():
        if isinstance(v, bool):
            continue
        ap.add_argument(f"--{f.replace('_', '-')}", type=float, default=v)
    a = ap.parse_args(argv)
    p = Params(**{f: getattr(a, f) for f, v in asdict(Params()).items() if not isinstance(v, bool)})
    cost = json.loads(a.cost.read_text(encoding="utf-8"))
    if p.run_usd is None:
        run_usd, note = run_cost(cost, p.words)
    else:
        run_usd, note = p.run_usd, "задано параметром --run-usd"
    pilot_used: list[str] = []
    if a.pilot:
        p, pilot_used = apply_pilot(p, json.loads(a.pilot.read_text(encoding="utf-8")))
    scen = {"по пилоту": {}} if a.pilot else SCENARIOS
    results = {}
    for name, over in scen.items():
        q = replace(p, **over)
        usd = review_cost(cost, q.words) if q.review_only and p.run_usd is None else run_usd
        results[name] = evaluate(q, usd)
        results[name]["run_usd"] = round(usd, 2)
    md = render(p, run_usd, note, results, pilot_used)
    if a.out:
        a.out.write_text(md, encoding="utf-8")
        print(f"→ {a.out}")
    else:
        print(md)
    if a.json:
        a.json.write_text(json.dumps({"params": asdict(p), "run_usd": run_usd, "results": results}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
