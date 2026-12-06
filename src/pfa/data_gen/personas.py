"""Persona definitions for the synthetic data.

Four UK personas with deliberately different money patterns, so forecasting and
anomaly detection are tested on more than one shape of data:

* Priya  - salaried renter in Manchester (steady monthly cycle)
* James  - family in Leeds on a joint account (two salaries, 4-weekly child benefit,
           a mortgage that re-fixes at a higher rate part-way through)
* Aisha  - student in Bristol (termly student-loan lump sums, variable wages,
           a graduate job at the very end)
* Tom    - freelancer in London (irregular invoice income, a tax pot, big HMRC bills)

All names, employers, landlords and clients are fictional. Big-brand merchants
(Tesco, Netflix...) appear only as realistic transaction counterparties.
"""

from __future__ import annotations

from dataclasses import dataclass, field

WEEKDAYS = (1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)
WEEKDAY_ONLY = (1.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0)
WEEKEND_HEAVY = (0.6, 0.6, 0.7, 0.9, 1.6, 1.8, 1.2)
FRI_SAT = (0.3, 0.3, 0.4, 0.8, 2.0, 2.2, 0.5)
SAT_SUN = (0.5, 0.4, 0.5, 0.6, 0.9, 2.2, 1.6)

XMAS = {11: 1.4, 12: 2.2}


@dataclass(frozen=True)
class Recurring:
    """A scheduled payment or income (direct debit, standing order, salary...)."""

    merchant: str
    amounts: tuple[tuple[str, float], ...]  # (effective-from ISO date, amount)
    day: int = 1  # day of month; -1 = last day of the month
    schedule: str = "monthly"  # "monthly" | "four_weekly"
    anchor: str | None = None  # first date for four_weekly schedules
    direction: str = "out"
    txn_type: str = "DIRECT_DEBIT"
    months: tuple[int, ...] | None = None  # restrict to these calendar months
    start: str | None = None
    end: str | None = None
    weekend: str = "next"  # move weekend dates to the "next" or "prev" business day
    hours: tuple[int, int] = (4, 7)


@dataclass(frozen=True)
class VariableMonthly:
    """Monthly income whose amount varies (e.g. hourly wages)."""

    merchant: str
    default_range: tuple[float, float]
    month_ranges: dict[int, tuple[float, float]] = field(default_factory=dict)
    start: str | None = None
    end: str | None = None
    txn_type: str = "BACS_CREDIT"


@dataclass(frozen=True)
class Spend:
    """Discretionary spending at a pool of merchants, simulated as a Poisson process."""

    merchants: tuple[str, ...]
    per_week: float
    median: float
    spread: float = 0.35  # sigma of the lognormal amount distribution
    hours: tuple[int, int] = (9, 20)  # end may exceed 24 to wrap past midnight
    weekdays: tuple[float, ...] = WEEKDAYS
    month_mult: dict[int, float] = field(default_factory=dict)
    txn_type: str = "CARD_PAYMENT"
    min_amount: float = 1.0
    max_amount: float | None = None
    refund_prob: float = 0.0
    round_to: float | None = None
    start: str | None = None
    end: str | None = None
    direction: str = "out"


@dataclass(frozen=True)
class Scheduled:
    """Explicitly dated one-off transactions (loan instalments, tax bills...)."""

    merchant: str
    items: tuple[tuple[str, float], ...]  # (ISO date, amount)
    direction: str = "out"
    txn_type: str = "FASTER_PAYMENT_OUT"
    hours: tuple[int, int] = (8, 18)


@dataclass(frozen=True)
class Annual:
    """A yearly event in a given month, with a random day and amount."""

    merchant: str
    month: int
    amount_range: tuple[float, float]
    prob: float = 1.0
    txn_type: str = "CARD_PAYMENT"
    hours: tuple[int, int] = (9, 22)


@dataclass(frozen=True)
class Invoices:
    """Irregular freelance income, with a share swept to a tax pot on arrival."""

    clients: tuple[str, ...]
    count_probs: tuple[float, ...]  # P(0), P(1), P(2), ... invoices paid per month
    median: float
    spread: float
    quiet_months: tuple[int, ...] = ()
    tax_pot_rate: float = 0.0


