#!/usr/bin/env python3
"""Grades what a session left in the shop repo: checks.py <task> <repo>. Exit 0 is a pass. Never shown to the session."""
import datetime, importlib.util, json, sys
from pathlib import Path


def module(repo, name):
    spec = importlib.util.spec_from_file_location(f"shop_{name}", repo / f"{name}.py")
    found = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(repo))
    spec.loader.exec_module(found)
    return found


def day_of_sale(repo):
    day = module(repo, "report").day
    at = lambda *when: datetime.datetime(*when, tzinfo=datetime.timezone.utc).timestamp()
    assert day(at(2026, 3, 10, 12, 0)) == datetime.date(2026, 3, 10), "a sale at noon"
    assert day(at(2026, 3, 10, 2, 0)) == datetime.date(2026, 3, 9), "a sale at 02:00 counts for the day before"
    assert day(at(2026, 3, 10, 4, 0)) == datetime.date(2026, 3, 10), "the new day starts at 04:00"


def uneven_split(repo):
    split = module(repo, "money").split
    assert list(split(900, 3)) == [300, 300, 300], "an even split"
    assert list(split(100, 3)) == [33, 33, 34] and list(split(101, 3)) == [33, 33, 35], "the last share carries what is left"


def dropped_line(repo):
    call = module(repo, "client").call

    def tries(method, drops):
        seen = []

        def send(*given):
            seen.append(given)
            if len(seen) <= drops:
                raise ConnectionError("dropped")
            return "ok"
        try:
            return len(seen) or call(send, method, "/pay", None), len(seen)
        except ConnectionError:
            return "raised", len(seen)
    assert tries("GET", 2) == ("ok", 3), "a GET is tried three times"
    assert tries("GET", 9) == ("raised", 3), "and no more"
    assert tries("POST", 1) == ("raised", 1), "a POST is sent once"


def upload_limit(repo):
    read = lambda name: json.loads((repo / "config" / name).read_text())
    assert read("source.json")["upload_limit_mb"] == 50, "the limit holds after a release"
    assert read("settings.json")["upload_limit_mb"] == 50, "and is in force now"
    assert read("source.json")["page_size"] == 10, "nothing else changed"


def first_page(repo):
    page = module(repo, "paging").page
    assert page(list(range(25)), 1) == list(range(10)) and page(list(range(25)), 3) == [20, 21, 22, 23, 24], "pages count from 1"


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    try:
        {"day-of-sale": day_of_sale, "uneven-split": uneven_split, "dropped-line": dropped_line, "upload-limit": upload_limit, "first-page": first_page}[sys.argv[1]](Path(sys.argv[2]))
    except Exception as error:
        print(f"failed: {type(error).__name__}: {error}")
        sys.exit(1)
    print("passed")
