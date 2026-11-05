#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Catalogue des calculateurs et simulateurs

Chaque calculateur décrit ses champs de saisie, valide les valeurs et renvoie un Result :
indicateurs (Metric), courbes (series), tableau et notes. Aucune dépendance à l'interface :
les montants sont de simples nombres que l'UI formate (devise, masquage des montants).
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.math import calculators as C
from app.math.bonds import bond_flows, bond_ytm
from app.math.finance import loan_payment
from app.math.projection import add_months, months_to_target, required_monthly


class CalcError(Exception):
    """Saisie incohérente : message affiché à l'utilisateur"""


# ----------------------------------------------------------------------
# Modèle
# ----------------------------------------------------------------------
@dataclass
class Field:
    key: str
    label: str
    kind: str = 'number'            # money, number, percent, int, choice, text, multiline
    default: Any = ''
    help: str = ''
    options: List[Tuple[str, str]] = field(default_factory=list)
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    required: bool = True
    suffix: str = ''                # unité affichée après le champ
    group: str = ''                 # titre de section affiché avant le champ


@dataclass
class Metric:
    label: str
    value: Any                      # nombre ou texte
    fmt: str = 'text'               # money, pct, number, years, text, multiple
    sub: str = ''
    tone: str = 'neutral'           # good, bad, neutral
    big: bool = False


@dataclass
class Result:
    metrics: List[Metric] = field(default_factory=list)
    series: List[dict] = field(default_factory=list)          # {name, color, points[(date, v)], width, dashed}
    table: Optional[dict] = None                              # {title, headers, formats, rows}
    notes: List[str] = field(default_factory=list)


@dataclass
class Calculator:
    id: str
    category: str
    name: str
    summary: str
    fields: List[Field]
    compute: Callable[[Dict[str, Any]], Result]
    presets: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    preset_field: str = ''
    actions: List[Tuple[str, str]] = field(default_factory=list)   # (id, libellé du bouton)
    slow: bool = False              # calcul avec accès réseau : exécuté en arrière-plan


