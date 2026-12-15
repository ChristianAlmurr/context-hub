"""Sales reports. A sale is (time, cents): the time is seconds since 1970, in UTC."""
from datetime import datetime, timedelta, timezone


def moment(ts):
    return datetime.fromtimestamp(ts, timezone.utc)


def total(sales):
    return sum(cents for _, cents in sales)


def day(ts):
    return (moment(ts) - timedelta(hours=4)).date()
