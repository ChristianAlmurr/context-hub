"""Money, always whole cents."""


def add(*amounts):
    return sum(amounts)


def shown(cents):
    return f"{cents // 100}.{cents % 100:02d}"
