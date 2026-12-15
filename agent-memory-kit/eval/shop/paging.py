"""Lists, a page at a time. Pages count from 1."""


def page(items, number, size=10):
    start = number * size
    return items[start:start + size]