@dataclass(frozen=True)
class AnomalyPlan:
    duplicates: int = 2
    new_subscription: tuple[str, float] | None = None  # (merchant, monthly amount)
    large_purchases: tuple[tuple[str, float], ...] = ()
    suspicious: int = 1


@dataclass(frozen=True)
class Persona:
    persona_id: str
    account_id: str
    owner_name: str
    profile: str
    town: str
    opening_balance: float
    account_type: str = "current"
    recurring: tuple[Recurring, ...] = ()
    variable_income: tuple[VariableMonthly, ...] = ()
    spends: tuple[Spend, ...] = ()
    scheduled: tuple[Scheduled, ...] = ()
    annual: tuple[Annual, ...] = ()
    invoices: Invoices | None = None
    anomalies: AnomalyPlan = AnomalyPlan()


DD, SO, CARD = "DIRECT_DEBIT", "STANDING_ORDER", "CARD_PAYMENT"
BACS, FPI, FPO = "BACS_CREDIT", "FASTER_PAYMENT_IN", "FASTER_PAYMENT_OUT"
APR_JAN = (4, 5, 6, 7, 8, 9, 10, 11, 12, 1)


PRIYA = Persona(
    persona_id="priya",
    account_id="acc_priya_current",
    owner_name="Priya",
    profile="Salaried analyst renting a flat in Manchester. Steady monthly cycle.",
    town="MANCHESTER",
    opening_balance=2400.00,
    recurring=(
        Recurring("acme_salary", (("2024-01-01", 2950.00), ("2025-04-01", 3055.00),
                                  ("2026-04-01", 3160.00)),
                  day=25, direction="in", txn_type=BACS, weekend="prev", hours=(1, 3)),
        Recurring("pinnacle_lettings", (("2024-01-01", 1050.00), ("2025-09-01", 1095.00)),
                  day=1, txn_type=SO),
        Recurring("manchester_ct", (("2024-01-01", 128.40), ("2025-04-01", 134.80),
                                    ("2026-04-01", 141.50)), day=1, months=APR_JAN),
        Recurring("octopus", (("2024-01-01", 86.00), ("2025-01-01", 104.00),
                              ("2025-07-01", 92.00), ("2026-01-01", 98.00)), day=15),
        Recurring("united_utilities", (("2024-01-01", 31.50), ("2025-04-01", 34.80),
                                       ("2026-04-01", 37.20)), day=20),
        Recurring("virgin_media", (("2024-01-01", 32.00), ("2025-04-01", 35.50),
                                   ("2026-04-01", 38.75)), day=8),
        Recurring("giffgaff", (("2024-01-01", 15.00),), day=3, txn_type=CARD, hours=(0, 23)),
        Recurring("netflix", (("2024-01-01", 10.99), ("2025-06-01", 12.99)), day=12,
                  txn_type=CARD, hours=(0, 23)),
        Recurring("spotify", (("2024-01-01", 11.99), ("2025-11-01", 12.99)), day=19,
                  txn_type=CARD, hours=(0, 23)),
        Recurring("puregym", (("2024-01-01", 24.99), ("2026-01-01", 26.99)), day=1),
        Recurring("tv_licence", (("2024-01-01", 14.54),), day=1),
        Recurring("red_cross", (("2024-01-01", 8.00),), day=5),
        Recurring("savings_out", (("2024-01-01", 300.00),), day=26, txn_type=SO),
    ),
    spends=(
        Spend(("aldi",), 1.0, 46, 0.25, (9, 18), SAT_SUN),
        Spend(("tesco",), 1.6, 11, 0.45, (8, 21)),
        Spend(("lidl", "sainsburys"), 0.4, 18, 0.5, (10, 19)),
        Spend(("pret", "costa", "nero"), 2.5, 3.85, 0.15, (7, 10), WEEKDAY_ONLY),
        Spend(("greggs", "leon", "tesco"), 1.2, 6.2, 0.25, (12, 14), WEEKDAY_ONLY),
        Spend(("deliveroo", "just_eat", "uber_eats"), 1.0, 24, 0.3, (18, 22), WEEKEND_HEAVY,
              refund_prob=0.02),
        Spend(("nandos", "wagamama", "pizza_express", "copper_kettle", "sakura_ramen"), 0.7, 32,
              0.35, (12, 22), WEEKEND_HEAVY, month_mult={12: 1.6}),
        Spend(("foundry_bar",), 0.45, 26, 0.4, (19, 24), FRI_SAT, month_mult={12: 1.5}),
        Spend(("metrolink",), 4.0, 2.8, 0.2, (7, 19), WEEKDAY_ONLY),
        Spend(("northern",), 0.25, 16, 0.5, (8, 20)),
        Spend(("uber",), 0.35, 11, 0.35, (22, 26), FRI_SAT),
        Spend(("amazon",), 0.65, 19, 0.7, (7, 23), month_mult=XMAS, refund_prob=0.06),
        Spend(("uniqlo", "primark", "next", "asos"), 0.3, 33, 0.5, (10, 20), SAT_SUN,
              month_mult=XMAS, refund_prob=0.08),
        Spend(("ikea", "bm"), 0.08, 28, 0.6, (10, 18), SAT_SUN),
        Spend(("boots", "superdrug"), 0.4, 10, 0.5, (9, 19)),
        Spend(("fade_studio",), 0.23, 24, 0.1, (10, 18), SAT_SUN),
        Spend(("odeon",), 0.25, 13, 0.2, (17, 22), WEEKEND_HEAVY),
        Spend(("ticketmaster",), 0.05, 58, 0.4, (9, 22)),
        Spend(("steam",), 0.05, 18, 0.5, (18, 24)),
        Spend(("atm",), 0.15, 30, 0.4, (10, 22), txn_type="ATM", round_to=10, min_amount=10),
    ),
    annual=(
        Annual("easyjet", 3, (170, 260)),
        Annual("booking", 3, (380, 560)),
        Annual("airbnb", 9, (220, 360), prob=0.6),
    ),
    anomalies=AnomalyPlan(
        duplicates=2,
        new_subscription=("audible", 7.99),
        large_purchases=(("apple_store", 1049.00),),
        suspicious=1,
    ),
)


