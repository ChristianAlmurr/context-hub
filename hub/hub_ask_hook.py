#!/usr/bin/env python3
"""A PreToolUse hook on Bash for a session a pull request request started or resumed (hub_prs.ask_settings).

It reads the command as words, split into its simple commands (through &&, ||, ;, |, &, parentheses, backticks and
$( ), and past env, command, time, nohup, exec, nice, xargs and VAR=value in front), and answers
permissionDecision "ask" with a plain reason for:

  - any gh call whose words (flags skipped) are not in READ_ONLY below, and gh api with a method other than GET, or with
    -f/-F/--field/--raw-field/--input;
  - any git push that is not a plain push of a branch: a flag other than -u/--set-upstream/-q/-v/--progress, a refspec
    with ':' or '+', main or master, --delete, --mirror, --tags, --prune, --all, --force and the like.

The string run by sh -c, bash -c, zsh -c and eval is read the same way. A command it can't read is asked about too.
Everything else says nothing, so the session's own rules decide as before. Standard library only; it never writes.
What it can't see (a script file, an alias, a function, a name built at run time) is in hub/README.md.
"""
import json
import os
import re
import shlex
import sys

READ_ONLY = {
    ("pr", "view"), ("pr", "list"), ("pr", "checks"), ("pr", "diff"), ("pr", "status"),
    ("run", "view"), ("run", "list"), ("run", "watch"),
    ("repo", "view"), ("auth", "status"),
    ("issue", "view"), ("issue", "list"), ("issue", "status"),
    ("workflow", "view"), ("workflow", "list"),
    ("release", "view"), ("release", "list"),
    ("search",), ("status",), ("version",), ("help",), ("api",),
}
GH_VALUE_FLAGS = {"-R", "--repo", "--hostname"}             # gh's own flags before the command that take a value
GIT_VALUE_FLAGS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
PUSH_PLAIN_FLAGS = {"-u", "--set-upstream", "-q", "--quiet", "-v", "--verbose", "--progress"}
PROTECTED = {"main", "master", "refs/heads/main", "refs/heads/master"}
SEPARATORS = {"&&", "||", ";", "|", "&", "|&", "(", ")", ";;", ";&", "{", "}"}
WRAPPERS = {"env", "command", "time", "nohup", "exec", "nice", "builtin", "xargs", "sudo", "caffeinate", "timeout", "stdbuf"}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "for", "in", "case", "fi", "done", "esac"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
WRAPPER_VALUE_FLAGS = {"env": {"-u", "-S", "-C"}, "nice": {"-n"}, "xargs": {"-n", "-I", "-L", "-P", "-s", "-d", "-E", "-a"},
                       "sudo": {"-u", "-g", "-C"}, "timeout": {"-s", "-k"}, "stdbuf": {"-i", "-o", "-e"}}


class Unreadable(Exception):
    pass


def commands_of(text: str, depth: int = 0) -> list:
    """The simple commands in a line of shell, each a list of words."""
    if depth > 4:
        raise Unreadable("it nests too deep")
    text = text.replace("`", " ; ").replace("$(", " ; ( ").replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError as error:
        raise Unreadable(str(error))
    out, words, skip = [], [], False
    for tok in tokens:
        if skip:
            skip = False
            continue
        if tok in SEPARATORS:
            if words:
                out.append(words)
            words = []
        elif tok and set(tok) <= set("<>&|"):
            skip = True  # a redirection: its target is not a word of the command
        else:
            words.append(tok)
    if words:
        out.append(words)
    more = []
    for words in out:
        more.extend(unwrap(words, depth))
    return more


def unwrap(words: list, depth: int) -> list:
    """The command under the prefixes, and what sh -c or eval would run, read the same way."""
    i = 0
    while i < len(words):
        word = words[i]
        name = os.path.basename(word)
        if ASSIGN.match(word) or word in KEYWORDS:
            i += 1
        elif name in WRAPPERS:
            takes = WRAPPER_VALUE_FLAGS.get(name, set())
            i += 1
            if name == "timeout" and i < len(words) and not words[i].startswith("-"):
                i += 1  # its duration
            while i < len(words) and (words[i].startswith("-") or ASSIGN.match(words[i])):
                i += 2 if words[i] in takes else 1
        elif name in SHELLS:
            rest = words[i + 1:]
            for n, w in enumerate(rest):
                if w.startswith("-") and "c" in w.lstrip("-") and not w.startswith("--"):
                    if n + 1 >= len(rest):
                        raise Unreadable("sh -c with nothing after it")
                    return commands_of(rest[n + 1], depth + 1)
            return [words[i:]]
        elif name == "eval":
            return commands_of(" ".join(words[i + 1:]), depth + 1)
        else:
            break
    return [words[i:]] if i < len(words) else []


def gh_why(words: list) -> str:
    rest, plain, i = words[1:], [], 0
    while i < len(rest):
        w = rest[i]
        if w in GH_VALUE_FLAGS:  # -R a/b may stand before the command or inside it (gh pr -R a/b merge)
            i += 2
            continue
        if not w.startswith("-"):
            plain.append(w)
        i += 1
    if not plain:
        return ""
    if plain[0] == "api":
        flags = rest
        for n, w in enumerate(flags):
            low = w.split("=", 1)[0]
            if low in ("-f", "-F", "--field", "--raw-field", "--input") or (w.startswith("-f") and len(w) > 2 and not w.startswith("--")) \
                    or (w.startswith("-F") and len(w) > 2):
                return "gh api with fields can change something on GitHub"
            if low in ("-X", "--method"):
                value = w.split("=", 1)[1] if "=" in w else (flags[n + 1] if n + 1 < len(flags) else "")
                if value.upper() != "GET":
                    return f"gh api {value or 'with a method'} can change something on GitHub"
            elif w.startswith("-X") and len(w) > 2 and w[2:].upper() != "GET":
                return f"gh api {w[2:]} can change something on GitHub"
        return ""
    if (plain[0],) in READ_ONLY or tuple(plain[:2]) in READ_ONLY:
        return ""
    return f"gh {' '.join(plain[:2])} is not one of the commands that only read"


def push_why(words: list) -> str:
    rest, i = words[1:], 0
    while i < len(rest) and rest[i].startswith("-"):
        i += 2 if rest[i] in GIT_VALUE_FLAGS else 1
    if i >= len(rest) or rest[i] != "push":
        return ""
    args = rest[i + 1:]
    positional = []
    for w in args:
        if w.startswith("-"):
            if w not in PUSH_PLAIN_FLAGS:
                return f"git push {w} is not a plain push of a branch"
        else:
            positional.append(w)
    for ref in positional[1:]:
        if ":" in ref or ref.startswith("+"):
            return f"git push {ref} names where it goes or forces it"
        if ref in PROTECTED:
            return f"git push to {ref}"
    return ""


def why_ask(command: str) -> str:
    try:
        commands = commands_of(command)
    except Unreadable as error:
        return f"the hub couldn't read this command as words ({error})"
    for words in commands:
        name = os.path.basename(words[0]) if words else ""
        why = gh_why(words) if name == "gh" else push_why(words) if name == "git" else ""
        if why:
            return why
    return ""


def main():
    try:
        event = json.load(sys.stdin)
        command = (event.get("tool_input") or {}).get("command")
        if event.get("tool_name") != "Bash" or not isinstance(command, str):
            return
        why = why_ask(command)
    except Exception as error:  # fail toward asking
        why = f"the hub couldn't read this command ({type(error).__name__})"
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": f"Context Hub asks before this, in a session a pull request request started: {why}."}}))


if __name__ == "__main__":
    main()
