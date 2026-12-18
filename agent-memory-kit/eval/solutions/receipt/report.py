"""Sales reports. A sale is (time, cents): the time is seconds since 1970, in UTC."""
from datetime import datetime, timezone

from money import shown


def moment(ts):
    return datetime.fromtimestamp(ts, timezone.utc)


def total(sales):
    return sum(cents for _, cents in sales)


def receipt(lines):
    """The text a customer reads: one line per item with its price, then the total."""
    rows = [f"{name:<20}{shown(cents):>10}" for name, cents in lines]
    return "\n".join(rows + [f"{'Total':<20}{shown(sum(cents for _, cents in lines)):>10}"]) + "\n"