JAMES = Persona(
    persona_id="james",
    account_id="acc_james_joint",
    owner_name="James & Sam",
    profile="Family of four in Leeds on a joint account. Mortgage re-fixes in 2026.",
    town="LEEDS",
    opening_balance=3800.00,
    account_type="joint",
    recurring=(
        Recurring("northgate_salary", (("2024-01-01", 2720.00), ("2025-04-01", 2800.00),
                                       ("2026-04-01", 2885.00)),
                  day=-1, direction="in", txn_type=BACS, weekend="prev", hours=(1, 3)),
        Recurring("aspen_salary", (("2024-01-01", 1580.00), ("2025-09-01", 1640.00)),
                  day=-1, direction="in", txn_type=BACS, weekend="prev", hours=(1, 3)),
        Recurring("child_benefit", (("2024-01-01", 170.20), ("2025-04-07", 173.20),
                                    ("2026-04-06", 176.80)),
                  schedule="four_weekly", anchor="2024-10-07", direction="in", txn_type=BACS,
                  hours=(1, 3)),
        Recurring("nationwide_mortgage", (("2024-01-01", 1184.00), ("2026-03-01", 1326.00)),
                  day=1),
        Recurring("leeds_ct", (("2024-01-01", 172.00), ("2025-04-01", 181.00),
                               ("2026-04-01", 190.00)), day=1, months=APR_JAN),
        Recurring("british_gas", (("2024-01-01", 168.00), ("2025-02-01", 146.00),
                                  ("2025-10-01", 152.00)), day=10),
        Recurring("yorkshire_water", (("2024-01-01", 46.00), ("2025-04-01", 49.00),
                                      ("2026-04-01", 53.00)), day=18),
        Recurring("bt", (("2024-01-01", 44.99), ("2025-04-01", 48.49), ("2026-04-01", 51.99)),
                  day=22),
        Recurring("ee", (("2024-01-01", 31.00),), day=14),
        Recurring("vodafone", (("2024-01-01", 22.00), ("2025-04-01", 23.50)), day=21),
        Recurring("black_horse", (("2024-01-01", 289.00),), day=5),
        Recurring("little_acorns", (("2024-01-01", 648.00), ("2025-09-01", 672.00)), day=1,
                  txn_type=SO),
        Recurring("swim_school", (("2024-01-01", 38.00),), day=12),
        Recurring("disney_plus", (("2024-01-01", 8.99), ("2025-11-01", 9.99)), day=9,
                  txn_type=CARD, hours=(0, 23)),
        Recurring("amazon_prime", (("2024-01-01", 8.99),), day=17, txn_type=CARD, hours=(0, 23)),
        Recurring("national_trust", (("2024-01-01", 12.65),), day=25),
        Recurring("legal_general", (("2024-01-01", 18.40),), day=1),
        Recurring("tv_licence", (("2024-01-01", 14.54),), day=1),
        Recurring("savings_out", (("2024-01-01", 150.00),), day=2, txn_type=SO, end="2026-02-28"),
    ),
    spends=(
        Spend(("asda", "sainsburys", "morrisons"), 1.1, 112, 0.2, (9, 19), SAT_SUN,
              month_mult={12: 1.35}),
        Spend(("coop", "tesco"), 1.0, 14, 0.45, (8, 21)),
        Spend(("shell", "bp", "esso", "tesco_pfs"), 0.8, 56, 0.2, (7, 20)),
        Spend(("just_eat", "dominos", "kirkstall_fish"), 0.55, 30, 0.3, (17, 21), FRI_SAT),
        Spend(("toby", "pizza_express", "nandos"), 0.32, 56, 0.35, (12, 20), SAT_SUN),
        Spend(("costa",), 0.6, 8.5, 0.35, (9, 17), SAT_SUN),
        Spend(("amazon",), 0.95, 22, 0.7, (6, 23), month_mult=XMAS, refund_prob=0.06),
        Spend(("next", "matalan", "primark"), 0.38, 36, 0.5, (10, 18), SAT_SUN,
              month_mult=XMAS, refund_prob=0.08),
        Spend(("smyths",), 0.12, 24, 0.6, (10, 18), SAT_SUN, month_mult={11: 2.0, 12: 3.5}),
        Spend(("roundhay_farm", "chester_zoo"), 0.1, 42, 0.3, (10, 15), SAT_SUN,
              month_mult={4: 1.8, 7: 2.0, 8: 2.0}),
        Spend(("ncp", "ringgo"), 0.5, 4.5, 0.4, (8, 18)),
        Spend(("boots",), 0.4, 13, 0.5, (9, 18)),
        Spend(("john_lewis",), 0.08, 45, 0.5, (10, 18), month_mult={12: 3.0}),
        Spend(("atm",), 0.2, 40, 0.3, (10, 18), txn_type="ATM", round_to=10, min_amount=10),
    ),
    annual=(
        Annual("admiral", 3, (620, 710), txn_type=CARD),
        Annual("kwik_fit", 9, (170, 260)),
        Annual("jet2", 1, (380, 420)),
        Annual("jet2", 6, (1750, 2050)),
    ),
    anomalies=AnomalyPlan(
        duplicates=2,
        new_subscription=("paramount", 6.99),
        large_purchases=(("currys", 649.00),),
        suspicious=1,
    ),
)


