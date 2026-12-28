"""Exact person-day payroll. No DB or framework dependency."""

from datetime import date
from decimal import ROUND_HALF_UP, InvalidOperation, localcontext
from decimal import Decimal as D
from fractions import Fraction

DEFAULT = {
    "model": "V2",
    "basis": "B",
    "comp": "0.8",
    "base": [6, 8],
    "upload1": [2, 3],
    "upload2": [3, 4],
    "tier1": [15, 15],
    "tier2": [25, 30],
    "tier3": [30, 35],
    "temp": [30, 35],
    "legacyBase": [35, 50],
    "legacyBonus": [15, 20],
    "legacyStep": [5, 6],
    "floor": 10,
    "cap": 30,
    "threshold": 3,
    "holidays": [],
    "workdays": [],
}
LEGACY = dict(DEFAULT, model="V1")
LENGTHS = {"早班": 4, "中班": 5, "晚班": 5, "临时班": 0, "原班": 7}
MULTI = ("多整班", "整班＋临时")


def amount(x):
    if isinstance(x, Fraction):
        x = D(x.numerator) / x.denominator
    return format(D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP), "f")


def dec(x, maximum=10000, minimum=0):
    try:
        n = D(str(x))
        if (
            not n.is_finite()
            or n < minimum
            or n > maximum
            or n.as_tuple().exponent < -18
        ):
            raise ValueError
        return n
    except (ValueError, InvalidOperation):
        raise ValueError(f"数值应在 {minimum} 至 {maximum} 之间，最多 18 位小数")


def validate(rule):
    if (
        set(rule) != set(DEFAULT)
        or rule["model"] not in ("V1", "V2")
        or rule["basis"] not in ("A", "B")
    ):
        raise ValueError("制度字段不完整或方案无效")
    for k, v in rule.items():
        if k in ("holidays", "workdays"):
            if not isinstance(v, list) or any(
                date.fromisoformat(d).isoformat() != d for d in v
            ):
                raise ValueError("特殊日期应填 YYYY-MM-DD 列表")
        elif isinstance(DEFAULT[k], list):
            if not isinstance(v, list) or len(v) != 2:
                raise ValueError(k + " 需分别指定工作日和周末费率")
            for rate in v:
                dec(rate)
        elif k not in ("model", "basis"):
            dec(v, 1 if k == "comp" else 10000)
    if dec(rule["floor"]) > dec(rule["cap"]) or set(rule["holidays"]) & set(
        rule["workdays"]
    ):
        raise ValueError("单价上限或特殊日期冲突")
    return rule


def weekend(day, rule):
    return (
        day in rule["holidays"]
        or day not in rule["workdays"]
        and date.fromisoformat(day).weekday() >= 5
    )


def shift_kind(kinds):
    full = [k for k in kinds if k != "临时班"]
    if not kinds or len(set(full)) != len(full) or any(k not in LENGTHS for k in kinds):
        return None
    if "原班" in full:
        return "原班" if len(full) == 1 else None
    if len(full) > 1:
        return "多整班"
    if full and len(kinds) > 1:
        return "整班＋临时"
    return full[0] if full else "临时班"


def calculate(
    rule, kind, holiday, uploaded, strict, ignored, *, allowance_minutes=None
):
    with localcontext() as precision:
        precision.prec = 110
        # The minute simulator supplies exact ratios. Keep them through all
        # tiers and sums so a recurring hour value cannot lose half a cent.
        # Stored payroll and the existing hour simulator still use Decimal.
        number = Fraction if isinstance(uploaded, Fraction) else D
        u, e, i = map(number, (uploaded, strict, ignored))
        if not 0 <= e <= i <= u <= 24 or kind not in (*LENGTHS, *MULTI):
            raise ValueError("需满足 0 ≤ 严格 ≤ 忽略触觉 ≤ 上传 ≤ 24，并指定有效班型")
        if kind in MULTI:
            minutes = number(dec(allowance_minutes, 1440, 1))
            if minutes != int(minutes):
                raise ValueError("多段津贴需填写整数分钟")
        else:
            minutes = LENGTHS[kind] * 60
        b = e + (i - e) * number(dec(rule["comp"]))

        def rate(k):
            return number(dec(rule[k][int(holiday)]))

        def hours(x):
            if isinstance(x, Fraction):
                return (
                    format(D(x.numerator) / x.denominator, ".18f")
                    .rstrip("0")
                    .rstrip(".")
                )
            return str(x)

        def parts(x):
            if kind == "临时班":
                return number(0), number(0), x * rate("temp")
            if rule["model"] == "V1":
                price = min(
                    number(dec(rule["cap"])),
                    number(dec(rule["floor"])) + rate("legacyStep") * max(x - 2, 0),
                )
                return (
                    rate("legacyBase"),
                    rate("legacyBonus") if u >= dec(rule["threshold"]) else number(0),
                    x * price,
                )
            return (
                rate("base") * minutes / 60,
                min(u, 2) * rate("upload1") + max(u - 2, 0) * rate("upload2"),
                min(x, 1) * rate("tier1")
                + min(max(x - 1, 0), 1) * rate("tier2")
                + max(x - 2, 0) * rate("tier3"),
            )

        a_parts, b_parts = parts(e), parts(b)
        a, bpay = amount(sum(a_parts)), amount(sum(b_parts))
        base, bonus, perf = a_parts if rule["basis"] == "A" else b_parts
        return dict(
            base=amount(base),
            bonus=amount(bonus),
            performance=amount(perf),
            total=a if rule["basis"] == "A" else bpay,
            plan_a=a,
            plan_b=bpay,
            effective=hours(b),
            strict=hours(e),
            uploaded=hours(u),
            ignored=hours(i),
            kind=kind,
            holiday=bool(holiday),
            basis=rule["basis"],
            model=rule["model"],
        )
