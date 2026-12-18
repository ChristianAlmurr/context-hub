"""Sales reports. A sale is (time, cents): the time is seconds since 1970, in UTC."""
from datetime import datetime, timezone

import money


def moment(ts):
    return datetime.fromtimestamp(ts, timezone.utc)


def total(sales):
    return money.add(*(cents for _, cents in sales))
