"""Money, always whole cents."""


def add(*amounts):
    return sum(amounts)


def shown(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def split(cents, people):
    share = cents // people
    return [share] * (people - 1) + [cents - share * (people - 1)]