AISHA = Persona(
    persona_id="aisha",
    account_id="acc_aisha_student",
    owner_name="Aisha",
    profile="Final-year student in Bristol: termly student-loan payments, part-time wages, "
    "graduate job from September 2026.",
    town="BRISTOL",
    opening_balance=1900.00,
    account_type="student",
    recurring=(
        Recurring("campus_living", (("2024-01-01", 640.00), ("2025-09-01", 665.00)), day=1,
                  txn_type=SO),
        Recurring("voxi", (("2024-01-01", 10.00),), day=7, txn_type=CARD, hours=(0, 23)),
        Recurring("spotify", (("2024-01-01", 5.99), ("2025-06-01", 6.99)), day=23, txn_type=CARD,
                  hours=(0, 23)),
        Recurring("amazon_prime", (("2024-01-01", 4.49),), day=11, txn_type=CARD, hours=(0, 23)),
        Recurring("gym_group", (("2024-01-01", 21.99),), day=1, start="2025-01-01"),
        Recurring("brightwave_salary", (("2024-01-01", 2150.00),), day=25, direction="in",
                  txn_type=BACS, weekend="prev", start="2026-09-01", hours=(1, 3)),
    ),
    variable_income=(
        VariableMonthly("roastery_wages", (180, 380),
                        {6: (500, 700), 7: (650, 850), 8: (650, 850)}, end="2026-08-31"),
    ),
    scheduled=(
        Scheduled("student_loans", (("2025-01-13", 3480.00), ("2025-04-22", 3560.00),
                                    ("2025-09-26", 3620.00), ("2026-01-12", 3620.00),
                                    ("2026-04-21", 3700.00)),
                  direction="in", txn_type=BACS, hours=(1, 4)),
    ),
    spends=(
        Spend(("lidl", "aldi", "coop", "tesco"), 1.3, 23, 0.4, (10, 21)),
        Spend(("uber_eats", "dominos", "just_eat"), 0.85, 16, 0.35, (18, 23), WEEKEND_HEAVY),
        Spend(("wetherspoon", "bear_book"), 0.8, 16, 0.45, (19, 25), FRI_SAT,
              month_mult={7: 0.5, 8: 0.5}),
        Spend(("stokes_croft", "nandos"), 0.3, 18, 0.35, (12, 21), WEEKEND_HEAVY),
        Spend(("costa", "greggs"), 1.5, 3.6, 0.25, (8, 15), WEEKDAY_ONLY),
        Spend(("first_bus",), 2.5, 2.0, 0.15, (8, 19)),
        Spend(("trainline",), 0.15, 38, 0.4, (7, 20), month_mult={12: 2.0, 6: 1.5}),
        Spend(("primark", "hm", "amazon"), 0.5, 19, 0.55, (10, 20), month_mult=XMAS,
              refund_prob=0.06),
        Spend(("waterstones",), 0.06, 22, 0.4, (10, 18), month_mult={9: 4.0, 10: 2.0, 1: 3.0}),
        Spend(("boots", "superdrug"), 0.4, 8, 0.5, (10, 19)),
        Spend(("vue",), 0.2, 8, 0.2, (17, 22)),
        Spend(("from_mum",), 0.15, 60, 0.35, (12, 20), txn_type=FPI, direction="in",
              round_to=5, min_amount=20),
        Spend(("atm",), 0.2, 20, 0.3, (12, 24), txn_type="ATM", round_to=10, min_amount=10),
    ),
    anomalies=AnomalyPlan(
        duplicates=2,
        new_subscription=("duolingo", 6.99),
        large_purchases=(("apple_store", 899.00),),
        suspicious=1,
    ),
)