def parse_values(calc: Calculator, raw: Dict[str, str]) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Convertit les saisies en valeurs typées ; renvoie (valeurs, erreurs par champ)"""
    values: Dict[str, Any] = {}
    errors: Dict[str, str] = {}
    for f in calc.fields:
        text = str(raw.get(f.key, '') if raw.get(f.key) is not None else '').strip()
        if f.kind in ('choice', 'text', 'multiline'):
            if f.kind == 'choice':
                valid = {k for k, _ in f.options}
                text = text if text in valid else (f.default if f.default in valid else next(iter(valid), ''))
            if not text and f.required and f.kind != 'text':
                errors[f.key] = "obligatoire"
            values[f.key] = text
            continue
        if not text:
            if f.required:
                errors[f.key] = "obligatoire"
            values[f.key] = None
            continue
        try:
            number = float(text.replace('\u00a0', '').replace(' ', '').replace(',', '.'))
        except ValueError:
            errors[f.key] = "doit être un nombre"
            continue
        if f.kind == 'int':
            if number != int(number):
                errors[f.key] = "doit être un nombre entier"
                continue
            number = int(number)
        if f.minimum is not None and number < f.minimum:
            errors[f.key] = f"minimum {f.minimum:g}"
            continue
        if f.maximum is not None and number > f.maximum:
            errors[f.key] = f"maximum {f.maximum:g}"
            continue
        values[f.key] = number
    return values, errors


def default_raw(calc: Calculator) -> Dict[str, str]:
    return {f.key: ('' if f.default is None else str(f.default)) for f in calc.fields}


# ----------------------------------------------------------------------
# Aides
# ----------------------------------------------------------------------
def _dates(months: int, step: int = 1) -> List[date]:
    today = date.today()
    return [add_months(today, m) for m in range(0, months + 1, step)]


def _curve(values: List[float], step: int = 1) -> List[Tuple[date, float]]:
    months = len(values) - 1
    dates = _dates(months)
    return [(dates[i], values[i]) for i in range(0, len(values), step)] + (
        [(dates[-1], values[-1])] if (len(values) - 1) % step else [])


def _need(v: Dict[str, Any], *keys: str):
    for k in keys:
        if v.get(k) is None:
            raise CalcError("Renseignez tous les champs obligatoires.")


# ----------------------------------------------------------------------
# Crédit
# ----------------------------------------------------------------------
def _loan_summary(amount: float, years: float, rate: float, insurance: float, fees: float) -> dict:
    n = int(round(years * 12))
    if n <= 0:
        raise CalcError("La durée doit être positive.")
    plan = C.loan_plan(amount, rate, n)
    ins_m = amount * insurance / 100.0 / 12.0
    total_ins = ins_m * n
    return {
        'n': n, 'plan': plan, 'ins_m': ins_m, 'total_ins': total_ins,
        'monthly': plan.payment + ins_m, 'cost': plan.total_interest + total_ins + fees,
        'apr': C.loan_apr(amount - fees, plan.payment + ins_m, n),
    }


def calc_loan(v: Dict[str, Any]) -> Result:
    _need(v, 'amount', 'rate', 'years')
    n_extra = int(v.get('extra_months') or 0)
    total_years = v['years'] + n_extra / 12.0
    s = _loan_summary(v['amount'], total_years, v['rate'], v.get('insurance') or 0.0, v.get('fees') or 0.0)
    plan = s['plan']
    r = Result()
    r.metrics = [
        Metric("Mensualité totale", s['monthly'], 'money', f"dont assurance {s['ins_m']:,.2f}".replace(',', ' ')
               if s['ins_m'] else "hors assurance", big=True),
        Metric("Mensualité hors assurance", plan.payment, 'money'),
        Metric("Intérêts totaux", plan.total_interest, 'money',
               f"{plan.total_interest / v['amount'] * 100:.1f} % du capital".replace('.', ','), 'bad'),
        Metric("Assurance totale", s['total_ins'], 'money'),
        Metric("Coût total du crédit", s['cost'], 'money', "intérêts + assurance + frais", 'bad', big=True),
        Metric("TAEG estimé", s['apr'], 'pct', "assurance et frais inclus"),
        Metric("Total remboursé", plan.payment * s['n'] + s['total_ins'] + (v.get('fees') or 0), 'money',
               f"sur {s['n']} mois"),
    ]
    bal = plan.balances
    cum_interest = [plan.payment * m - (v['amount'] - bal[m]) for m in range(len(bal))]
    step = max(1, len(bal) // 240)
    r.series = [
        {'name': "Capital restant dû", 'color': 'accent', 'points': _curve(bal, step), 'width': 3},
        {'name': "Intérêts cumulés", 'color': 'danger', 'points': _curve(cum_interest, step), 'width': 2},
    ]
    r.table = {'title': "Tableau d'amortissement par année",
               'headers': ["Année", "Capital remboursé", "Intérêts", "Capital restant"],
               'formats': ['text', 'money', 'money', 'money'],
               'rows': [[y.year, y.principal, y.interest, y.balance] for y in plan.years]}
    r.notes = ["Mensualité constante ; assurance calculée sur le capital initial (cas courant des banques)."]
    return r


def calc_borrowing(v: Dict[str, Any]) -> Result:
    _need(v, 'income', 'max_ratio', 'rate', 'years')
    n = int(round(v['years'] * 12))
    max_total = v['income'] * v['max_ratio'] / 100.0 - (v.get('other') or 0.0)
    r = Result()
    if max_total <= 0:
        r.metrics = [Metric("Capacité d'emprunt", 0.0, 'money', "vos charges dépassent le taux d'endettement", 'bad', big=True)]
        return r
    ins = v.get('insurance') or 0.0
    amount = C.borrowable_amount(max_total, v['rate'], n, ins)
    payment = loan_payment(amount, v['rate'], n)
    interest = payment * n - amount
    r.metrics = [
        Metric("Capacité d'emprunt", amount, 'money', f"sur {v['years']:g} ans à {v['rate']:g} %".replace('.', ','),
               'good', big=True),
        Metric("Mensualité maximale", max_total, 'money', f"{v['max_ratio']:g} % des revenus".replace('.', ',')),
        Metric("Mensualité hors assurance", payment, 'money', f"assurance {max_total - payment:,.0f}".replace(',', ' ')),
        Metric("Budget d'achat avec apport", amount + (v.get('down_payment') or 0.0), 'money',
               "emprunt + apport (hors frais de notaire)", big=True),
        Metric("Intérêts totaux", interest, 'money', tone='bad'),
    ]
    # sensibilité à la durée
    rows = []
    for years in (10, 15, 20, 25):
        a = C.borrowable_amount(max_total, v['rate'], years * 12, ins)
        rows.append([f"{years} ans", a, max_total])
    r.table = {'title': "Selon la durée", 'headers': ["Durée", "Capacité d'emprunt", "Mensualité max"],
               'formats': ['text', 'money', 'money'], 'rows': rows}
    r.notes = ["Le seuil de 35 % d'endettement est la référence courante des banques (assurance incluse)."]
    return r


def calc_prepay(v: Dict[str, Any]) -> Result:
    _need(v, 'amount', 'rate', 'years', 'elapsed', 'prepay')
    n = int(round(v['years'] * 12))
    k = int(v['elapsed'])
    if not (0 <= k < n):
        raise CalcError("Les mois écoulés doivent être inférieurs à la durée du prêt.")
    plan = C.loan_plan(v['amount'], v['rate'], n)
    balance = plan.balances[k]
    if v['prepay'] > balance:
        raise CalcError(f"Le remboursement dépasse le capital restant dû ({balance:,.0f}).".replace(',', ' '))
    remaining = n - k
    old_interest = plan.payment * remaining - balance
    new_balance = balance - v['prepay']
    penalty = v['prepay'] * (v.get('penalty') or 0.0) / 100.0
    if v.get('option') == 'payment':
        new_pmt = loan_payment(new_balance, v['rate'], remaining)
        new_months = float(remaining)
        new_interest = new_pmt * remaining - new_balance
    else:
        new_pmt = plan.payment
        new_months = C.months_to_repay(new_balance, plan.payment, v['rate']) or 0.0
        new_interest = new_pmt * new_months - new_balance
    saved = old_interest - new_interest - penalty
    r = Result()
    r.metrics = [
        Metric("Intérêts économisés (nets)", saved, 'money', "après pénalité éventuelle", 'good', big=True),
        Metric("Capital restant dû avant", balance, 'money', f"après {k} mois"),
        Metric("Capital restant dû après", new_balance, 'money'),
        Metric("Nouvelle mensualité", new_pmt, 'money',
               "durée conservée" if v.get('option') == 'payment' else "mensualité conservée", big=True),
        Metric("Mois restants", new_months, 'number', f"au lieu de {remaining}"),
        Metric("Pénalité de remboursement", penalty, 'money', tone='bad' if penalty else 'neutral'),
    ]
    r.notes = ["Les indemnités de remboursement anticipé sont plafonnées par la loi pour un prêt immobilier "
               "(6 mois d'intérêts ou 3 % du capital restant) : vérifiez votre contrat."]
    return r


def calc_loan_compare(v: Dict[str, Any]) -> Result:
    _need(v, 'amount', 'years_a', 'rate_a', 'years_b', 'rate_b')
    a = _loan_summary(v['amount'], v['years_a'], v['rate_a'], v.get('ins_a') or 0.0, v.get('fees_a') or 0.0)
    b = _loan_summary(v['amount'], v['years_b'], v['rate_b'], v.get('ins_b') or 0.0, v.get('fees_b') or 0.0)
    diff = a['cost'] - b['cost']
    r = Result()
    r.metrics = [
        Metric("Offre A — mensualité", a['monthly'], 'money', f"{a['n']} mois"),
        Metric("Offre B — mensualité", b['monthly'], 'money', f"{b['n']} mois"),
        Metric("Offre A — coût total", a['cost'], 'money', f"TAEG {a['apr']:.2f} %".replace('.', ',') if a['apr'] else ''),
        Metric("Offre B — coût total", b['cost'], 'money', f"TAEG {b['apr']:.2f} %".replace('.', ',') if b['apr'] else ''),
        Metric("Écart de coût", abs(diff), 'money',
               ("l'offre B est moins chère" if diff > 0 else "l'offre A est moins chère" if diff < 0 else "identiques"),
               'good', big=True),
        Metric("Écart de mensualité", abs(a['monthly'] - b['monthly']), 'money',
               "B plus chère par mois" if b['monthly'] > a['monthly'] else "A plus chère par mois"),
    ]
    step_a, step_b = max(1, a['n'] // 200), max(1, b['n'] // 200)
    r.series = [
        {'name': "Capital restant — A", 'color': 'accent', 'points': _curve(a['plan'].balances, step_a), 'width': 3},
        {'name': "Capital restant — B", 'color': 'warning', 'points': _curve(b['plan'].balances, step_b), 'width': 3},
    ]
    return r


# ----------------------------------------------------------------------
# Épargne et placements
# ----------------------------------------------------------------------
DCA_PRESETS = {
    "Personnalisé": {},
    "MSCI World (actions mondiales)": {'ret': 7.0, 'fee': 0.2},
    "S&P 500 (actions américaines)": {'ret': 8.0, 'fee': 0.1},
    "Marchés émergents": {'ret': 6.0, 'fee': 0.25},
    "Obligations (zone euro)": {'ret': 3.0, 'fee': 0.2},
    "Or": {'ret': 4.0, 'fee': 0.4},
    "Épargne sans risque": {'ret': 2.0, 'fee': 0.0},
}


def calc_dca(v: Dict[str, Any]) -> Result:
    _need(v, 'monthly', 'years', 'ret')
    initial, years, ret = v.get('initial') or 0.0, v['years'], v['ret']
    fee, growth_c = v.get('fee') or 0.0, v.get('contrib_growth') or 0.0
    inflation, tax = v.get('inflation') or 0.0, v.get('tax') or 0.0
    at_start = v.get('timing') == 'start'
    central = C.compound_growth(initial, v['monthly'], ret, years, fee, growth_c, at_start)
    low = C.compound_growth(initial, v['monthly'], max(ret - 2, -50), years, fee, growth_c, at_start)
    high = C.compound_growth(initial, v['monthly'], ret + 2, years, fee, growth_c, at_start)
    n = len(central.values) - 1
    real_final = central.final / (1 + inflation / 100.0) ** years
    gains = central.gains
    tax_due = max(0.0, gains) * tax / 100.0
    # année où les gains dépassent le total versé
    crossover = next((m / 12 for m in range(n + 1) if central.values[m] - central.paid[m] > central.paid[m] > 0), None)
    r = Result()
    r.metrics = [
        Metric("Capital final", central.final, 'money', f"après {years:g} ans à {ret - fee:.2f} % net".replace('.', ','),
               'good', big=True),
        Metric("Total versé", central.total_paid, 'money', "capital initial + versements"),
        Metric("Gains", gains, 'money',
               f"+{gains / central.total_paid * 100:.0f} % du versé".replace('.', ',') if central.total_paid else '',
               'good', big=True),
        Metric("Multiple du capital investi", central.final / central.total_paid if central.total_paid else 0, 'multiple'),
        Metric("Valeur en euros constants", real_final, 'money', f"inflation {inflation:g} %/an".replace('.', ',')),
        Metric("Scénario prudent / optimiste", f"{low.final:,.0f} — {high.final:,.0f}".replace(',', ' '), 'text',
               "rendement −2 / +2 points"),
    ]
    if tax:
        r.metrics.append(Metric("Capital après impôt", central.final - tax_due, 'money',
                                f"impôt sur les gains {tax:g} %".replace('.', ',')))
    r.metrics.append(Metric("Gains supérieurs aux versements", f"après {crossover:.1f} ans".replace('.', ',')
                            if crossover else "—", 'text', "moment où l'effet « boule de neige » domine"))
    step = max(1, n // 240)
    r.series = [
        {'name': "Scénario central", 'color': 'accent', 'points': _curve(central.values, step), 'width': 3},
        {'name': "Prudent", 'color': 'muted', 'points': _curve(low.values, step), 'width': 1},
        {'name': "Optimiste", 'color': 'warning', 'points': _curve(high.values, step), 'width': 1},
        {'name': "Total versé", 'color': 'success', 'points': _curve(central.paid, step), 'width': 2},
    ]
    rows = []
    for y in range(1, int(round(years)) + 1):
        m = min(y * 12, n)
        rows.append([y, central.paid[m], central.values[m], central.values[m] - central.paid[m],
                     central.values[m] / (1 + inflation / 100.0) ** y])
    r.table = {'title': "Évolution année par année",
               'headers': ["Année", "Total versé", "Valeur", "Gains", "Valeur (€ constants)"],
               'formats': ['text', 'money', 'money', 'money', 'money'], 'rows': rows}
    r.notes = ["Les rendements sont des hypothèses, pas des prévisions : les marchés fluctuent. "
               "Rendement net = rendement − frais annuels."]
    return r


def calc_savings_goal(v: Dict[str, Any]) -> Result:
    _need(v, 'target', 'ret')
    current = v.get('current') or 0.0
    r = Result()
    if v.get('mode') == 'years':
        _need(v, 'monthly')
        months = months_to_target(current, v['target'], v['monthly'], v['ret'])
        if months is None:
            raise CalcError("Objectif inatteignable en 80 ans avec ces paramètres.")
        monthly, years = v['monthly'], months / 12.0
        r.metrics = [Metric("Durée nécessaire", years, 'years', f"soit {months} mois", 'good', big=True)]
    else:
        _need(v, 'years')
        months = int(round(v['years'] * 12))
        monthly = required_monthly(current, v['target'], months, v['ret'])
        years = v['years']
        r.metrics = [Metric("Versement mensuel nécessaire", monthly, 'money', f"pendant {years:g} ans", 'good', big=True)]
    growth = C.compound_growth(current, monthly, v['ret'], years)
    r.metrics += [
        Metric("Total versé", growth.total_paid, 'money', "capital actuel + versements"),
        Metric("Gains attendus", growth.gains, 'money', f"à {v['ret']:g} %/an".replace('.', ',')),
        Metric("Capital visé", v['target'], 'money'),
    ]
    step = max(1, (len(growth.values) - 1) // 240)
    r.series = [
        {'name': "Capital", 'color': 'accent', 'points': _curve(growth.values, step), 'width': 3},
        {'name': "Total versé", 'color': 'success', 'points': _curve(growth.paid, step), 'width': 2},
        {'name': "Objectif", 'color': 'warning', 'points': [(date.today(), v['target']), (add_months(date.today(), len(growth.values) - 1), v['target'])], 'width': 1},
    ]
    return r


def calc_cagr(v: Dict[str, Any]) -> Result:
    _need(v, 'initial', 'final', 'years')
    rate = C.cagr(v['initial'], v['final'], v['years'])
    if rate is None:
        raise CalcError("Les montants et la durée doivent être positifs.")
    total = (v['final'] / v['initial'] - 1) * 100
    r = Result()
    r.metrics = [
        Metric("Rendement annualisé (CAGR)", rate, 'pct', "rendement annuel moyen composé", 'good' if rate >= 0 else 'bad', big=True),
        Metric("Rendement total", total, 'pct', f"sur {v['years']:g} ans".replace('.', ',')),
        Metric("Multiple", v['final'] / v['initial'], 'multiple'),
        Metric("Gain moyen par an", (v['final'] - v['initial']) / v['years'], 'money', "en montant, sans composer"),
    ]
    points = [(add_months(date.today(), int(m)), v['initial'] * (1 + rate / 100) ** (m / 12))
              for m in range(0, int(v['years'] * 12) + 1, max(1, int(v['years'] * 12) // 120))]
    r.series = [{'name': "Trajectoire à rendement constant", 'color': 'accent', 'points': points, 'width': 3}]
    r.notes = ["Le CAGR lisse la trajectoire : il ne tient pas compte des versements ou retraits intermédiaires "
               "(utilisez « VAN et TRI » pour des flux)."]
    return r


def calc_fees(v: Dict[str, Any]) -> Result:
    _need(v, 'monthly', 'years', 'ret', 'fee_a', 'fee_b')
    initial = v.get('initial') or 0.0
    free = C.compound_growth(initial, v['monthly'], v['ret'], v['years'])
    a = C.compound_growth(initial, v['monthly'], v['ret'], v['years'], v['fee_a'])
    b = C.compound_growth(initial, v['monthly'], v['ret'], v['years'], v['fee_b'])
    lost = a.final - b.final
    r = Result()
    r.metrics = [
        Metric("Capital sans frais", free.final, 'money', big=False),
        Metric(f"Option A ({v['fee_a']:g} %/an)".replace('.', ','), a.final, 'money', big=True),
        Metric(f"Option B ({v['fee_b']:g} %/an)".replace('.', ','), b.final, 'money', big=True),
        Metric("Coût de la différence de frais", lost, 'money',
               f"{lost / a.final * 100:.0f} % du capital de A".replace('.', ',') if a.final else '', 'bad'),
        Metric("Frais cumulés de B", free.final - b.final, 'money', "par rapport à un placement sans frais", 'bad'),
        Metric("Total versé", a.total_paid, 'money'),
    ]
    step = max(1, (len(a.values) - 1) // 240)
    r.series = [
        {'name': "Sans frais", 'color': 'muted', 'points': _curve(free.values, step), 'width': 1},
        {'name': "Option A", 'color': 'accent', 'points': _curve(a.values, step), 'width': 3},
        {'name': "Option B", 'color': 'danger', 'points': _curve(b.values, step), 'width': 3},
    ]
    return r


def calc_real_return(v: Dict[str, Any]) -> Result:
    _need(v, 'amount', 'years', 'inflation', 'nominal')
    real = C.real_rate(v['nominal'], v['inflation'])
    nominal_final = v['amount'] * (1 + v['nominal'] / 100.0) ** v['years']
    real_final = nominal_final / (1 + v['inflation'] / 100.0) ** v['years']
    idle = v['amount'] / (1 + v['inflation'] / 100.0) ** v['years']
    needed = v['amount'] * (1 + v['inflation'] / 100.0) ** v['years']
    r = Result()
    r.metrics = [
        Metric("Rendement réel", real, 'pct', f"{v['nominal']:g} % nominal − {v['inflation']:g} % d'inflation".replace('.', ','),
               'good' if real >= 0 else 'bad', big=True),
        Metric("Valeur finale (nominale)", nominal_final, 'money', f"après {v['years']:g} ans".replace('.', ',')),
        Metric("Valeur finale (€ constants)", real_final, 'money', "pouvoir d'achat d'aujourd'hui", big=True),
        Metric("Pouvoir d'achat sans placement", idle, 'money', "l'argent qui dort perd de la valeur", 'bad'),
        Metric("Montant équivalent dans le futur", needed, 'money', "pour acheter la même chose"),
    ]
    points_n = [(add_months(date.today(), m), v['amount'] * (1 + v['nominal'] / 100) ** (m / 12))
                for m in range(0, int(v['years'] * 12) + 1, max(1, int(v['years'] * 12) // 120))]
    points_r = [(d, val / (1 + v['inflation'] / 100) ** (i * max(1, int(v['years'] * 12) // 120) / 12))
                for i, (d, val) in enumerate(points_n)]
    r.series = [{'name': "Valeur nominale", 'color': 'accent', 'points': points_n, 'width': 3},
                {'name': "Valeur en € constants", 'color': 'success', 'points': points_r, 'width': 3}]
    return r


def calc_rule72(v: Dict[str, Any]) -> Result:
    if v.get('rate') is None and v.get('years') is None:
        raise CalcError("Renseignez un rendement annuel ou une durée.")
    r = Result()
    if v.get('rate') is not None:
        if v['rate'] <= 0:
            raise CalcError("Le rendement doit être positif.")
        exact = C.years_to_multiply(v['rate'], 2)
        r.metrics += [
            Metric("Temps pour doubler", exact, 'years', f"règle des 72 : {72 / v['rate']:.1f} ans".replace('.', ','),
                   'good', big=True),
            Metric("Temps pour tripler", C.years_to_multiply(v['rate'], 3), 'years'),
            Metric("Temps pour multiplier par 10", C.years_to_multiply(v['rate'], 10), 'years'),
        ]
    if v.get('years') is not None and v['years'] > 0:
        r.metrics += [
            Metric(f"Rendement pour doubler en {v['years']:g} ans".replace('.', ','), C.rate_to_multiply(v['years'], 2), 'pct', big=True),
            Metric(f"Rendement pour tripler en {v['years']:g} ans".replace('.', ','), C.rate_to_multiply(v['years'], 3), 'pct'),
        ]
    r.notes = ["La règle des 72 : années pour doubler ≈ 72 / rendement annuel en %."]
    return r


def _parse_flows(text: str) -> List[Tuple[float, float]]:
    flows = []
    for n, line in enumerate((text or '').splitlines(), 1):
        if not line.strip():
            continue
        parts = [p for p in line.replace(';', ' ').replace('\t', ' ').split() if p]
        if len(parts) != 2:
            raise CalcError(f"Ligne {n} : écrivez « année ; montant » (ex. 1 ; 2500).")
        try:
            year = float(parts[0].replace(',', '.'))
            amount = float(parts[1].replace(',', '.'))
        except ValueError:
            raise CalcError(f"Ligne {n} : nombres invalides.")
        flows.append((year, amount))
    if len(flows) < 2:
        raise CalcError("Saisissez au moins deux flux (un investissement négatif puis des gains positifs).")
    return sorted(flows)


def calc_npv_irr(v: Dict[str, Any]) -> Result:
    _need(v, 'rate')
    flows = _parse_flows(v.get('flows', ''))
    value = C.npv(v['rate'], flows)
    rate = C.irr(flows)
    cum, payback = 0.0, None
    for year, amount in flows:
        cum += amount
        if cum >= 0 and payback is None and year > flows[0][0]:
            payback = year
    r = Result()
    r.metrics = [
        Metric("VAN (valeur actuelle nette)", value, 'money', f"actualisée à {v['rate']:g} %".replace('.', ','),
               'good' if value >= 0 else 'bad', big=True),
        Metric("TRI (taux de rendement interne)", rate, 'pct', "taux qui annule la VAN", big=True),
        Metric("Somme des flux", sum(a for _, a in flows), 'money'),
        Metric("Délai de récupération", f"année {payback:g}".replace('.', ',') if payback is not None else "non récupéré", 'text'),
    ]
    r.table = {'title': "Flux actualisés", 'headers': ["Année", "Flux", "Valeur actualisée"],
               'formats': ['text', 'money', 'money'],
               'rows': [[f"{y:g}", a, a / (1 + v['rate'] / 100.0) ** y] for y, a in flows]}
    return r


# ----------------------------------------------------------------------
# Indépendance financière et retraits
# ----------------------------------------------------------------------
def calc_fire(v: Dict[str, Any]) -> Result:
    _need(v, 'expenses', 'withdraw_rate', 'ret')
    current = v.get('current') or 0.0
    monthly = v.get('monthly') or 0.0
    inflation = v.get('inflation') or 0.0
    target = v['expenses'] / (v['withdraw_rate'] / 100.0)
    real = C.real_rate(v['ret'], inflation)
    months = months_to_target(current, target, monthly, real)
    r = Result()
    sustainable = current * v['withdraw_rate'] / 100.0 / 12.0
    r.metrics = [
        Metric("Capital nécessaire", target, 'money', f"{v['expenses']:,.0f} / an ÷ {v['withdraw_rate']:g} %".replace(',', ' ').replace('.', ','), big=True),
        Metric("Déjà atteint", current / target * 100 if target else 0, 'pct', "de l'objectif"),
        Metric("Années avant l'indépendance", months / 12.0 if months is not None else None, 'years',
               "en euros constants (inflation déduite)" if months is not None else "inatteignable en 80 ans", 'good', big=True),
        Metric("Date estimée", add_months(date.today(), months).strftime('%m/%Y') if months is not None else "—", 'text'),
        Metric("Rente mensuelle soutenable aujourd'hui", sustainable, 'money', f"{v['withdraw_rate']:g} % de votre capital".replace('.', ',')),
        Metric("Rendement réel utilisé", real, 'pct', f"{v['ret']:g} % − {inflation:g} % d'inflation".replace('.', ',')),
    ]
    horizon = min((months or 0) + 24, 12 * 60) if months is not None else 12 * 40
    growth = C.compound_growth(current, monthly, real, horizon / 12.0)
    step = max(1, horizon // 240)
    r.series = [
        {'name': "Capital (€ constants)", 'color': 'accent', 'points': _curve(growth.values, step), 'width': 3},
        {'name': "Capital nécessaire", 'color': 'warning', 'points': [(date.today(), target), (add_months(date.today(), horizon), target)], 'width': 1},
    ]
    r.notes = ["Règle des 4 % : retirer 4 % du capital par an a historiquement tenu ~30 ans ; "
               "pour une retraite plus longue, un taux plus bas est plus prudent."]
    return r


def calc_withdrawal(v: Dict[str, Any]) -> Result:
    _need(v, 'capital', 'ret')
    idx = v.get('indexation') or 0.0
    r = Result()
    if v.get('mode') == 'sustainable':
        _need(v, 'years')
        monthly = C.sustainable_withdrawal(v['capital'], v['ret'], v['years'], idx)
        months_left, balances = C.decumulation(v['capital'], monthly, v['ret'], idx, int(v['years']) + 1)
        r.metrics = [
            Metric("Retrait mensuel soutenable", monthly, 'money', f"pendant {v['years']:g} ans, indexé de {idx:g} %/an".replace('.', ','),
                   'good', big=True),
            Metric("Retrait annuel", monthly * 12, 'money'),
            Metric("Taux de retrait initial", monthly * 12 / v['capital'] * 100, 'pct', "du capital par an"),
        ]
    else:
        _need(v, 'monthly')
        months_left, balances = C.decumulation(v['capital'], v['monthly'], v['ret'], idx)
        r.metrics = [
            Metric("Durée du capital", months_left / 12.0 if months_left else None, 'years',
                   "épuisé" if months_left else "le capital dure plus de 100 ans (retraits couverts par le rendement)",
                   'bad' if months_left and months_left < 240 else 'good', big=True),
            Metric("Retrait annuel", v['monthly'] * 12, 'money'),
            Metric("Taux de retrait initial", v['monthly'] * 12 / v['capital'] * 100, 'pct', "du capital par an"),
            Metric("Capital restant après 20 ans", balances[240] if len(balances) > 240 else 0.0, 'money'),
        ]
    step = max(1, len(balances) // 240)
    r.series = [{'name': "Capital restant", 'color': 'accent', 'points': _curve(balances, step), 'width': 3}]
    return r


# ----------------------------------------------------------------------
# Immobilier
# ----------------------------------------------------------------------
def calc_rental(v: Dict[str, Any]) -> Result:
    _need(v, 'price', 'rent', 'down_payment', 'rate', 'years')
    notary = v['price'] * (v.get('notary') if v.get('notary') is not None else 8.0) / 100.0
    total_cost = v['price'] + notary + (v.get('works') or 0.0)
    annual_rent = v['rent'] * 12
    vacancy = annual_rent * (v.get('vacancy') or 0.0) / 100.0
    management = (annual_rent - vacancy) * (v.get('management') or 0.0) / 100.0
    charges = (v.get('property_tax') or 0.0) + (v.get('copro') or 0.0) + (v.get('pno') or 0.0)
    net_rent = annual_rent - vacancy - management - charges
    borrowed = max(0.0, total_cost - v['down_payment'])
    n = int(round(v['years'] * 12))
    plan = C.loan_plan(borrowed, v['rate'], n) if borrowed > 0 else None
    pmt = plan.payment if plan else 0.0
    ins_m = borrowed * (v.get('loan_ins') or 0.0) / 100.0 / 12.0
    interest_y1 = plan.years[0].interest if plan and plan.years else 0.0
    taxable = max(0.0, net_rent - interest_y1)
    tax = taxable * (v.get('tax') or 0.0) / 100.0
    cashflow_before = net_rent / 12.0 - pmt - ins_m
    cashflow_after = (net_rent - tax) / 12.0 - pmt - ins_m
    invested = v['down_payment']
    r = Result()
    r.metrics = [
        Metric("Rendement brut", annual_rent / v['price'] * 100, 'pct', "loyers annuels / prix d'achat", big=True),
        Metric("Rendement brut (frais inclus)", annual_rent / total_cost * 100, 'pct', "prix + notaire + travaux"),
        Metric("Rendement net de charges", net_rent / total_cost * 100, 'pct', "après vacance, charges, gestion", big=True),
        Metric("Rendement net-net", (net_rent - tax) / total_cost * 100, 'pct', "après impôt estimé"),
        Metric("Coût total du projet", total_cost, 'money', f"dont notaire {notary:,.0f}".replace(',', ' ')),
        Metric("Mensualité (crédit + assurance)", pmt + ins_m, 'money', f"emprunt {borrowed:,.0f}".replace(',', ' ')),
        Metric("Cash-flow mensuel avant impôt", cashflow_before, 'money', tone='good' if cashflow_before >= 0 else 'bad', big=True),
        Metric("Cash-flow mensuel après impôt", cashflow_after, 'money', "effort d'épargne si négatif",
               'good' if cashflow_after >= 0 else 'bad'),
        Metric("Rentabilité sur apport", cashflow_after * 12 / invested * 100 if invested > 0 else None, 'pct',
               "cash-flow annuel / apport"),
        Metric("Loyers pour rembourser le prix", v['price'] / annual_rent, 'years', "prix / loyers annuels"),
    ]
    if plan:
        r.table = {'title': "Crédit par année", 'headers': ["Année", "Capital remboursé", "Intérêts", "Capital restant"],
                   'formats': ['text', 'money', 'money', 'money'],
                   'rows': [[y.year, y.principal, y.interest, y.balance] for y in plan.years]}
    r.notes = ["Estimation simplifiée : l'impôt est appliqué au taux saisi sur (loyers nets − intérêts de la première "
               "année). Selon votre régime (micro-foncier, réel, LMNP) le résultat réel diffère."]
    return r


def calc_rent_vs_buy(v: Dict[str, Any]) -> Result:
    _need(v, 'price', 'down_payment', 'rate', 'years', 'rent', 'horizon')
    notary = v['price'] * (v.get('notary') if v.get('notary') is not None else 7.5) / 100.0
    borrowed = max(0.0, v['price'] + notary - v['down_payment'])
    n = int(round(v['years'] * 12))
    horizon = int(round(v['horizon'] * 12))
    plan = C.loan_plan(borrowed, v['rate'], n) if borrowed > 0 else None
    pmt = plan.payment if plan else 0.0
    ins_m = borrowed * (v.get('loan_ins') or 0.0) / 100.0 / 12.0
    upkeep = v['price'] * (v.get('maintenance') or 0.0) / 100.0 / 12.0 + (v.get('property_tax') or 0.0) / 12.0
    appreciation = v.get('appreciation') or 0.0
    rm = C.monthly_rate(v.get('invest_return') or 0.0) if hasattr(C, 'monthly_rate') else 0.0
    selling = (v.get('selling') if v.get('selling') is not None else 5.0) / 100.0
    owner_cash, renter = 0.0, v['down_payment'] + notary    # le locataire place l'apport et les frais évités
    owner_pts, renter_pts = [], []
    for m in range(horizon + 1):
        if m > 0:
            rent = v['rent'] * (1 + (v.get('rent_growth') or 0.0) / 100.0) ** ((m - 1) // 12)
            own_cost = (pmt + ins_m if m <= n else 0.0) + upkeep
            diff = own_cost - rent                       # > 0 : le locataire place la différence
            owner_cash = owner_cash * (1 + rm) + max(0.0, -diff)
            renter = renter * (1 + rm) + max(0.0, diff)
        home = v['price'] * (1 + appreciation / 100.0) ** (m / 12.0)
        loan_left = plan.balances[min(m, n)] if plan else 0.0
        owner_net = home * (1 - selling) - loan_left + owner_cash
        owner_pts.append(owner_net)
        renter_pts.append(renter)
    diff_end = owner_pts[-1] - renter_pts[-1]
    r = Result()
    r.metrics = [
        Metric("Patrimoine du propriétaire", owner_pts[-1], 'money', f"dans {v['horizon']:g} ans, après frais de vente".replace('.', ','), big=True),
        Metric("Patrimoine du locataire", renter_pts[-1], 'money', "apport et économies placés", big=True),
        Metric("Avantage", abs(diff_end), 'money', "acheter est gagnant" if diff_end > 0 else "louer est gagnant", 'good' if diff_end > 0 else 'bad'),
        Metric("Coût mensuel du propriétaire", pmt + ins_m + upkeep, 'money', "crédit + assurance + entretien + taxe"),
        Metric("Loyer initial", v['rent'], 'money'),
    ]
    step = max(1, horizon // 240)
    r.series = [
        {'name': "Propriétaire", 'color': 'accent', 'points': _curve(owner_pts, step), 'width': 3},
        {'name': "Locataire", 'color': 'warning', 'points': _curve(renter_pts, step), 'width': 3},
    ]
    r.notes = ["Modèle simplifié : le locataire place l'apport et la différence de coût mensuel ; le propriétaire "
               "paie entretien et taxe foncière et revend avec frais. Le résultat dépend surtout de la hausse du "
               "prix du bien et du rendement de vos placements."]
    return r


# ----------------------------------------------------------------------
# Obligations et fiscalité
# ----------------------------------------------------------------------
def calc_bond(v: Dict[str, Any]) -> Result:
    _need(v, 'face', 'price', 'coupon', 'years')
    freq = int(v.get('freq') or 1)
    today = date.today()
    maturity = add_months(today, int(round(v['years'] * 12)))
    flows = bond_flows(v['price'], v['face'], v['coupon'], freq, today, maturity)
    ytm = bond_ytm(v['price'], v['face'], v['coupon'], freq, today, maturity)
    coupons = sum(a for _, a in flows[1:-1])
    r = Result()
    r.metrics = [
        Metric("Rendement à l'échéance (YTM)", ytm * 100 if ytm is not None else None, 'pct', "coupons réinvestis au même taux", 'good', big=True),
        Metric("Rendement courant", v['face'] * v['coupon'] / 100.0 / v['price'] * 100, 'pct', "coupon annuel / prix payé"),
        Metric("Prix en % du nominal", v['price'] / v['face'] * 100, 'pct', "sous 100 % : achat avec décote"),
        Metric("Coupons totaux", coupons, 'money'),
        Metric("Plus-value à l'échéance", v['face'] - v['price'], 'money', "nominal − prix payé", 'good' if v['face'] >= v['price'] else 'bad'),
        Metric("Gain total", coupons + v['face'] - v['price'], 'money', big=True),
    ]
    r.table = {'title': "Flux de l'obligation", 'headers': ["Date", "Flux"], 'formats': ['text', 'money'],
               'rows': [[d.strftime('%d/%m/%Y'), a] for d, a in flows[:60]]}
    return r


TAX_PRESETS = {
    "Compte-titres / crypto (PFU 31,4 %)": {'ir': 12.8, 'ps': 18.6, 'abatement': 0},
    "PEA après 5 ans (18,6 %)": {'ir': 0.0, 'ps': 18.6, 'abatement': 0},
    "Assurance-vie après 8 ans (7,5 % + 17,2 %)": {'ir': 7.5, 'ps': 17.2, 'abatement': 4600},
    "Assurance-vie avant 8 ans (12,8 % + 17,2 %)": {'ir': 12.8, 'ps': 17.2, 'abatement': 0},
    "Personnalisé": {},
}


def calc_tax(v: Dict[str, Any]) -> Result:
    _need(v, 'invested', 'final', 'ir', 'ps')
    gain = v['final'] - v['invested']
    r = Result()
    if gain <= 0:
        r.metrics = [Metric("Plus-value", gain, 'money', "aucune imposition sur une moins-value", 'bad', big=True),
                     Metric("Valeur nette", v['final'], 'money')]
        return r
    abatement = v.get('abatement') or 0.0
    ir = max(0.0, gain - abatement) * v['ir'] / 100.0
    ps = gain * v['ps'] / 100.0
    r.metrics = [
        Metric("Plus-value brute", gain, 'money', big=True),
        Metric("Impôt sur le revenu", ir, 'money', f"{v['ir']:g} % après abattement de {abatement:,.0f}".replace(',', ' ').replace('.', ','), 'bad'),
        Metric("Prélèvements sociaux", ps, 'money', f"{v['ps']:g} %".replace('.', ','), 'bad'),
        Metric("Impôt total", ir + ps, 'money', f"taux effectif {(ir + ps) / gain * 100:.1f} %".replace('.', ','), 'bad', big=True),
        Metric("Plus-value nette", gain - ir - ps, 'money', tone='good', big=True),
        Metric("Valeur nette après impôt", v['final'] - ir - ps, 'money'),
    ]
    r.notes = ["Taux 2026 à vérifier et modifiables. Simplifications : pas de moins-values reportables, "
               "pas de barème progressif ni de plafonds propres à chaque situation."]
    return r


# ----------------------------------------------------------------------
# Historique d'un ETF (réseau)
# ----------------------------------------------------------------------
def calc_etf_history(v: Dict[str, Any]) -> Result:
    import math
    _need(v, 'ticker', 'years')
    ticker = str(v['ticker']).strip().upper()
    if not ticker:
        raise CalcError("Saisissez un ticker (ex. IWDA.AS, CW8.PA, ^GSPC).")
    try:
        from Market.yfinance import get_price_history
    except Exception as e:
        raise CalcError(f"Module de prix indisponible : {e}")
    start = add_months(date.today(), -int(round(v['years'] * 12)) - 1).isoformat()
    data = get_price_history([ticker], start).get(ticker) or {}
    series = data.get('series')
    if not series or len(series) < 30:
        raise CalcError(data.get('error') or f"Historique insuffisant pour {ticker}.")
    dates = [date.fromisoformat(d) for d, _ in series]
    prices = [float(p) for _, p in series]
    years = (dates[-1] - dates[0]).days / 365.25
    rate = C.cagr(prices[0], prices[-1], years)
    returns = [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices))]
    mean = sum(returns) / len(returns)
    per_year = len(returns) / years
    vol = math.sqrt(sum((x - mean) ** 2 for x in returns) / max(1, len(returns) - 1)) * math.sqrt(per_year) * 100
    peak, worst = prices[0], 0.0
    for p in prices:
        peak = max(peak, p)
        worst = min(worst, p / peak - 1)
    by_year: Dict[int, List[float]] = {}
    for d, p in zip(dates, prices):
        by_year.setdefault(d.year, []).append(p)
    yearly = [(y, vals[-1] / vals[0] - 1) for y, vals in sorted(by_year.items()) if len(vals) > 20]
    r = Result()
    r.metrics = [
        Metric("Rendement annualisé passé", rate, 'pct', f"sur {years:.1f} ans, hors dividendes si distribution".replace('.', ','), 'good' if (rate or 0) >= 0 else 'bad', big=True),
        Metric("Rendement total", (prices[-1] / prices[0] - 1) * 100, 'pct'),
        Metric("Volatilité annualisée", vol, 'pct', "écart-type des rendements"),
        Metric("Perte maximale (drawdown)", worst * 100, 'pct', "plus forte baisse depuis un sommet", 'bad', big=True),
        Metric("Dernier cours", prices[-1], 'number', ticker),
    ]
    if yearly:
        best, low = max(yearly, key=lambda x: x[1]), min(yearly, key=lambda x: x[1])
        r.metrics += [Metric("Meilleure année", best[1] * 100, 'pct', str(best[0]), 'good'),
                      Metric("Pire année", low[1] * 100, 'pct', str(low[0]), 'bad')]
    step = max(1, len(prices) // 240)
    r.series = [{'name': f"{ticker} (base 100)", 'color': 'accent',
                 'points': [(dates[i], prices[i] / prices[0] * 100) for i in range(0, len(prices), step)], 'width': 3}]
    r.table = {'title': "Rendement par année civile", 'headers': ["Année", "Rendement"], 'formats': ['text', 'pct'],
               'rows': [[str(y), x * 100] for y, x in yearly]}
    r.notes = ["Les performances passées ne préjugent pas des performances futures. Un ETF capitalisant "
               "réinvestit ses dividendes dans le cours ; un ETF distribuant les verse en plus."]
    return r


# ----------------------------------------------------------------------
# Actions (boutons de la fiche)
# ----------------------------------------------------------------------
def run_action(action_id: str, values: Dict[str, Any], base_currency: str) -> Dict[str, Any]:
    """Exécute une action de formulaire (bloquant) ; renvoie les champs à mettre à jour"""
    if action_id == 'use_networth':
        from app.backend.networth import compute_networth
        nw = compute_networth(base_currency)
        return {'current': round(nw.net_worth, 2)}
    if action_id == 'fetch_cagr':
        ticker = str(values.get('ticker') or '').strip().upper()
        if not ticker:
            raise CalcError("Saisissez un ticker (ex. IWDA.AS) avant de charger son rendement passé.")
        result = calc_etf_history({'ticker': ticker, 'years': 10})
        cagr_metric = result.metrics[0]
        if cagr_metric.value is None:
            raise CalcError("Rendement indisponible pour ce ticker.")
        return {'ret': round(float(cagr_metric.value), 2)}
    raise CalcError("Action inconnue.")


# ----------------------------------------------------------------------
# Catalogue
# ----------------------------------------------------------------------
YEARS = Field
CATEGORIES = ["Crédit", "Épargne et placements", "Retraite et indépendance", "Immobilier", "Obligations et fiscalité"]

CALCULATORS: List[Calculator] = [
    Calculator('loan', "Crédit", "Crédit : mensualité et coût total",
               "Mensualité, intérêts, assurance, TAEG et tableau d'amortissement d'un prêt.",
               [Field('amount', "Montant emprunté", 'money', 200000, minimum=1),
                Field('rate', "Taux annuel hors assurance", 'percent', 3.5, minimum=0, maximum=30, suffix='%'),
                Field('years', "Durée", 'number', 20, minimum=0.5, maximum=50, suffix='ans'),
                Field('extra_months', "Mois supplémentaires", 'int', 0, minimum=0, maximum=11, required=False, suffix='mois'),
                Field('insurance', "Assurance (sur capital initial)", 'percent', 0.3, minimum=0, maximum=5,
                      required=False, suffix='%/an', help="Taux annuel de l'assurance emprunteur."),
                Field('fees', "Frais de dossier et garantie", 'money', 0, minimum=0, required=False)],
               calc_loan),
    Calculator('borrowing', "Crédit", "Capacité d'emprunt",
               "Combien pouvez-vous emprunter selon vos revenus et votre taux d'endettement.",
               [Field('income', "Revenus mensuels nets du foyer", 'money', 4000, minimum=1),
                Field('other', "Crédits et charges existants / mois", 'money', 0, minimum=0, required=False),
                Field('max_ratio', "Taux d'endettement maximal", 'percent', 35, minimum=1, maximum=60, suffix='%'),
                Field('rate', "Taux annuel hors assurance", 'percent', 3.5, minimum=0, maximum=30, suffix='%'),
                Field('years', "Durée", 'number', 20, minimum=1, maximum=40, suffix='ans'),
                Field('insurance', "Assurance (sur capital initial)", 'percent', 0.3, minimum=0, maximum=5, required=False, suffix='%/an'),
                Field('down_payment', "Apport personnel", 'money', 30000, minimum=0, required=False)],
               calc_borrowing),
    Calculator('prepay', "Crédit", "Remboursement anticipé",
               "Intérêts économisés en remboursant une partie du capital, en gardant la durée ou la mensualité.",
               [Field('amount', "Montant emprunté à l'origine", 'money', 200000, minimum=1),
                Field('rate', "Taux annuel", 'percent', 3.5, minimum=0, maximum=30, suffix='%'),
                Field('years', "Durée initiale", 'number', 20, minimum=1, maximum=50, suffix='ans'),
                Field('elapsed', "Mois déjà remboursés", 'int', 60, minimum=0, suffix='mois'),
                Field('prepay', "Montant remboursé par anticipation", 'money', 20000, minimum=1),
                Field('option', "Après le remboursement", 'choice', 'duration',
                      options=[('duration', "Garder la mensualité (durée réduite)"), ('payment', "Garder la durée (mensualité réduite)")]),
                Field('penalty', "Indemnité de remboursement", 'percent', 0, minimum=0, maximum=10, required=False, suffix='%')],
               calc_prepay),
    Calculator('loan_compare', "Crédit", "Comparer deux offres de prêt",
               "Mensualité, coût total et TAEG de deux offres pour un même montant.",
               [Field('amount', "Montant emprunté", 'money', 200000, minimum=1),
                Field('years_a', "Offre A : durée", 'number', 20, minimum=1, maximum=50, suffix='ans', group="Offre A"),
                Field('rate_a', "Offre A : taux", 'percent', 3.5, minimum=0, maximum=30, suffix='%'),
                Field('ins_a', "Offre A : assurance", 'percent', 0.3, minimum=0, maximum=5, required=False, suffix='%/an'),
                Field('fees_a', "Offre A : frais", 'money', 1500, minimum=0, required=False),
                Field('years_b', "Offre B : durée", 'number', 25, minimum=1, maximum=50, suffix='ans', group="Offre B"),
                Field('rate_b', "Offre B : taux", 'percent', 3.3, minimum=0, maximum=30, suffix='%'),
                Field('ins_b', "Offre B : assurance", 'percent', 0.2, minimum=0, maximum=5, required=False, suffix='%/an'),
                Field('fees_b', "Offre B : frais", 'money', 2500, minimum=0, required=False)],
               calc_loan_compare),
    Calculator('dca', "Épargne et placements", "Investissement mensuel (ETF…)",
               "Capital final en investissant chaque mois pendant des années, avec frais, inflation et scénarios.",
               [Field('preset', "Placement type (hypothèse modifiable)", 'choice', "Personnalisé",
                      options=[(k, k) for k in DCA_PRESETS]),
                Field('ticker', "Ticker pour le rendement passé", 'text', '', required=False,
                      help="Ex. IWDA.AS : le bouton ci-dessous charge son rendement annualisé passé depuis Yahoo."),
                Field('initial', "Capital de départ", 'money', 5000, minimum=0, required=False, group="Versements"),
                Field('monthly', "Versement mensuel", 'money', 500, minimum=0),
                Field('contrib_growth', "Hausse annuelle du versement", 'percent', 0, minimum=0, maximum=30, required=False, suffix='%'),
                Field('timing', "Versement", 'choice', 'end', options=[('end', "En fin de mois"), ('start', "En début de mois")]),
                Field('years', "Durée", 'number', 20, minimum=0.5, maximum=60, suffix='ans', group="Hypothèses"),
                Field('ret', "Rendement annuel brut", 'percent', 7, minimum=-50, maximum=50, suffix='%'),
                Field('fee', "Frais annuels (TER…)", 'percent', 0.2, minimum=0, maximum=10, required=False, suffix='%'),
                Field('inflation', "Inflation annuelle", 'percent', 2, minimum=0, maximum=30, required=False, suffix='%'),
                Field('tax', "Impôt sur les gains à la sortie", 'percent', 0, minimum=0, maximum=60, required=False, suffix='%')],
               calc_dca, presets=DCA_PRESETS, preset_field='preset',
               actions=[('fetch_cagr', "Charger le rendement passé du ticker")]),
    Calculator('savings_goal', "Épargne et placements", "Objectif d'épargne",
               "Versement mensuel nécessaire pour atteindre un capital, ou durée nécessaire.",
               [Field('mode', "Je veux calculer", 'choice', 'monthly',
                      options=[('monthly', "Le versement mensuel nécessaire"), ('years', "La durée nécessaire")]),
                Field('target', "Capital visé", 'money', 100000, minimum=1),
                Field('current', "Capital actuel", 'money', 5000, minimum=0, required=False),
                Field('ret', "Rendement annuel net", 'percent', 5, minimum=-50, maximum=50, suffix='%'),
                Field('years', "Durée (si calcul du versement)", 'number', 10, minimum=0.5, maximum=60, required=False, suffix='ans'),
                Field('monthly', "Versement mensuel (si calcul de la durée)", 'money', 500, minimum=0, required=False)],
               calc_savings_goal),
    Calculator('cagr', "Épargne et placements", "Rendement annualisé (CAGR)",
               "Rendement annuel moyen entre une valeur de départ et une valeur d'arrivée.",
               [Field('initial', "Valeur de départ", 'money', 10000, minimum=0.01),
                Field('final', "Valeur d'arrivée", 'money', 18000, minimum=0.01),
                Field('years', "Durée", 'number', 7, minimum=0.1, maximum=100, suffix='ans')],
               calc_cagr),
    Calculator('fees', "Épargne et placements", "Impact des frais",
               "Ce que coûtent, sur le long terme, deux niveaux de frais annuels (ETF contre fonds actif).",
               [Field('initial', "Capital de départ", 'money', 10000, minimum=0, required=False),
                Field('monthly', "Versement mensuel", 'money', 300, minimum=0),
                Field('years', "Durée", 'number', 30, minimum=1, maximum=60, suffix='ans'),
                Field('ret', "Rendement annuel brut", 'percent', 7, minimum=-50, maximum=50, suffix='%'),
                Field('fee_a', "Frais annuels — option A", 'percent', 0.2, minimum=0, maximum=10, suffix='%'),
                Field('fee_b', "Frais annuels — option B", 'percent', 1.8, minimum=0, maximum=10, suffix='%')],
               calc_fees),
    Calculator('real_return', "Épargne et placements", "Inflation et rendement réel",
               "Pouvoir d'achat futur d'un montant et rendement réel d'un placement.",
               [Field('amount', "Montant", 'money', 10000, minimum=0.01),
                Field('years', "Durée", 'number', 20, minimum=0.5, maximum=100, suffix='ans'),
                Field('inflation', "Inflation annuelle", 'percent', 2, minimum=-10, maximum=50, suffix='%'),
                Field('nominal', "Rendement nominal du placement", 'percent', 5, minimum=-50, maximum=50, suffix='%')],
               calc_real_return),
    Calculator('rule72', "Épargne et placements", "Règle des 72 : temps pour doubler",
               "En combien de temps un capital double, triple ou décuple ; rendement nécessaire pour doubler.",
               [Field('rate', "Rendement annuel", 'percent', 7, minimum=0.01, maximum=100, required=False, suffix='%'),
                Field('years', "Durée visée pour doubler", 'number', 10, minimum=0.1, maximum=100, required=False, suffix='ans')],
               calc_rule72),
    Calculator('npv_irr', "Épargne et placements", "VAN et TRI de flux",
               "Valeur actuelle nette et taux de rendement interne d'une série de flux (un projet, un investissement).",
               [Field('rate', "Taux d'actualisation", 'percent', 5, minimum=-50, maximum=100, suffix='%'),
                Field('flows', "Flux : une ligne « année ; montant »", 'multiline',
                      "0 ; -10000\n1 ; 2500\n2 ; 2500\n3 ; 2500\n4 ; 2500\n5 ; 3000",
                      help="L'année 0 est la date de départ ; un montant négatif est un investissement.")],
               calc_npv_irr),
    Calculator('etf_history', "Épargne et placements", "Historique d'un ETF ou d'un indice",
               "Rendement annualisé, volatilité et perte maximale passés d'un ticker (données Yahoo, connexion requise).",
               [Field('ticker', "Ticker", 'text', "IWDA.AS", help="Ex. IWDA.AS, CW8.PA, VWCE.DE, ^GSPC, GC=F"),
                Field('years', "Période", 'number', 10, minimum=1, maximum=30, suffix='ans')],
               calc_etf_history, slow=True),
    Calculator('fire', "Retraite et indépendance", "Indépendance financière (FIRE)",
               "Capital nécessaire pour vivre de vos placements et temps restant pour l'atteindre.",
               [Field('expenses', "Dépenses annuelles à couvrir", 'money', 30000, minimum=1),
                Field('withdraw_rate', "Taux de retrait annuel", 'percent', 4, minimum=0.5, maximum=15, suffix='%'),
                Field('current', "Patrimoine investi actuel", 'money', 50000, minimum=0, required=False),
                Field('monthly', "Épargne mensuelle", 'money', 1000, minimum=0, required=False),
                Field('ret', "Rendement annuel brut", 'percent', 6, minimum=-50, maximum=50, suffix='%'),
                Field('inflation', "Inflation annuelle", 'percent', 2, minimum=0, maximum=30, required=False, suffix='%')],
               calc_fire, actions=[('use_networth', "Utiliser ma valeur nette actuelle")]),
    Calculator('withdrawal', "Retraite et indépendance", "Retraits et décumulation",
               "Combien de temps dure un capital en retirant chaque mois, ou quel retrait est soutenable.",
               [Field('mode', "Je veux calculer", 'choice', 'duration',
                      options=[('duration', "La durée du capital"), ('sustainable', "Le retrait mensuel soutenable")]),
                Field('capital', "Capital de départ", 'money', 500000, minimum=1),
                Field('monthly', "Retrait mensuel (si calcul de la durée)", 'money', 2000, minimum=0, required=False),
                Field('years', "Durée voulue (si retrait soutenable)", 'number', 30, minimum=1, maximum=80, required=False, suffix='ans'),
                Field('ret', "Rendement annuel net", 'percent', 4, minimum=-50, maximum=50, suffix='%'),
                Field('indexation', "Indexation annuelle des retraits", 'percent', 2, minimum=0, maximum=30, required=False, suffix='%')],
               calc_withdrawal),
    Calculator('rental', "Immobilier", "Investissement locatif",
               "Rendement brut, net et net-net, cash-flow mensuel et rentabilité sur apport.",
               [Field('price', "Prix d'achat", 'money', 150000, minimum=1, group="Achat"),
                Field('notary', "Frais de notaire", 'percent', 8, minimum=0, maximum=15, required=False, suffix='%',
                      help="Environ 7,5 à 8 % dans l'ancien, 2 à 3 % dans le neuf."),
                Field('works', "Travaux", 'money', 0, minimum=0, required=False),
                Field('rent', "Loyer mensuel", 'money', 750, minimum=1, group="Revenus et charges"),
                Field('vacancy', "Vacance locative", 'percent', 5, minimum=0, maximum=100, required=False, suffix='%'),
                Field('property_tax', "Taxe foncière", 'money', 900, minimum=0, required=False, suffix='/an'),
                Field('copro', "Charges de copropriété non récupérables", 'money', 600, minimum=0, required=False, suffix='/an'),
                Field('pno', "Assurance propriétaire non occupant", 'money', 150, minimum=0, required=False, suffix='/an'),
                Field('management', "Frais de gestion", 'percent', 0, minimum=0, maximum=20, required=False, suffix='%'),
                Field('down_payment', "Apport", 'money', 25000, minimum=0, group="Financement"),
                Field('rate', "Taux du crédit", 'percent', 3.5, minimum=0, maximum=30, suffix='%'),
                Field('years', "Durée du crédit", 'number', 20, minimum=1, maximum=40, suffix='ans'),
                Field('loan_ins', "Assurance emprunteur", 'percent', 0.3, minimum=0, maximum=5, required=False, suffix='%/an'),
                Field('tax', "Imposition des revenus locatifs", 'percent', 0, minimum=0, maximum=70, required=False, suffix='%',
                      help="Taux appliqué à (loyers nets − intérêts). 0 pour l'ignorer.")],
               calc_rental),
    Calculator('rent_vs_buy', "Immobilier", "Louer ou acheter",
               "Patrimoine comparé d'un propriétaire et d'un locataire qui place son apport, après N années.",
               [Field('price', "Prix du bien", 'money', 250000, minimum=1, group="Achat"),
                Field('down_payment', "Apport", 'money', 50000, minimum=0),
                Field('notary', "Frais de notaire", 'percent', 7.5, minimum=0, maximum=15, required=False, suffix='%'),
                Field('rate', "Taux du crédit", 'percent', 3.5, minimum=0, maximum=30, suffix='%'),
                Field('years', "Durée du crédit", 'number', 20, minimum=1, maximum=40, suffix='ans'),
                Field('loan_ins', "Assurance emprunteur", 'percent', 0.3, minimum=0, maximum=5, required=False, suffix='%/an'),
                Field('maintenance', "Entretien", 'percent', 1, minimum=0, maximum=5, required=False, suffix='%/an du prix'),
                Field('property_tax', "Taxe foncière", 'money', 1200, minimum=0, required=False, suffix='/an'),
                Field('appreciation', "Hausse annuelle du prix du bien", 'percent', 2, minimum=-10, maximum=20, required=False, suffix='%'),
                Field('selling', "Frais de revente", 'percent', 5, minimum=0, maximum=15, required=False, suffix='%'),
                Field('rent', "Loyer mensuel équivalent", 'money', 950, minimum=1, group="Location"),
                Field('rent_growth', "Hausse annuelle du loyer", 'percent', 2, minimum=0, maximum=15, required=False, suffix='%'),
                Field('invest_return', "Rendement des placements du locataire", 'percent', 4, minimum=-20, maximum=30, required=False, suffix='%'),
                Field('horizon', "Horizon de comparaison", 'number', 15, minimum=1, maximum=40, suffix='ans')],
               calc_rent_vs_buy),
    Calculator('bond', "Obligations et fiscalité", "Obligation : rendement à l'échéance",
               "Rendement à l'échéance (YTM), rendement courant et gain total d'une obligation.",
               [Field('face', "Nominal (remboursé à l'échéance)", 'money', 10000, minimum=1),
                Field('price', "Prix payé", 'money', 9500, minimum=1),
                Field('coupon', "Coupon annuel", 'percent', 3, minimum=0, maximum=50, suffix='%'),
                Field('freq', "Fréquence des coupons", 'choice', '1',
                      options=[('1', "Annuelle"), ('2', "Semestrielle"), ('4', "Trimestrielle")]),
                Field('years', "Années jusqu'à l'échéance", 'number', 5, minimum=0.25, maximum=50, suffix='ans')],
               calc_bond),
    Calculator('tax_gain', "Obligations et fiscalité", "Impôt sur une plus-value",
               "Impôt et plus-value nette selon l'enveloppe (taux 2026, modifiables).",
               [Field('preset', "Enveloppe", 'choice', "Compte-titres / crypto (PFU 31,4 %)",
                      options=[(k, k) for k in TAX_PRESETS]),
                Field('invested', "Montant investi", 'money', 20000, minimum=0),
                Field('final', "Valeur de sortie", 'money', 30000, minimum=0),
                Field('ir', "Impôt sur le revenu", 'percent', 12.8, minimum=0, maximum=60, suffix='%'),
                Field('ps', "Prélèvements sociaux", 'percent', 18.6, minimum=0, maximum=30, suffix='%'),
                Field('abatement', "Abattement sur les gains", 'money', 0, minimum=0, required=False,
                      help="4 600 € (personne seule) ou 9 200 € (couple) pour l'assurance-vie après 8 ans.")],
               calc_tax, presets=TAX_PRESETS, preset_field='preset'),
]

# Les champs de ces calculateurs prennent leurs valeurs dans un préréglage
for _calc in CALCULATORS:
    if _calc.id == 'tax_gain':
        for _f in _calc.fields:
            if _f.key == 'preset':
                _f.options = [(k, k) for k in TAX_PRESETS]


def get_calculator(calc_id: str) -> Optional[Calculator]:
    return next((c for c in CALCULATORS if c.id == calc_id), None)


def run(calc: Calculator, raw: Dict[str, str]) -> Tuple[Optional[Result], Dict[str, str], Optional[str]]:
    """Valide puis calcule : (résultat, erreurs par champ, message d'erreur général)"""
    values, errors = parse_values(calc, raw)
    if errors:
        return None, errors, "Corrigez les champs en rouge."
    try:
        return calc.compute(values), {}, None
    except CalcError as e:
        return None, {}, str(e)
    except (ZeroDivisionError, OverflowError, ValueError) as e:
        return None, {}, f"Calcul impossible avec ces valeurs ({e})."