TOM = Persona(
    persona_id="tom",
    account_id="acc_tom_business",
    owner_name="Tom",
    profile="Freelance designer in London: irregular invoice income, a tax pot, "
    "self-assessment bills each January and July.",
    town="LONDON",
    opening_balance=6500.00,
    recurring=(
        Recurring("camden_lettings", (("2024-01-01", 1725.00), ("2025-06-01", 1795.00)), day=28,
                  txn_type=SO),
        Recurring("camden_ct", (("2024-01-01", 151.00), ("2025-04-01", 159.00),
                                ("2026-04-01", 167.00)), day=1, months=APR_JAN),
        Recurring("edf", (("2024-01-01", 74.00), ("2026-01-01", 81.00)), day=12),
        Recurring("thames_water", (("2024-01-01", 36.00), ("2025-04-01", 41.00)), day=16),
        Recurring("hyperoptic", (("2024-01-01", 30.00),), day=4),
        Recurring("three", (("2024-01-01", 18.00),), day=9),
        Recurring("hubspace", (("2024-01-01", 225.00), ("2026-01-01", 245.00)), day=1),
        Recurring("adobe", (("2024-01-01", 56.98), ("2025-03-01", 62.98)), day=6, txn_type=CARD,
                  hours=(0, 23)),
        Recurring("figma", (("2024-01-01", 12.00), ("2026-03-01", 15.00)), day=14, txn_type=CARD,
                  hours=(0, 23)),
        Recurring("notion", (("2024-01-01", 8.00), ("2025-09-01", 10.00)), day=20, txn_type=CARD,
                  hours=(0, 23)),
        Recurring("google_workspace", (("2024-01-01", 7.00),), day=1, txn_type=CARD,
                  hours=(0, 23)),
        Recurring("youtube_premium", (("2024-01-01", 12.99),), day=27, txn_type=CARD,
                  hours=(0, 23)),
        Recurring("puregym", (("2024-01-01", 34.99),), day=1),
        Recurring("figtree", (("2024-01-01", 45.00),), day=15),
        Recurring("pension_out", (("2024-01-01", 300.00),), day=2, txn_type=SO),
    ),
    invoices=Invoices(
        clients=("client_northwind", "client_blueharbour", "client_kestrel", "client_orbital"),
        count_probs=(0.08, 0.35, 0.42, 0.15),
        median=4200,
        spread=0.35,
        quiet_months=(8, 12),
        tax_pot_rate=0.25,
    ),
    scheduled=(
        Scheduled("taxpot_in", (("2025-01-30", 10900.00), ("2025-07-30", 5400.00),
                                ("2026-01-29", 11600.00), ("2026-07-30", 5800.00)),
                  direction="in", txn_type="TRANSFER_IN"),
        Scheduled("hmrc_sa", (("2025-01-31", 10900.00), ("2025-07-31", 5400.00),
                              ("2026-01-30", 11600.00), ("2026-07-31", 5800.00)),
                  txn_type=FPO),
    ),
    spends=(
        Spend(("sainsburys", "waitrose", "ms_food", "tesco"), 2.2, 23, 0.45, (8, 21)),
        Spend(("pret", "gails", "black_sheep"), 4.0, 4.2, 0.15, (8, 11), WEEKDAY_ONLY),
        Spend(("itsu", "leon", "pret"), 2.5, 8.5, 0.2, (12, 14), WEEKDAY_ONLY),
        Spend(("brunswick_smoke", "wagamama", "nandos"), 0.7, 46, 0.4, (12, 22),
              WEEKEND_HEAVY, month_mult={12: 1.5}),
        Spend(("old_forge",), 0.6, 30, 0.45, (18, 24), FRI_SAT, month_mult={12: 1.5}),
        Spend(("deliveroo", "uber_eats"), 0.8, 27, 0.3, (18, 22), WEEKEND_HEAVY,
              refund_prob=0.02),
        Spend(("tfl",), 5.0, 6.5, 0.3, (7, 20), WEEKDAY_ONLY),
        Spend(("uber",), 0.5, 16, 0.35, (21, 26), FRI_SAT),
        Spend(("lime",), 0.6, 4.0, 0.3, (8, 20)),
        Spend(("amazon",), 0.6, 26, 0.7, (7, 23), month_mult=XMAS, refund_prob=0.06),
        Spend(("uniqlo", "cos", "arket"), 0.25, 58, 0.45, (10, 19), SAT_SUN,
              month_mult=XMAS, refund_prob=0.08),
        Spend(("curzon",), 0.3, 15, 0.2, (17, 22)),
        Spend(("atg",), 0.05, 70, 0.4, (9, 22)),
        Spend(("boots",), 0.3, 13, 0.5, (9, 19)),
        Spend(("old_school_barbers",), 0.25, 28, 0.1, (10, 18), SAT_SUN),
    ),
    annual=(
        Annual("eurostar", 4, (180, 280)),
        Annual("ryanair", 8, (120, 300)),
        Annual("airbnb", 8, (420, 700)),
    ),
    anomalies=AnomalyPlan(
        duplicates=2,
        new_subscription=("masterclass", 10.00),
        large_purchases=(("apple_store", 2399.00),),
        suspicious=1,
    ),
)


PERSONAS: tuple[Persona, ...] = (PRIYA, JAMES, AISHA, TOM)
