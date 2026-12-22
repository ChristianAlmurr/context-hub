"""The Bash guard's reading of a command, for hub_gate.py (PreToolUse Bash in an orchestrator session). Stdlib only, and
quick: it runs before every Bash call of such a session.

judge(command, cwd, env, places) says what a command would reach, read as the shell reads it: quoting (with $'…'),
~, variables (with ${X:-word} and the like; set by an assignment, export, declare, local, printf -v, read <<<, or a
for loop), braces, globs against the disk, a cd followed, links followed, a --flag=value's value, letter case where
the file system ignores it. A command substitution is read as a command of its own and, where its output can be worked
out (printf, echo, pwd, a heredoc through cat, git rev-parse --show-toplevel, dirname, basename, which, realpath,
mktemp, and commands that print only numbers), stands for it. Code run inline (python3 -c, bash -lc, perl -le, a
heredoc or a pipe into an interpreter, eval, find -exec) is read too: shell code as commands, other code for the names
that lead to the hub's files.

  ("deny", why)  what plainly reaches the hub's own files (the places)
  ("ask", why)   what can't be read ahead of time inside a command that reads or writes files: a word built at run time
                 (a substitution or an expansion it can't work out, eval of one), code it can't see handed to an
                 interpreter, and a recursive read or write rooted at a folder that holds the state folder (home and /
                 included), unless it is shown not to go that deep (find -maxdepth)
  (None, "")     the rest. Commands that read or write no file (echo, printf, kill, test, …) never ask for a word they
                 can't work out, and git only where it can be pointed elsewhere (-C, --git-dir, -F, --no-index, …)

This is a second line, not the wall: code can build a path from pieces nothing reads ahead of time (a script file it
wrote, inline code that computes a name). The wall is the hub's own record and its proof (hub_orch.ask_hub, audit).
"""
import os, re

NAMES = ("orch", "orch-ledger", "evidence", "orch-key", "claude-hooks-orch.json", "roles-key", "roles-ledger.json", "access", "push")  # access: paired devices (hub_access.py); push: the iPhone's registry and what was sent (hub_apns.py)
ENV_MARKERS = ("HUB_STATE", "HUB_ORCH", "HUB_ROLES_FILE")  # names of variables that lead to the hub's files, as code spells them
NAME_MARKERS = ("orch-key", "orch-ledger", "roles-key", "roles-ledger", "claude-hooks-orch")
_ENV_SPELLED = re.compile(r"\$\{?(HOME|HUB_STATE|HUB_ORCH|HUB_ROLES_FILE)\}?(?![A-Za-z0-9_])")
_PATHLIKE = re.compile(r"/[^\s'\"`;|&()<>,=:\\]*")  # a path inside a word: from a slash to what ends a path in code or a command
_PATHEND = re.compile(r"[\s'\"`;|&()<>,=:\\]")
_HOSTLIKE = re.compile(r"\[[0-9a-f:.]+\]|(?<![0-9a-z:])::(?:ffff:)?[0-9a-f.:]*|[a-z0-9_-]+(?:\.[a-z0-9_-]*)*")


def _loopback(host: str) -> bool:
    """A host that reaches this Mac itself, normalised as the resolver would read it."""
    import ipaddress, socket
    h = host.strip().strip("[]").rstrip(".").lower()
    if not h:
        return False
    if h == "localhost" or h.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return ip.is_loopback or ip.is_unspecified
    except ValueError:
        pass
    if re.fullmatch(r"(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+)){0,3}", h):
        try:
            packed = socket.inet_aton(h)  # takes 127.1, 2130706433, 0x7f000001, 0177.0.0.1 as connect() does
        except OSError:
            return False
        return packed[0] == 127 or packed == b"\0\0\0\0"
    return False
_SETTINGS = (".claude/settings.json", ".claude/settings.local.json")  # Claude Code's own settings: hooks can be switched off there
ASK_HUB = "Context Hub: this calls the hub as you; an approval sent this way would count as yours, so the person is asked."
ASK_HUB_FILE = ("Context Hub: this request's address is in a file the hub can't read ahead of time; it could call the hub as you, "
                "so the person is asked.")
REQUESTERS = {"curl", "wget", "nc", "ncat", "netcat", "socat", "telnet"}
ASK_SETTINGS = "Context Hub: this writes Claude Code's settings, which could switch the hub's guards off for this session; the person is asked."
# what reads a file and writes none (a settings file named to one of them is only read)
READERS = {"cat", "less", "more", "head", "tail", "grep", "egrep", "fgrep", "rg", "ag", "jq", "yq", "wc", "diff", "cmp", "file", "stat", "ls",
           "bat", "view", "md5", "md5sum", "shasum", "sha1sum", "sha256sum", "od", "xxd", "hexdump", "strings", "test", "[", "[[", "echo",
           "printf", "realpath", "dirname", "basename", "readlink", "du", "nl", "column", "sort", "uniq", "python3 -m json.tool", "plutil -p",
           "open", "code"}
GIT_WRITES = {"checkout", "restore", "apply", "am", "mv", "rm", "stash", "reset", "switch", "merge", "rebase", "cherry-pick", "revert", "pull",
              "clone", "worktree", "read-tree", "update-index", "config"}

ASK_BUILT = ("Context Hub: this command builds a path the hub can't read ahead of time ({}); it could reach the hub's own records, "
             "so the person is asked.")
ASK_CODE = ("Context Hub: this command hands an interpreter code the hub can't read ahead of time ({}); it could reach the hub's own "
            "records, so the person is asked.")
ASK_TREE = ("Context Hub: this command reads or writes everything under {}, which holds the hub's own records; the person is asked. "
            "Point it at the folder you need instead.")
ASK_UNREADABLE = "Context Hub: the hub can't read this command ahead of time (its quoting doesn't close); it could reach the hub's own records, so the person is asked."


class Unparsable(ValueError):
    pass


class Unknown:
    """A piece of a word the guard can't work out ahead of time."""
    __slots__ = ("why",)

    def __init__(self, why):
        self.why = why


class Under:
    """A piece that stands for paths somewhere below a folder (git ls-files, find <dir>, ls <dir>)."""
    __slots__ = ("dir",)

    def __init__(self, folder):
        self.dir = folder


# ── the places ──

def _case_blind(path: str) -> bool:
    """Whether the file system the path is on ignores letter case (APFS and HFS+ as macOS formats them do)."""
    head, tail = os.path.split(path.rstrip("/"))
    other = tail.swapcase()
    if not tail or other == tail:
        return False
    try:
        return os.path.samefile(path, os.path.join(head, other))
    except OSError:
        return False


class Places:
    """The hub's own files and folders under each spelling of the state folder, and the home folder."""

    def __init__(self, states, names=NAMES, home="", sockets=(), files=()):
        real = []
        for s in states:
            for x in (os.path.normpath(s), os.path.realpath(s)):
                if x not in real:
                    real.append(x)
        self.blind = any(_case_blind(s) for s in real)
        self.states = [self.key(s) for s in real]
        self.names = [self.key(n) for n in names]
        self.roots = [f"{s}/{n}" if s != "/" else f"/{n}" for s in self.states for n in self.names]
        self.home = self.key(os.path.normpath(home)) if home else ""
        # the hub's socket, when it listens on one: moved aside, deleted or replaced, the hooks can't ask the hub. Its own
        # folder too (the hub wants one of its own, 0700), unless that is a shared one; a folder further up is asked about
        self.sockets = []
        common = {"/", "/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp", os.path.normpath(home) if home else "/",
                  os.path.normpath(os.environ.get("TMPDIR") or "/tmp")}
        for sock in sockets:
            for x in dict.fromkeys((os.path.normpath(sock), os.path.realpath(sock))):
                self.roots.append(self.key(x))
                self.sockets.append(self.key(x))
                folder = os.path.dirname(x)
                if folder not in common and os.path.realpath(folder) not in common and self.key(folder) not in self.states:
                    self.roots.append(self.key(folder))
        self.plain = real  # as spelled, for the names inline code may use
        homes = [os.path.normpath(home), os.path.realpath(home)] if home else []
        self.relative = [s[len(h) + 1:] for s in real for h in homes if s.startswith(h + "/")]
        self.home_plain = os.path.normpath(home) if home else ""
        self.env_values = {"HOME": self.home_plain, **({"HUB_STATE": real[0], "HUB_ORCH": real[0] + "/orch/", "HUB_ROLES_FILE": real[0] + "/orch/"} if real else {})}
        # single files of the hub's outside the state folder: its config (the feature switches, the owner's login or key)
        for f in files:
            for x in dict.fromkeys((os.path.normpath(f), os.path.realpath(f))):
                self.roots.append(self.key(x))
        extra = list(sockets) + list(files)
        self.anchors = list(dict.fromkeys(self.states + [self.key(x) for x in extra] + [self.key(os.path.realpath(x)) for x in extra]))
        self.hub_ports, self.hub_hosts = [], []

    def address(self, server: str = "", origin: str = ""):
        """Where the hub answers, for calls_hub: its port on loopback (from where the hooks ask it, and the config's
        origin) and the origin's own host when that isn't loopback (a tailnet name)."""
        if server.startswith("tcp:"):
            port = server.rpartition(":")[2]
            if port.isdigit():
                self.hub_ports.append(port)
        if origin:
            netloc = origin.split("://", 1)[-1].split("/", 1)[0].lower()
            host, _, port = netloc.rpartition(":") if netloc.count(":") == 1 or netloc.startswith("[") and "]:" in netloc else (netloc, "", "")
            host = host or netloc
            if _loopback(host) and port.isdigit():
                self.hub_ports.append(port)
            elif not _loopback(host) and host:
                self.hub_hosts.append(host)
        self.hub_ports = list(dict.fromkeys(self.hub_ports))
        self.hub_hosts = list(dict.fromkeys(self.hub_hosts))

    def calls_hub(self, text: str) -> bool:
        """Whether the words of one command name the hub's own address: its host name, or a loopback host with its port."""
        if not text or not (self.hub_ports or self.hub_hosts):
            return False
        low = text.lower()
        if any(h in low for h in self.hub_hosts):
            return True
        if not any(re.search(r"(?<![0-9])" + p + r"(?![0-9])", low) for p in self.hub_ports):
            return False
        # the hub's port, with a loopback host in any spelling the system resolver takes: 127.1, 2130706433, 0x7f000001,
        # [::1], [::ffff:127.0.0.1], 0.0.0.0, localhost. (trailing dot), any letter case
        return any(_loopback(m.group(0)) or (":" in m.group(0) and any(_loopback(x) for x in m.group(0).strip("[]").split(":")))
                   for m in _HOSTLIKE.finditer(low))

    def key(self, path: str) -> str:
        if not getattr(self, "blind", False):
            return path
        import unicodedata
        return unicodedata.normalize("NFC", path).casefold()

    def _spellings(self, path: str) -> list:
        out = [os.path.normpath(path)]
        real = os.path.realpath(path)
        if real != out[0]:
            out.append(real)
        return [self.key(x) for x in out]

    def reaches(self, path: str) -> bool:
        """One of the hub's own files or folders, the state folder itself, or a folder above it inside the home folder."""
        for k in self._spellings(path):
            if k in self.states or any(k == r or k.startswith(r + "/") for r in self.roots):
                return True
            if self.home and k.startswith(self.home + "/") and any(s.startswith(k + "/") for s in self.states):
                return True  # a folder above the state folder, inside your home: copying or searching it reaches the key
        return False

    def holds(self, path: str):
        """How many levels below `path` the state folder is, when `path` holds it (the home folder and / included); else None."""
        for k in self._spellings(path):
            for s in self.states + self.sockets:
                if k == s:
                    return 0
                base = k.rstrip("/") + "/"
                if s.startswith(base):
                    return s[len(base):].count("/") + 1
        return None

    def near(self, folder: str) -> bool:
        """Whether a glob under this folder could reach the state folder (so it is worth resolving against the disk)."""
        for k in self._spellings(folder or "/"):
            if any(s == k or s.startswith(k.rstrip("/") + "/") or k.startswith(s + "/") for s in self.states + self.sockets):
                return True
        return False

    def markers(self) -> list:
        """What inline code that isn't shell code would name to reach the hub's files: the variables, the files' own
        names, and the state folder as spelled (whole, and from the home folder)."""
        return list(ENV_MARKERS) + list(NAME_MARKERS) + self.plain + self.relative

    def mentions(self, text: str) -> bool:
        """Whether a word, whatever reads it (an interpreter's command, a URL, a message), spells one of the hub's own
        files or folders or the state folder itself, with file://, ~, $HOME, $HUB_STATE and the like resolved inside it,
        . and .. worked out and letter case folded where the file system ignores it. The files' bare names, without the
        state folder's path, don't count: a grep pattern or a commit message may well name them."""
        if not text or "/" not in text and "~" not in text and "$" not in text:
            return False
        t = text
        if "file:" in t.lower():
            import urllib.parse
            t = urllib.parse.unquote(re.sub(r"(?i)file://(?:localhost)?(?=/)", "", t))
        if "~" in t and self.home_plain:
            t = re.sub(r"(^|[\s'\"=:(,;|&`])~(?=/|$|[\s'\"])", lambda m: m.group(1) + self.home_plain, t)
        if "$" in t:
            t = _ENV_SPELLED.sub(lambda m: self.env_values.get(m.group(1), m.group(0)), t)
        for rel in self.relative:
            if rel and rel in t and self.home_plain:
                t = re.sub(r"(^|[\s'\"=:(,;|&`])(?=" + re.escape(rel) + ")", lambda m: m.group(1) + self.home_plain + "/", t)
        if self.blind:
            t = self.key(t)
        if not any(a in t for a in self.anchors) and "/." not in t and "//" not in t:
            return False
        import fnmatch
        spans = [m.group(0) for m in _PATHLIKE.finditer(t)]
        for a in self.anchors:  # and from each spelling of the state folder on, which may hold a space or a colon itself
            at = t.find(a)
            while at >= 0 and len(spans) < 400:
                end = _PATHEND.search(t, at + len(a))
                spans.append(t[at:end.start() if end else len(t)])
                at = t.find(a, at + 1)
        for span in spans:
            k = "/" + os.path.normpath(span).lstrip("/")
            for s in self.states:
                if k == s:
                    return True
                if k.startswith(s + "/"):
                    first = k[len(s) + 1:].split("/", 1)[0]
                    if any(fnmatch.fnmatchcase(n, first) for n in self.names):
                        return True
            if any(k == r or k.startswith(r + "/") for r in self.roots):
                return True
        return False

    def named_in(self, code: str, names=True) -> bool:
        folded = self.key(code) if self.blind else code
        if any(m in code for m in ENV_MARKERS):
            return True
        if names and any(m in folded for m in NAME_MARKERS):
            return True
        return any(self.key(p) in folded for p in self.plain + self.relative if p)


# ── reading the command: words and operators ──

OPS = ("&&", "||", ";;&", ";;", ";&", "|&", "|", ";", "&", "(", ")")
REDIRS = ("<<<", "<<-", "<<", "&>>", "&>", ">>", ">&", "<&", "<>", ">|", "<", ">")
ENDS = set(" \t\n;&|()<>")


class Word:
    __slots__ = ("parts",)

    def __init__(self, parts):
        self.parts = parts

    def plain(self):
        """The word's text when it is only quoted or unquoted literal text; else None."""
        if all(p[0] in ("lit", "q") for p in self.parts):
            return "".join(p[1] for p in self.parts)
        return None


class Redir:
    __slots__ = ("op", "fd", "target", "body", "quoted")

    def __init__(self, op, fd):
        self.op, self.fd, self.target, self.body, self.quoted = op, fd, None, None, False


def _skip_dq(s, i):
    """s[i] is a double quote: the index after its closing one."""
    i += 1
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            return i + 1
        if c == "$" and s.startswith("$(", i):
            i = _close(s, i + 1) + 1
            continue
        if c == "`":
            i = _backtick(s, i) + 1
            continue
        i += 1
    raise Unparsable("a double quote doesn't close")


def _backtick(s, i):
    """s[i] is a backtick: the index of its closing one."""
    j = i + 1
    while j < len(s):
        if s[j] == "\\":
            j += 2
            continue
        if s[j] == "`":
            return j
        j += 1
    raise Unparsable("a backtick doesn't close")


def _heredoc_word(s, i):
    """At s[i], the delimiter word after << (or <<-): (the delimiter, quoted, index after it)."""
    while i < len(s) and s[i] in " \t":
        i += 1
    out, quoted = [], False
    while i < len(s) and s[i] not in ENDS:
        c = s[i]
        if c in "'\"":
            j = s.find(c, i + 1)
            if j < 0:
                raise Unparsable("a quote doesn't close")
            out.append(s[i + 1:j])
            quoted, i = True, j + 1
        elif c == "\\" and i + 1 < len(s):
            out.append(s[i + 1])
            quoted, i = True, i + 2
        else:
            out.append(c)
            i += 1
    return "".join(out), quoted, i


def _heredoc_body(s, i, delim, strip):
    """From s[i] (the start of the line after the heredoc's command): (its body, the index after the delimiter line)."""
    lines = []
    while i <= len(s):
        j = s.find("\n", i)
        line = s[i:] if j < 0 else s[i:j]
        nxt = len(s) + 1 if j < 0 else j + 1
        if (line.lstrip("\t") if strip else line) == delim:
            return "\n".join(lines) + ("\n" if lines else ""), min(nxt, len(s))
        lines.append(line.lstrip("\t") if strip else line)
        i = nxt
    return "\n".join(lines), len(s)  # bash warns and takes the rest of the input


def _close(s, i):
    """s[i] is "(": the index of the ")" that closes it, past quotes, nested substitutions and heredocs."""
    depth, pending = 0, []
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "'":
            j = s.find("'", i + 1)
            if j < 0:
                raise Unparsable("a single quote doesn't close")
            i = j + 1
            continue
        if c == '"':
            i = _skip_dq(s, i)
            continue
        if c == "`":
            i = _backtick(s, i) + 1
            continue
        if c == "<" and s.startswith("<<", i) and not s.startswith("<<<", i):
            strip = s.startswith("<<-", i)
            delim, _, i = _heredoc_word(s, i + (3 if strip else 2))
            if delim:
                pending.append((delim, strip))
            continue
        if c == "\n" and pending:
            i += 1
            for delim, strip in pending:
                _, i = _heredoc_body(s, i, delim, strip)
            pending = []
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise Unparsable("a parenthesis doesn't close")


ANSI = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}


def _ansi(s, i):
    """s[i:i+2] is $': (the text it stands for, the index after its closing quote)."""
    out, i = [], i + 2
    while i < len(s):
        c = s[i]
        if c == "'":
            return "".join(out), i + 1
        if c == "\\" and i + 1 < len(s):
            d = s[i + 1]
            if d in ANSI:
                out.append(ANSI[d])
                i += 2
            elif d == "x" or d in "uU":
                most = {"x": 2, "u": 4, "U": 8}[d]
                m = re.match(r"[0-9a-fA-F]{1,%d}" % most, s[i + 2:])
                if m:
                    try:
                        out.append(chr(int(m.group(), 16)))
                    except ValueError:
                        pass
                    i += 2 + len(m.group())
                else:
                    out.append("\\" + d)
                    i += 2
            elif d in "01234567":
                m = re.match(r"[0-7]{1,3}", s[i + 1:])
                out.append(chr(int(m.group(), 8) & 0xFF))
                i += 1 + len(m.group())
            elif d == "c" and i + 2 < len(s):
                out.append(chr(ord(s[i + 2]) & 31))
                i += 3
            else:
                out.append("\\" + d)
                i += 2
        else:
            out.append(c)
            i += 1
    raise Unparsable("a $' quote doesn't close")


def _dollar(s, i, parts):
    """s[i] is $: adds what it stands for to parts; returns the index after it."""
    nxt = s[i + 1:i + 2]
    if s.startswith("$((", i):
        end = _close(s, i + 1)
        parts.append(("arith", s[i + 3:end - 1]))
        return end + 1
    if nxt == "(":
        end = _close(s, i + 1)
        parts.append(("cmd", s[i + 2:end]))
        return end + 1
    if nxt == "{":
        depth, j = 0, i + 1
        while j < len(s):
            c = s[j]
            if c == "\\":
                j += 2
                continue
            if c == "'":
                k = s.find("'", j + 1)
                j = (k if k >= 0 else len(s)) + 1
                continue
            if c == '"':
                j = _skip_dq(s, j)
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    parts.append(("var", s[i + 2:j]))
                    return j + 1
            j += 1
        raise Unparsable("a ${ doesn't close")
    if nxt == "'":
        text, j = _ansi(s, i)
        parts.append(("q", text))
        return j
    if nxt == '"':
        return _dq(s, i + 1, parts)
    m = re.match(r"[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!-]", s[i + 1:])
    if m:
        parts.append(("var", m.group()))
        return i + 1 + len(m.group())
    parts.append(("q", "$"))
    return i + 1


def _dq(s, i, parts):
    """s[i] is a double quote: adds its pieces to parts; returns the index after the closing quote."""
    i += 1
    text = []
    while i < len(s):
        c = s[i]
        if c == '"':
            if text:
                parts.append(("q", "".join(text)))
            return i + 1
        if c == "\\" and i + 1 < len(s):
            d = s[i + 1]
            if d in '$`"\\':
                text.append(d)
            elif d != "\n":
                text.append("\\" + d)
            i += 2
            continue
        if c == "$" or c == "`":
            if text:
                parts.append(("q", "".join(text)))
                text = []
            if c == "$":
                i = _dollar(s, i, parts)
            else:
                j = _backtick(s, i)
                parts.append(("cmd", s[i + 1:j].replace("\\`", "`")))
                i = j + 1
            continue
        text.append(c)
        i += 1
    raise Unparsable("a double quote doesn't close")


def _word(s, i):
    """A word from s[i]: (Word, the index after it)."""
    parts, lit = [], []

    def flush():
        if lit:
            parts.append(("lit", "".join(lit)))
            lit.clear()
    while i < len(s):
        c = s[i]
        if c in ENDS:
            if c in "<>" and s[i + 1:i + 2] == "(" and not lit and not parts:
                pass  # a process substitution starts a word: read below
            else:
                break
        if c == "\\":
            if s[i + 1:i + 2] == "\n":
                i += 2
                continue
            flush()
            parts.append(("q", s[i + 1:i + 2]))
            i += 2
        elif c == "'":
            j = s.find("'", i + 1)
            if j < 0:
                raise Unparsable("a single quote doesn't close")
            flush()
            parts.append(("q", s[i + 1:j]))
            i = j + 1
        elif c == '"':
            flush()
            i = _dq(s, i, parts)
        elif c == "$":
            flush()
            i = _dollar(s, i, parts)
        elif c == "`":
            flush()
            j = _backtick(s, i)
            parts.append(("cmd", s[i + 1:j].replace("\\`", "`")))
            i = j + 1
        elif c in "<>" and s[i + 1:i + 2] == "(":
            flush()
            end = _close(s, i + 1)
            parts.append(("proc", s[i + 2:end]))
            i = end + 1
        else:
            lit.append(c)
            i += 1
    flush()
    return Word(parts), i


def lex(s: str) -> list:
    """The command as a list of Word, Redir and operator strings ("\\n" for a new line)."""
    out, pending, i = [], [], 0
    while i < len(s):
        c = s[i]
        if c in " \t":
            i += 1
            continue
        if c == "\\" and s[i + 1:i + 2] == "\n":
            i += 2
            continue
        if c == "\n":
            out.append("\n")
            i += 1
            for r, delim, strip in pending:
                r.body, i = _heredoc_body(s, i, delim, strip)
            pending = []
            continue
        if c == "#":  # at the start of a word: a comment
            j = s.find("\n", i)
            i = len(s) if j < 0 else j
            continue
        m = re.match(r"\d+(?=[<>])", s[i:])
        fd = None
        if m:
            fd, i = m.group(), i + len(m.group())
        op = next((r for r in REDIRS if s.startswith(r, i)), None)
        if op and not (op in ("<", ">") and s[i + 1:i + 2] == "("):
            r = Redir(op, fd)
            i += len(op)
            if op in ("<<", "<<-"):
                delim, r.quoted, i = _heredoc_word(s, i)
                pending.append((r, delim, op == "<<-"))
            else:
                while i < len(s) and s[i] in " \t":
                    i += 1
                if op in (">&", "<&") and re.match(r"\d+-?(?=[\s;&|()<>]|$)|-(?=[\s;&|()<>]|$)", s[i:]):
                    r.target = None  # a descriptor copied, not a file
                    i += len(re.match(r"\d+-?|-", s[i:]).group())
                else:
                    r.target, i = _word(s, i)
            out.append(r)
            continue
        if fd is not None:
            i -= len(fd)
        op = next((o for o in OPS if s.startswith(o, i)), None)
        if op:
            out.append(op)
            i += len(op)
            continue
        w, i = _word(s, i)
        out.append(w)
    for r, delim, strip in pending:
        r.body = ""
    return out


# ── working words out ──

GLOB = re.compile(r"[*?\[]")
NUMBERS = "0"  # what a command that prints only numbers stands for


def _braces(word: str, most: int = 64) -> list:
    out, todo = [], [word]
    while todo and len(out) + len(todo) <= most:
        w = todo.pop()
        m = re.search(r"\{([^{}]*,[^{}]*)\}", w)
        if not m:
            # a sequence: numbers ({1..9}, {01..10..2}) or letters ({d..f}, {a..z..3}), as bash spells them
            m2 = re.search(r"\{(-?\d+|[A-Za-z])\.\.(-?\d+|[A-Za-z])(?:\.\.(-?\d+))?\}", w)
            if m2 and m2.group(1).isalpha() == m2.group(2).isalpha():
                letters = m2.group(1).isalpha()
                a, b = (ord(m2.group(1)), ord(m2.group(2))) if letters else (int(m2.group(1)), int(m2.group(2)))
                by = abs(int(m2.group(3) or 1)) or 1
                if abs(b - a) // by < most:
                    width = max(len(m2.group(1).lstrip("-")), len(m2.group(2).lstrip("-"))) if not letters and (
                        m2.group(1).lstrip("-").startswith("0") or m2.group(2).lstrip("-").startswith("0")) else 0
                    seq = range(a, b + 1, by) if b >= a else range(a, b - 1, -by)
                    todo += [w[:m2.start()] + (chr(n) if letters else str(n).zfill(width)) + w[m2.end():] for n in seq]
                    continue
            out.append(w)
            continue
        todo += [w[:m.start()] + part + w[m.end():] for part in m.group(1).split(",")]
    return out + todo


def _join(pieces) -> tuple:
    out = []
    for p in pieces:
        if isinstance(p, str):
            if p == "":
                continue
            if out and isinstance(out[-1], str):
                out[-1] += p
                continue
        out.append(p)
    return tuple(out)


def value_of(cand):
    """A candidate's value: a str when it is all known, an Under when it is one, else an Unknown."""
    pieces, _ = cand
    if all(isinstance(p, str) for p in pieces):
        return "".join(pieces)
    if len(pieces) == 1 and isinstance(pieces[0], Under):
        return pieces[0]
    return next((p for p in pieces if isinstance(p, Unknown)), None) or Unknown("a path joined to a list of files")


class Shell:
    """What the guard knows while it reads one command: the folder, the variables, what it found.

    `observe`, when set (hub_handover.py), is called with ("run", sh, (texts, stdin)) for each simple command as read,
    its wrappers still on (each word's one known value, or None; stdin as `command` has it), and ("write", sh, path) for each file a redirection
    writes. It only watches: what it is told changes nothing here."""
    MOST = 64
    observe = None

    def __init__(self, cwd, env, places, depth=0, positional=None):
        self.cwd = cwd
        self.env = env  # name -> list of candidates (tuples of pieces); absent: not set
        self.places = places
        self.depth = depth
        self.positional = positional  # [candidates…] for $0, $1, …; None: not known
        self.verdict, self.why = None, ""
        self.procs = {}  # /dev/fd/N -> what the process substitution prints (candidates)
        self.bodies = []  # every heredoc of the whole command, as text

    def child(self, positional=None):
        sub = Shell(self.cwd, dict(self.env), self.places, self.depth + 1, positional)
        sub.bodies = self.bodies
        sub.observe = self.observe
        return sub

    def found(self, verdict, why):
        if verdict == "deny" or (verdict == "ask" and self.verdict is None):
            if self.verdict != "deny":
                self.verdict, self.why = verdict, why

    def take(self, sub):
        if sub.verdict:
            self.found(sub.verdict, sub.why)

    # variables
    def var(self, spec: str) -> list:
        """The candidates a ${…} or $name stands for (each a tuple of pieces)."""
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*|[0-9]+|[@*#?$!-])(?:(:?[-=+?])(.*))?$", spec, re.S)
        if spec.startswith("#") and len(spec) > 1:
            return [(NUMBERS,)]
        if not m:
            m2 = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)(%%|%|##|#)(.*)$", spec, re.S)
            if m2:
                return self._trim(m2.group(1), m2.group(2), m2.group(3))
            return [(Unknown(f"${{{spec}}}"),)]
        name, op, word = m.group(1), m.group(2), m.group(3)
        if name in ("?", "#", "$", "!", "RANDOM", "LINENO", "SECONDS", "PPID", "UID", "EUID"):
            here = [(NUMBERS,)]
        elif name == "-":
            here = [("",)]
        elif name.isdigit() or name in ("@", "*"):
            pos = self.positional
            if pos is None:
                here = None
            elif name in ("@", "*"):
                here = [c for got in pos[1:] for c in got] or [("",)]
            else:
                n = int(name)
                here = pos[n] if n < len(pos) else [("",)]
        else:
            here = self.env.get(name)
        if op is None:
            return here if here is not None else [(Unknown(f"${name}, a variable the hub doesn't know"),)]
        if here is None:
            set_, empty = False, True
        else:
            set_ = True
            empty = all(c == ("",) or c == () for c in here)
        alt = None
        if op in ("-", "=", ":-", ":=", "+", ":+", "?", ":?"):
            alt = [c[0] for c in self.expand(self.parse_inner(word))]
        if op in (":-", ":="):
            got = alt if (not set_ or empty) else here
        elif op in ("-", "="):
            got = alt if not set_ else here
        elif op == ":+":
            got = [("",)] if (not set_ or empty) else alt
        elif op == "+":
            got = [("",)] if not set_ else alt
        else:
            got = here if set_ else [("",)]
        if op in ("=", ":=") and got is alt and not name.isdigit():
            self.env[name] = list(alt)
        if got is None:
            return [(Unknown(f"${name}, a variable the hub doesn't know"),)]
        return got

    def _trim(self, name, op, pattern):
        import fnmatch
        here = self.env.get(name)
        if here is None:
            return [(Unknown(f"${name}, a variable the hub doesn't know"),)]
        out = []
        for c in here:
            if not all(isinstance(p, str) for p in c):
                out.append((Unknown(f"${{{name}{op}…}}"),))
                continue
            v = "".join(c)
            cuts = range(len(v) + 1)
            if op in ("#", "##"):
                order = list(cuts) if op == "#" else list(reversed(cuts))
                hit = next((n for n in order if fnmatch.fnmatchcase(v[:n], pattern)), None)
                out.append((v[hit:] if hit is not None else v,))
            else:
                order = list(reversed(cuts)) if op == "%" else list(cuts)
                hit = next((n for n in order if fnmatch.fnmatchcase(v[n:], pattern)), None)
                out.append((v[:hit] if hit is not None else v,))
        return out

    @staticmethod
    def parse_inner(word: str) -> Word:
        """The word inside ${X:-word}, read as a word (its own quotes and expansions)."""
        try:
            w, _ = _word(word.replace(" ", "\\ ").replace("\t", "\\\t"), 0) if word else (Word([]), 0)
        except Unparsable:
            return Word([("q", word)])
        return w

    def expand(self, word: Word) -> list:
        """A word's candidates: [(pieces, globs)] where pieces is a tuple of str, Unknown and Under."""
        cands = [((), False)]
        for n, (kind, text) in enumerate(word.parts):
            if kind == "lit":
                t = text
                if n == 0 and t.startswith("~"):
                    head, sep, rest = t.partition("/")
                    if head == "~":
                        home = self.env.get("HOME")
                        base = "".join(home[0]) if home and all(isinstance(p, str) for p in home[0]) else os.path.expanduser("~")
                        t = base + sep + rest
                    elif head == "~+" and isinstance(self.cwd, str):
                        t = self.cwd + sep + rest
                    elif head in ("~-",):
                        t = None
                    else:
                        t = os.path.expanduser(head) + sep + rest
                if t is None:
                    alts = [((Unknown("~-"),), False)]
                else:
                    alts = [((b,), bool(GLOB.search(b))) for b in (_braces(t) if "{" in t else [t])]
            elif kind == "q":
                alts = [((text,), False)]
            elif kind == "var":
                alts = [(c, False) for c in self.var(text)]
            elif kind == "cmd":
                alts = [(c, False) for c in self.substitute(text)]
            elif kind == "arith":
                self.substitute(text, arith=True)
                alts = [((NUMBERS,), False)]
            elif kind == "proc":
                got = self.substitute(text)
                fd = f"/dev/fd/{63 - len(self.procs)}"
                self.procs[fd] = got
                alts = [((fd,), False)]
            else:
                alts = [((Unknown(kind),), False)]
            nxt = [(a + b, g or h) for a, g in cands for b, h in alts]
            if len(nxt) > self.MOST:
                return [((Unknown("too many spellings to follow"),), False)]
            cands = nxt
        return [(_join(p), g) for p, g in cands]

    def text_of(self, word: Word):
        """A word's one known value, or None."""
        cands = self.expand(word)
        if len(cands) == 1:
            v = value_of(cands[0])
            if isinstance(v, str):
                return v
        return None

    def substitute(self, text: str, arith=False) -> list:
        """A command substitution: read as commands of their own (what they reach counts), and what they print, as
        candidates, where that can be worked out."""
        if self.depth >= 4:
            self.found("ask", ASK_BUILT.format("commands nested too deep to follow"))
            return [(Unknown("nested too deep"),)]
        if arith:
            return [(NUMBERS,)]
        sub = self.child(self.positional)
        out = run(text, sub, want_output=True)
        self.take(sub)
        if out is None:
            return [(Unknown("the output of $(…)"),)]
        return [_join(c[:-1] + (c[-1].rstrip("\n"),)) if c and isinstance(c[-1], str) else c for c in out]


# ── what commands do ──

PURE = {"echo", "printf", "true", "false", ":", "test", "[", "[[", "]]", "sleep", "cd", "pushd", "popd", "export", "declare", "typeset",
        "local", "readonly", "read", "set", "unset", "shift", "exit", "return", "break", "continue", "wait", "kill", "killall", "pkill",
        "pgrep", "jobs", "fg", "bg", "disown", "which", "type", "hash", "alias", "unalias", "whoami", "id", "uname", "hostname", "pwd",
        "basename", "dirname", "expr", "seq", "yes", "tput", "clear", "let", "trap", "umask", "ulimit", "getopts", "printenv", "sw_vers",
        "nproc", "uptime", "ps", "lsof", "sysctl", "tty", "stty", "logname", "groups", "date", "cal", "tr", "bc", "say", "mapfile",
        "readarray", "shopt", "setopt", "unsetopt", "builtin", "caller", "dirs", "enable", "help", "times", "compgen", "complete"}
KEYWORDS = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "!", "{", "}", "time", "esac", "coproc", "function"}
SHELLS = re.compile(r"^(bash|sh|zsh|dash|ksh|mksh|fish|ash|busybox)$")
LANGS = re.compile(r"^(python[0-9.]*|pypy[0-9.]*|perl[0-9.]*|ruby[0-9.]*|node|nodejs|osascript|php[0-9.]*|lua[0-9.]*|luajit|tclsh[0-9.]*"
                   r"|wish|swift|deno|bun|Rscript|julia|irb|jshell|groovy|elixir|erl|ghc|runghc|R)$")
STREAM = re.compile(r"^(awk|gawk|mawk|nawk|sed|gsed|jq|yq)$")  # a program text, then files
# wrappers: the options that take a value; what follows them is the command they run
WRAPPERS = {"sudo": {"-u", "-g", "-C", "-h", "-p", "-U", "-r", "-t", "-D", "-R", "-T"}, "doas": {"-u", "-C"},
            "env": {"-u", "-C", "-P", "-S", "--unset", "--chdir"}, "nice": {"-n"}, "nohup": set(), "time": {"-f", "-o"},
            "command": set(), "builtin": set(), "exec": {"-a"}, "caffeinate": {"-t", "-w"}, "stdbuf": {"-i", "-o", "-e"},
            "timeout": {"-s", "-k", "--signal", "--kill-after"}, "gtimeout": {"-s", "-k"}, "xargs": {"-I", "-n", "-P", "-L", "-d", "-E", "-s", "-a", "-J", "-R", "-S"},
            "ionice": {"-c", "-n", "-p"}, "chrt": set(), "taskset": set(), "watch": {"-n", "-d"}, "arch": set(), "unbuffer": set(),
            "script": set(), "systemd-run": set(), "flock": {"-w", "-E"}, "chronic": set(), "ltrace": {"-o"}, "strace": {"-o", "-e"},
            "dtruss": set(), "sandbox-exec": {"-f", "-n", "-p", "-D"}}
TAKES_FIRST = {"timeout": 1, "gtimeout": 1, "chrt": 1, "taskset": 1, "flock": 1}  # a positional value before the command
RECURSIVE_FLAG = {"grep": "rR", "egrep": "rR", "fgrep": "rR", "ggrep": "rR", "ugrep": "rR", "cp": "rRa", "gcp": "rRa", "scp": "r",
                  "rsync": "ra", "rm": "rR", "chmod": "R", "chown": "R", "chgrp": "R", "chflags": "R", "zip": "r", "xattr": "r",
                  "setfacl": "R"}
RECURSIVE_WORD = {"grep": ("--recursive", "--dereference-recursive", "--directories=recurse"), "cp": ("--recursive", "--archive"),
                  "rsync": ("--recursive", "--archive"), "rm": ("--recursive",), "chmod": ("--recursive",), "chown": ("--recursive",)}
GIT_ELSEWHERE = {"-C", "--git-dir", "--work-tree", "--exec-path", "--namespace", "--super-prefix", "-c", "--config-env"}
GIT_RISKY = {"apply", "am", "archive", "bundle", "format-patch", "worktree", "clone", "init", "submodule", "config", "difftool",
             "mergetool", "send-email", "fast-import", "hash-object", "update-index", "credential", "daemon", "instaweb", "filter-branch",
             "notes", "replace", "maintenance", "sparse-checkout", "--no-index", "-F", "--file", "-t", "--template", "--output", "-o",
             "--output-directory", "--pathspec-from-file", "--git-dir", "--work-tree"}


def _short(arg: str, letters: str) -> bool:
    """A cluster of short options (-rn, -Rl) holding one of `letters`."""
    return bool(arg) and arg.startswith("-") and not arg.startswith("--") and len(arg) > 1 and any(c in letters for c in arg[1:])


def _git_top(cwd):
    if not isinstance(cwd, str):
        return None
    here = cwd
    for _ in range(64):
        if os.path.exists(os.path.join(here, ".git")):
            return here
        up = os.path.dirname(here)
        if up == here:
            return None
        here = up
    return None


def _printf(fmt: str, args: list):
    """printf's output for the formats that are plain (%s, %d, %%, \\n…), or None."""
    fmt = fmt.encode("latin-1", "backslashreplace").decode("unicode_escape", "ignore") if "\\" in fmt else fmt
    pieces = re.split(r"(%[-+ 0#]*\d*(?:\.\d+)?[a-zA-Z%])", fmt)
    specs = [p for p in pieces[1::2] if p != "%%"]
    if any(p[-1] not in "sdibu%" for p in specs):
        return None
    out, args = [], list(args)
    while True:
        for n, p in enumerate(pieces):
            if n % 2 == 0:
                out.append(p)
            elif p == "%%":
                out.append("%")
            else:
                a = args.pop(0) if args else ""
                if p[-1] == "b" and "\\" in a:
                    a = a.encode("latin-1", "backslashreplace").decode("unicode_escape", "ignore")
                out.append(a if p[-1] in "sb" else (re.sub(r"[^0-9-]", "", a) or "0"))
        if not args or not specs:
            break
    return "".join(out)


class Cmd:
    """One simple command as read: its words and redirections, and what feeds it."""
    __slots__ = ("words", "redirs")

    def __init__(self):
        self.words, self.redirs = [], []


def split(tokens: list) -> list:
    """[(Cmd, the operator after it)], with ("(", ")") kept as their own entries."""
    out, cmd = [], Cmd()
    for t in tokens:
        if isinstance(t, Word):
            cmd.words.append(t)
        elif isinstance(t, Redir):
            cmd.redirs.append(t)
        else:
            if cmd.words or cmd.redirs:
                out.append((cmd, "" if t in ("(", ")") else t))
                cmd = Cmd()
            elif out and t not in ("(", ")") and out[-1][0] is not None and not out[-1][1]:
                out[-1] = (out[-1][0], t)
            if t in ("(", ")"):
                out.append((None, t))
    if cmd.words or cmd.redirs:
        out.append((cmd, ""))
    return out


def run(text: str, sh: Shell, want_output=False):
    """Read every command of `text` in `sh`; with want_output, what the last one prints (candidates), or None."""
    try:
        tokens = lex(text)
    except Unparsable:
        if sh.places.named_in(text, names=False) or sh.places.mentions(text):
            sh.found("deny", "")
        else:
            sh.found("ask", ASK_UNREADABLE)
        return None
    stack, feed, last = [], None, None
    for cmd, op in split(tokens):
        if cmd is None:
            if op == "(":
                stack.append((sh.cwd, dict(sh.env)))
            elif op == ")" and stack:
                sh.cwd, sh.env = stack.pop()
            feed = None
            continue
        last = command(cmd, sh, feed)
        feed = last if op in ("|", "|&") else None
        if op in ("|", "|&") and last is None:
            feed = [(Unknown("the output of a command before the pipe"),)]
        if sh.verdict == "deny":
            return None
    return last if want_output else None


def command(cmd: Cmd, sh: Shell, feed):
    """Read one simple command: what it reaches is noted in `sh`; returns what it prints (candidates) when that can be
    worked out, else None. `feed`: what comes in on its standard input from a pipe (candidates), or None."""
    places = sh.places
    words = list(cmd.words)
    stdin = feed
    for r in cmd.redirs:
        if r.op in ("<<", "<<-"):
            body = r.body or ""
            stdin = [((body,) if r.quoted or not re.search(r"[$`]", body) else (Unknown("a heredoc with expansions"),))]
            if not r.quoted and re.search(r"\$\(|`", body):
                sub = sh.child(sh.positional)
                for m in re.finditer(r"\$\(", body):
                    try:
                        end = _close(body, m.start() + 1)
                        run(body[m.start() + 2:end], sub)
                    except Unparsable:
                        pass
                sh.take(sub)
        elif r.op == "<<<":
            got = sh.expand(r.target) if r.target else [("",)]
            stdin = [(c[0] + ("\n",)) for c in got]
        elif r.target is not None:
            for c in sh.expand(r.target):
                v = value_of(c)
                _path(sh, v, c[1], pure=False, what="redirect")
                if sh.observe and r.op not in ("<", "<&") and isinstance(v, str):
                    sh.observe("write", sh, v)
                if r.op not in ("<", "<&") and isinstance(v, str) and _settings_named(v):
                    sh.found("ask", ASK_SETTINGS)
    # keywords, loops
    while words and words[0].plain() in KEYWORDS:
        words.pop(0)
    if not words:
        return None
    head = words[0].plain()
    if head in ("for", "select"):
        name = words[1].plain() if len(words) > 1 else None
        if name and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
            if len(words) > 2 and words[2].plain() == "in":
                vals = []
                for w in words[3:]:
                    vals += [c[0] for c in sh.expand(w)]
                sh.env[name] = vals[:Shell.MOST] or [("",)]
            else:
                sh.env[name] = sh.positional[1] if sh.positional and len(sh.positional) > 1 else [(Unknown(f"${name}, a loop's variable"),)]
        elif head == "for":
            for w in words[1:]:
                sh.expand(w)
        return None
    if head == "case":
        for w in words[1:2]:
            sh.expand(w)
        return None
    # assignments before the command
    assigned = {}
    while words:
        m = _assignment(words[0])
        if not m:
            break
        name, value = m
        cands = _assign_value(sh, value)
        for c in cands:
            v = value_of(c)
            if isinstance(v, str):
                for part in v.split(":") if ":" in v else [v]:
                    if part and _absolute(sh, part) and places.reaches(_absolute(sh, part)):
                        sh.found("deny", "")
        assigned[name] = [c[0] for c in cands]
        words.pop(0)
    if not words:
        sh.env.update(assigned)
        return None
    sh.env.update(assigned)  # for the command alone, in the shell; kept here, which can only make more of it known
    args = [sh.expand(w) for w in words]
    return _run_args(sh, args, stdin, words)


def _assignment(word: Word):
    if not word.parts or word.parts[0][0] != "lit":
        return None
    m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)(\+?=)(.*)$", word.parts[0][1], re.S)
    if not m:
        return None
    rest = [("lit", m.group(3))] if m.group(3) else []
    return m.group(1), Word(rest + list(word.parts[1:]))


def _assign_value(sh: Shell, value: Word) -> list:
    return [(c[0], False) for c in sh.expand(value)] if value.parts else [(("",), False)]


def _absolute(sh: Shell, path: str):
    if os.path.isabs(path):
        return path
    if isinstance(sh.cwd, str):
        return os.path.join(sh.cwd, path)
    return None


def _blind_pattern(path: str) -> str:
    """A glob pattern that matches any letter case (letters outside brackets as [aA]), for a file system that ignores it:
    the shell may be told to glob that way too (nocaseglob, zsh's (#i))."""
    out, inside = [], False
    for c in path:
        if c == "[":
            inside = True
        elif c == "]":
            inside = False
        out.append(f"[{c.lower()}{c.upper()}]" if c.isalpha() and not inside and c.lower() != c.upper() else c)
    return "".join(out)


def _glob(sh: Shell, path: str) -> list:
    import glob
    literal = os.path.dirname(re.split(r"[*?\[]", path, 1)[0])
    if not sh.places.near(literal or "/"):
        return [path]
    deep = "**" in path
    if deep and sh.places.holds(literal or "/"):
        # a ** from above the state folder reaches into all of it (zsh, bash's globstar): asked; one level is still
        # looked at below, as a plain * would be, so what that plainly reaches is refused
        sh.found("ask", ASK_TREE.format(os.path.normpath(literal or "/")))
        deep = False
    pattern = _blind_pattern(path) if sh.places.blind else path
    found = []
    for hit in glob.iglob(pattern, recursive=deep):
        found.append(hit)
        if len(found) >= 2000:
            break
    return found + [path]


def _path(sh: Shell, v, globs: bool, pure: bool, what="word"):
    """Judge one candidate of a word as a path: deny when it reaches the hub's files, ask when it can't be worked out
    (unless the command reads and writes no file)."""
    places = sh.places
    if isinstance(v, str):
        pieces = [v] + ([v.split("=", 1)[1]] if "=" in v else [])
        if ":" in v:
            pieces += [x for x in re.split(r"[:=]", v) if x.startswith(("/", "~"))]
        for piece in pieces:
            if piece.startswith("~"):
                piece = os.path.expanduser(piece)
            if not piece:
                continue
            full = _absolute(sh, piece)
            if full is None:
                if not pure and not piece.startswith("-"):
                    sh.found("ask", ASK_BUILT.format("a path in a folder it couldn't work out, after a cd"))
                continue
            for p in (_glob(sh, full) if globs or GLOB.search(full) else [full]):
                if places.reaches(p):
                    sh.found("deny", "")
                    return
    elif isinstance(v, Under):
        if v.dir is None or places.reaches(v.dir):
            sh.found("deny" if v.dir else "ask", "" if v.dir else ASK_BUILT.format("a list of files from a folder it couldn't work out"))
        elif places.holds(v.dir) is not None and not pure:
            sh.found("ask", ASK_TREE.format(v.dir))
    elif not pure:
        sh.found("ask", ASK_BUILT.format(v.why if isinstance(v, Unknown) else "a word it can't work out"))


def _texts(args) -> list:
    """Each argument's one known value, or None."""
    out = []
    for cands in args:
        v = value_of(cands[0]) if len(cands) == 1 else None
        out.append(v if isinstance(v, str) else None)
    return out


def _strip_wrappers(sh: Shell, args: list, texts: list):
    """Leading wrappers (sudo, env, nice, timeout, xargs, …) and their options taken off: (args, texts, xargs?, cwd).
    xargs is its replace string (-I, -J) when it has one, else True."""
    xargs, cwd = False, None
    while texts and texts[0] is not None and os.path.basename(texts[0]) in WRAPPERS:
        name = os.path.basename(texts[0])
        takes = WRAPPERS[name]
        args, texts = args[1:], texts[1:]
        if name == "xargs":
            xargs = True
        if name == "command" and texts and texts[0] in ("-v", "-V"):
            return [], [], xargs, cwd  # a question about a name, nothing runs
        while texts:
            t = texts[0]
            if t is None:
                break
            if name == "env" and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t):
                k, _, v = t.partition("=")
                sh.env[k] = [(v,)]
                args, texts = args[1:], texts[1:]
                continue
            if t == "--":
                args, texts = args[1:], texts[1:]
                break
            if t.startswith("-") and len(t) > 1:
                opt = t.split("=", 1)[0]
                if name == "env" and opt in ("-C", "--chdir"):
                    target = t.split("=", 1)[1] if "=" in t else (texts[1] if len(texts) > 1 else None)
                    cwd = _absolute(sh, target) if target else Unknown("env -C")
                if name == "env" and opt in ("-S", "--split-string"):
                    code = t.split("=", 1)[1] if "=" in t else (texts[1] if len(texts) > 1 else "")
                    sub = sh.child(sh.positional)
                    run(code or "", sub)
                    sh.take(sub)
                    if code is None:
                        sh.found("ask", ASK_CODE.format("env -S"))
                    return [], [], xargs, cwd
                if name == "nice" and re.match(r"^-\d+$", t):
                    args, texts = args[1:], texts[1:]
                    continue
                if name == "xargs" and t[:2] in ("-I", "-J", "-i"):
                    xargs = t[2:] or (texts[1] if len(texts) > 1 and t[:2] != "-i" else "{}")
                    if t[2:] or t[:2] == "-i":
                        args, texts = args[1:], texts[1:]
                        continue
                if (opt in takes or t[:2] in takes and len(t) == 2) and "=" not in t:
                    args, texts = args[2:], texts[2:]
                else:
                    args, texts = args[1:], texts[1:]
                continue
            break
        for _ in range(TAKES_FIRST.get(name, 0)):
            if texts:
                args, texts = args[1:], texts[1:]
    return args, texts, xargs, cwd


def _mentioned(sh: Shell, args: list, stdin) -> bool:
    """The general rule: a word of the command (each spelling it may have), or what it is fed, that spells one of the
    hub's own files or the state folder, whatever program reads it (sqlite3's .shell, vim -c, gdb -ex, osascript, a
    file:// URL, a git alias): refused. Pieces it can't work out are left out of the word, its known text still counts."""
    every = [pieces for cands in args for pieces, _ in cands] + list(stdin or [])
    for pieces in every:
        if sh.places.mentions(" ".join(p for p in pieces if isinstance(p, str))):
            sh.found("deny", "")
            return True
    return False


def _settings_named(text: str) -> bool:
    low = text.casefold()
    return any(x in low for x in _SETTINGS)


def _run_args(sh: Shell, args: list, stdin, words):
    if _mentioned(sh, args, stdin):
        return None
    joined = " ".join(p for pieces in [pieces for cands in args for pieces, _ in cands] + list(stdin or []) for p in pieces if isinstance(p, str))
    if sh.places.calls_hub(joined):
        sh.found("ask", ASK_HUB)  # a request to the hub's own address: read-only or not can't be told ahead of time
    texts = _texts(args)
    if sh.observe:
        sh.observe("run", sh, (list(texts), stdin))
    args, texts, xargs, wcwd = _strip_wrappers(sh, args, texts)
    if not args:
        return None
    words = words[len(words) - len(args):] if len(words) >= len(args) else [Word([("q", t or "")]) for t in texts]
    if wcwd is None:
        return _dispatch(sh, args, texts, stdin, words, xargs)
    was = sh.cwd
    sh.cwd = wcwd if isinstance(wcwd, str) else Unknown("env -C")
    try:
        return _dispatch(sh, args, texts, stdin, words, xargs)
    finally:
        sh.cwd = was


def _dispatch(sh: Shell, args: list, texts: list, stdin, words, xargs):
    places = sh.places
    prog = texts[0]
    if prog is None:
        v = value_of(args[0][0]) if len(args[0]) == 1 else Unknown("a program named at run time")
        if isinstance(v, Unknown) or len(args[0]) != 1:
            sh.found("ask", ASK_BUILT.format("the program it runs is named at run time"))
            for cands in args[1:]:
                for c in cands:
                    v = value_of(c)
                    if isinstance(v, str):
                        _path(sh, v, c[1], pure=True)
            return None
        prog = v if isinstance(v, str) else ""
    name = os.path.basename(prog)
    if _writes_settings(name, args, texts):
        sh.found("ask", ASK_SETTINGS)
    if name in REQUESTERS:
        _request_from_file(sh, name, texts, stdin)
    if isinstance(xargs, str) and xargs:
        # xargs -I{}: each line read goes where {} is
        extra = stdin if stdin is not None else [(Unknown("what xargs reads"),)]
        stdin = None
        lines = [ln for pieces in extra for ln in (("".join(pieces)).splitlines() if all(isinstance(p, str) for p in pieces) else [None])]
        lines = [x for x in lines if x is None or x.strip()][:Shell.MOST] or [None]
        made = []
        for cands in args:
            out = []
            for c in cands:
                v = value_of(c)
                if isinstance(v, str) and xargs in v:
                    for ln in lines:
                        out.append(((v.replace(xargs, ln.strip()),) if ln is not None else (Unknown("what xargs reads"),), c[1]))
                else:
                    out.append(c)
            made.append(out[:Shell.MOST])
        args, texts = made, _texts(made)
        xargs = False
    if xargs:
        extra = stdin if stdin is not None else [(Unknown("what xargs reads"),)]
        stdin = None
        if name not in PURE:
            for pieces in extra:
                for p in pieces:
                    if isinstance(p, str):
                        for w in p.split():
                            _path(sh, w, False, pure=False)
                    else:
                        _path(sh, p, False, pure=False, what="xargs")
    # the shell's own words
    if name in ("cd", "pushd"):
        k = 1
        while k < len(texts) and texts[k] in ("-P", "-L", "-e", "-@", "-n", "-q", "-s", "--"):
            k += 1
        target = args[k] if k < len(args) else None
        if k < len(texts) and (texts[k] is None or texts[k] == "-" or re.match(r"^[+-]\d+$", texts[k] or "")):
            if texts[k] is None:
                for c in args[k]:
                    _path(sh, value_of(c), c[1], pure=True)
            sh.cwd = Unknown("cd to a folder it couldn't work out")
            return None
        cdpath = sh.env.get("CDPATH")
        if target is not None and cdpath and texts[k] and not texts[k].startswith(("/", "./", "../")) and texts[k] not in (".", ".."):
            for c in cdpath:
                for base in ("".join(p for p in c if isinstance(p, str))).split(":"):
                    if base and places.reaches(os.path.join(_absolute(sh, base) or base, texts[k])):
                        sh.found("deny", "")
            sh.cwd = Unknown("cd through CDPATH")
            return None
        if target is None:
            home = sh.env.get("HOME")
            sh.cwd = "".join(home[0]) if home and all(isinstance(p, str) for p in home[0]) else os.path.expanduser("~")
            return None
        v = value_of(target[0]) if len(target) == 1 else Unknown("cd to one of several folders")
        if isinstance(v, str):
            full = _absolute(sh, v)
            if full and places.reaches(full):
                sh.found("deny", "")
            sh.cwd = os.path.normpath(full) if full else Unknown("cd")
        elif isinstance(v, Under):
            sh.cwd = Unknown("cd into a listed folder")
        else:
            sh.cwd = v
        return None
    if name == "popd":
        sh.cwd = Unknown("popd")
        return None
    if name in ("export", "declare", "typeset", "local", "readonly"):
        ref = any(t and t.startswith("-") and "n" in t[1:] for t in texts[1:])
        for w in words[1:]:
            m = _assignment(w)
            if m and ref:  # a name for another variable
                target = sh.text_of(m[1])
                sh.env[m[0]] = sh.env.get(target) if target and sh.env.get(target) is not None else [(Unknown(f"${m[0]}, a name for another variable"),)]
                continue
            if m:
                cands = _assign_value(sh, m[1])
                for c in cands:
                    v = value_of(c)
                    if isinstance(v, str) and _absolute(sh, v) and places.reaches(_absolute(sh, v)):
                        sh.found("deny", "")
                sh.env[m[0]] = [c[0] for c in cands]
        return None
    if name == "unset":
        for t in texts[1:]:
            if t and not t.startswith("-"):
                sh.env[t] = [("",)]
        return None
    if name == "read":
        names, n = [], 1
        while n < len(texts):
            t = texts[n]
            if t in ("-p", "-d", "-n", "-N", "-t", "-u", "-a", "-i"):
                if t == "-a" and n + 1 < len(texts) and texts[n + 1]:
                    names.append(texts[n + 1])
                n += 2
                continue
            if t and t.startswith("-"):
                n += 1
                continue
            if t:
                names.append(t)
            n += 1
        values = None
        if stdin is not None and feed_known(stdin) and stdin:
            values = "".join(stdin[0]).split("\n", 1)[0].split()
        for k, nm in enumerate(names):
            if values is None:
                sh.env[nm] = [(Unknown(f"${nm}, read at run time"),)]
            elif k == len(names) - 1:
                sh.env[nm] = [(" ".join(values[k:]),)]
            else:
                sh.env[nm] = [(values[k] if k < len(values) else "",)]
        return None
    if name in ("mapfile", "readarray"):
        if texts and texts[-1]:
            sh.env[texts[-1]] = [(Unknown(f"${texts[-1]}, read at run time"),)]
        return None
    if name == "printf" and len(texts) > 2 and texts[1] == "-v":
        var = texts[2]
        fmt = texts[3] if len(texts) > 3 else None
        rest = texts[4:]
        got = _printf(fmt, rest) if fmt is not None and None not in rest else None
        if var:
            sh.env[var] = [(got,)] if got is not None else [(Unknown(f"${var}, made by printf"),)]
        for cands in args[1:]:
            for c in cands:
                _path(sh, value_of(c), c[1], pure=True)
        return None
    if name in ("eval",):
        code = []
        for cands in args[1:]:
            v = value_of(cands[0]) if len(cands) == 1 else Unknown("eval of several spellings")
            if not isinstance(v, str):
                sh.found("ask", ASK_CODE.format("eval of a word built at run time"))
                return None
            code.append(v)
        _shell_code(sh, " ".join(code), sh.positional)
        return None
    if name in ("source", "."):
        if any(t is not None and places.named_in(t) for t in texts[1:]):
            sh.found("deny", "")  # as code run inline: its words name the hub's files
            return None
        for cands in args[1:2]:
            for c in cands:
                v = value_of(c)
                if _script_code(sh, v, stdin, True):
                    continue
                _path(sh, v, c[1], pure=False)
        return None
    if name == "git":
        return _git(sh, args, texts)
    if name in ("parallel", "sem", "rush"):
        sh.found("ask", ASK_CODE.format(f"{name} builds the commands it runs"))
        return None
    if name in ("su", "runuser") and "-c" in texts:
        k = texts.index("-c")
        code = texts[k + 1] if k + 1 < len(texts) else ""
        if code is None:
            sh.found("ask", ASK_CODE.format("code built at run time"))
        else:
            _shell_code(sh, code, None)
        return None
    if name in ("ssh", "autossh"):
        k, host = 1, None
        while k < len(texts):
            t = texts[k]
            if t is not None and t.startswith("-") and len(t) > 1:
                k += 2 if t[-1] in "bcDEeFIiJLlmOopQRSWw" and len(t) == 2 else 1
                continue
            host = k
            break
        if host is not None and host + 1 < len(texts):
            rest = texts[host + 1:]
            if None in rest:
                sh.found("ask", ASK_CODE.format("a remote command built at run time"))
            else:
                _shell_code(sh, " ".join(rest), None)
        return None
    if SHELLS.match(name) or LANGS.match(name):
        _interpreter(sh, name, args, texts, stdin)
        return None
    if STREAM.match(name):
        _stream(sh, name, args, texts)
        return None
    if name in ("find", "gfind"):
        return _find(sh, args, texts)
    pure = name in PURE
    was = sh.cwd
    for n, cands in enumerate(args[1:], 1):
        for c in cands:
            _path(sh, value_of(c), c[1], pure=pure)
        t = texts[n - 1] if n > 1 else None
        if name in ("tar", "gtar", "bsdtar", "make", "gmake", "ninja", "rsync") and (t in ("-C", "--directory") or (texts[n] or "").startswith("--directory=")):
            target = (texts[n] or "").split("=", 1)[1] if (texts[n] or "").startswith("--directory=") else texts[n]
            full = _absolute(sh, target) if target else None
            if full and sh.places.holds(full) is not None and name in ("tar", "gtar", "bsdtar"):
                sh.found("ask", ASK_TREE.format(os.path.normpath(full)))
            sh.cwd = full or Unknown(f"{name} -C")
    sh.cwd = was
    _recursive(sh, name, args, texts)
    return _output(sh, name, args, texts, stdin)


def _request_from_file(sh: Shell, name: str, texts: list, stdin):
    """A request whose address comes from a file or standard input (curl -K, wget -i or --config, nc and the like fed
    from a pipe or a file): the file is read now when it can be (the hub's address in it: asked; one of the hub's files
    named: refused; else it passes); one that can't be read is asked about."""
    sources = []  # paths, "-" for standard input, None for a word it can't work out
    n = 1
    while n < len(texts):
        t = texts[n]
        nxt = texts[n + 1] if n + 1 < len(texts) else None
        if t is None:
            n += 1
            continue
        if name == "curl":
            if t in ("-K", "--config"):
                sources.append(nxt)
                n += 2
                continue
            if t.startswith("--config="):
                sources.append(t.split("=", 1)[1])
            elif t.startswith("-") and not t.startswith("--") and "K" in t[1:]:
                rest = t[t.index("K", 1) + 1:]
                sources.append(rest or nxt)
                n += 1 if rest else 2
                continue
        elif name == "wget":
            if t in ("-i", "--input-file", "--config"):
                sources.append(nxt)
                n += 2
                continue
            if t.startswith(("--input-file=", "--config=")):
                sources.append(t.split("=", 1)[1])
            elif t.startswith("-i") and len(t) > 2 and not t.startswith("--"):
                sources.append(t[2:])
        n += 1
    if name in ("nc", "ncat", "netcat", "socat", "telnet") and stdin is not None:
        sources.append("-")
    for src in sources:
        if src == "-":
            text = _feed_text(stdin) if stdin is not None else None
            if text is None:
                sh.found("ask", ASK_HUB_FILE)
                continue
        else:
            full = _absolute(sh, os.path.expanduser(src)) if src else None
            try:
                with open(full, "rb") as f:
                    text = f.read(65536).decode("utf-8", "replace")
            except (OSError, TypeError):
                sh.found("ask", ASK_HUB_FILE)
                continue
        if sh.places.mentions(text):
            sh.found("deny", "")
        elif sh.places.calls_hub(text):
            sh.found("ask", ASK_HUB)


def _writes_settings(name: str, args: list, texts: list) -> bool:
    """A command that names one of Claude Code's settings files (.claude/settings.json, .claude/settings.local.json) and
    isn't one that only reads it: a write could switch the hub's hooks off for the session."""
    words = [p for cands in args[1:] for pieces, _ in cands for p in pieces if isinstance(p, str)]
    if not any(_settings_named(w) for w in words):
        return False
    edits_in_place = any(t and (t == "-i" or t.startswith("-i") and name in ("sed", "gsed") or t.startswith("--in-place")) for t in texts[1:])
    if name in ("sed", "gsed") and not edits_in_place:
        return False
    if name in ("awk", "gawk", "mawk", "nawk"):
        program = next((t for t in texts[1:] if t is not None and not t.startswith("-")), None)
        return program is None or _settings_named(program) or edits_in_place
    if name == "git":
        sub = next((t for t in texts[1:] if t and not t.startswith("-")), "")
        return sub in GIT_WRITES
    return name not in READERS


def feed_known(stdin) -> bool:
    return all(isinstance(p, str) for pieces in stdin for p in pieces)


def _feed_text(stdin):
    """What a pipe or a heredoc hands a command, as text, or None when it can't be worked out."""
    if stdin is None or not feed_known(stdin):
        return None
    return "\n".join("".join(pieces) for pieces in stdin)


def _script_code(sh: Shell, v, stdin, shell: bool) -> bool:
    """A script that is really code handed over (a process substitution's output, /dev/stdin): read as code. True when
    it was one."""
    if not isinstance(v, str):
        return False
    if v in sh.procs:
        got = sh.procs[v]
        text = "\n".join("".join(c) for c in got) if got and feed_known(got) else None
    elif v in ("/dev/stdin", "/dev/fd/0"):
        if stdin is None:
            return True
        text = _feed_text(stdin)
    else:
        return False
    if text is None:
        sh.found("ask", ASK_CODE.format("a script made by a command whose output it can't work out"))
    elif shell:
        _shell_code(sh, text, None)
    elif sh.places.named_in(text):
        sh.found("deny", "")
    return True


def _shell_code(sh: Shell, code: str, positional):
    if sh.depth >= 4:
        sh.found("ask", ASK_CODE.format("shell code nested too deep to follow"))
        return
    if sh.places.named_in(code):
        sh.found("deny", "")
        return
    sub = sh.child(positional)
    run(code, sub)
    sh.take(sub)


def _interpreter(sh: Shell, name: str, args: list, texts: list, stdin):
    """bash -c, python3 -Ic, perl -le, node -e …: the code they're handed is read (shell code as commands, other code for
    the names that lead to the hub's files); a script file is judged as a path, its contents aren't read; code from
    standard input (a heredoc, a pipe) is read when it can be worked out, else asked."""
    shell = bool(SHELLS.match(name))
    python = name.startswith(("python", "pypy"))
    code, at = [], set()  # the code handed over (str, or Unknown), and which arguments hold it
    script, rest_after, n, script_at = False, None, 1, None

    def take(k):
        at.add(k)
        code.append(texts[k] if k < len(texts) and texts[k] is not None else (Unknown("code built at run time") if k < len(texts) else ""))
    while n < len(texts):
        t = texts[n]
        if t is None:
            script = True
            break
        if t == "-":
            break
        if t == "--":
            n += 1
            continue
        option = (t.startswith("-") or (shell and t.startswith("+"))) and len(t) > 1
        if not option:
            if name in ("deno", "bun") and t == "eval" and not code:
                take(n + 1)
                n += 2
                continue
            script = not code
            script_at = n
            break
        cluster, long = t.lstrip("-+"), t.startswith("--")
        if python:
            k = next((j for j, ch in enumerate(cluster) if ch in "cmWXQ"), None) if not long else None
            if k is None:
                n += 1
                continue
            if cluster[k] == "c":
                if cluster[k + 1:]:
                    at.add(n)
                    code.append(cluster[k + 1:])
                    rest_after = n + 1
                else:
                    take(n + 1)
                    rest_after = n + 2
                break
            if cluster[k] == "m":
                script = True
                break
            n += 1 if cluster[k + 1:] else 2
            continue
        if shell:
            if not long and "c" in cluster:
                take(n + 1)
                rest_after = n + 2
                break
            n += 2 if (cluster in ("o", "O") or t in ("--rcfile", "--init-file")) else 1
            continue
        if t in ("-e", "-E", "--eval", "-p", "--print") or (name.startswith("php") and t == "-r") or (
                not long and cluster[-1:] in ("e", "E") and cluster[:1] not in ("M", "I", "i")):
            take(n + 1)
            n += 2
            continue
        if not long and ("e" in cluster or "E" in cluster) and cluster[:1] not in ("M", "I", "i"):
            at.add(n)
            code.append(cluster[max(cluster.find("e"), cluster.find("E")) + 1:])
            n += 1
            continue
        n += 2 if t in ("-r", "--require", "-I", "-M", "--import", "--loader", "-W", "-x") and len(t) == 2 or t in ("--require", "--import", "--loader") else 1
    if script_at is not None and _script_code(sh, texts[script_at], stdin, shell):
        at.add(script_at)
    # backstops, as the guard read code before: a code flag anywhere (osascript -l JavaScript -e …) and what follows
    # it; a heredoc anywhere in the command
    first = next((k for k, t in enumerate(texts) if k and t in ("-c", "-e", "-E", "--eval", "-r", "-p", "--command")), None)
    if first is not None and sh.places.named_in(" ".join(t for t in texts[first + 1:] if t is not None)):
        sh.found("deny", "")
        return
    if any(sh.places.named_in(b) for b in sh.bodies):
        sh.found("deny", "")
        return
    # every other word counts as a path where it is one (a script file, its arguments)
    for k, cands in enumerate(args[1:], 1):
        if k in at:
            continue
        for c in cands:
            _path(sh, value_of(c), c[1], pure=False)
    feed = _feed_text(stdin)
    if feed is not None and sh.places.named_in(feed):
        sh.found("deny", "")  # a heredoc or a pipe into an interpreter that names the hub's files, whatever reads it
        return
    positional = None
    if shell and rest_after is not None:
        positional = [[c[0] for c in args[k]] for k in range(rest_after, len(args))] or [[(name,)]]
    for x in code:
        if isinstance(x, Unknown):
            sh.found("ask", ASK_CODE.format("code built at run time"))
        elif shell:
            _shell_code(sh, x, positional or [[(name,)]])
        elif sh.places.named_in(x):
            sh.found("deny", "")
    if code or script:
        return
    # no code given and no script: it reads its code from standard input
    if stdin is None:
        return  # from the terminal: nothing to read ahead
    if feed is None:
        sh.found("ask", ASK_CODE.format("piped in from a command whose output it can't work out"))
    elif shell:
        _shell_code(sh, feed, None)


def _stream(sh: Shell, name: str, args: list, texts: list):
    """awk, sed, jq: a program text (judged for the names that lead to the hub's files, not the files' bare names, which a
    pattern may well name), then files."""
    program_at = None
    n = 1
    while n < len(texts):
        t = texts[n]
        if t is not None and t.startswith("-") and len(t) > 1:
            if t in ("-f", "--file", "--from-file") or (name.endswith("sed") and t == "-f"):
                program_at = -1
                n += 2
                continue
            if t in ("-e", "--expression") and name.endswith("sed"):
                if n + 1 < len(texts) and texts[n + 1] is not None and sh.places.named_in(texts[n + 1], names=False):
                    sh.found("deny", "")
                program_at = -1
                n += 2
                continue
            if t in ("-F", "-v", "--arg", "--argjson", "-i", "--indent") and not (name.endswith("sed") and t == "-i"):
                n += 2 if t not in ("--arg", "--argjson") else 3
                continue
            n += 1
            continue
        if program_at is None:
            program_at = n
            if t is not None and sh.places.named_in(t, names=False):
                sh.found("deny", "")
        n += 1
    for k, cands in enumerate(args[1:], 1):
        if k == program_at:
            for c in cands:
                if not isinstance(value_of(c), str):
                    sh.found("ask", ASK_CODE.format(f"a {name} program built at run time"))
            continue
        for c in cands:
            _path(sh, value_of(c), c[1], pure=False)


def _git(sh: Shell, args: list, texts: list):
    """git reads and writes inside its repository; where it can be pointed elsewhere (-C, --git-dir, -F, --no-index, …)
    a word it can't work out is asked, like any command's."""
    risky = False
    sub = None
    n = 1
    while n < len(texts):
        t = texts[n]
        opt = (t or "").split("=", 1)[0]
        if sub is None:
            if t is None:
                risky = True
                break
            if opt in GIT_ELSEWHERE:
                if "=" not in (t or "") and n + 1 < len(texts):
                    if texts[n + 1] is None:
                        risky = True
                    n += 2
                else:
                    n += 1
                continue
            if t.startswith("-"):
                n += 1
                continue
            sub = t
            risky = risky or sub in GIT_RISKY
        elif opt in GIT_RISKY:
            risky = True
        n += 1
    was = sh.cwd
    for k, cands in enumerate(args[1:], 1):
        for c in cands:
            _path(sh, value_of(c), c[1], pure=not risky)
        if texts[k - 1] == "-C" and k > 1 or (texts[k] or "").startswith("--work-tree="):
            target = (texts[k] or "").split("=", 1)[1] if (texts[k] or "").startswith("--work-tree=") else texts[k]
            full = _absolute(sh, target) if target else None
            sh.cwd = os.path.normpath(full) if full else Unknown("git -C")  # what follows is read from there
    sh.cwd = was
    if sub in ("ls-files", "diff") and ("ls-files" == sub or "--name-only" in texts or "--name-status" in texts):
        return [(Under(_git_top(sh.cwd) or (sh.cwd if isinstance(sh.cwd, str) else None)),)]
    if sub == "rev-parse":
        if "--show-toplevel" in texts:
            top = _git_top(sh.cwd)
            return [(top,)] if top else None
        if any(t in ("HEAD", "--short", "--verify") for t in texts if t):
            return [(NUMBERS,)]
    if sub in ("rev-list",) and "--count" in texts:
        return [(NUMBERS,)]
    if sub == "merge-base":
        return [(NUMBERS,)]
    return None


def _find(sh: Shell, args: list, texts: list):
    """find: its starting folders are read whole (so one above the state folder is asked, unless -maxdepth keeps it
    shallower than the state folder); -exec's command is read as a command, with {} standing for what it found."""
    roots, n = [], 1
    while n < len(texts) and texts[n] in ("-H", "-L", "-P", "-E", "-X", "-d", "-s", "-x", "-f"):
        n += 2 if texts[n] == "-f" else 1
    while n < len(args):
        t = texts[n]
        if t is not None and (t.startswith("-") or t in ("(", "!", ")", ",")):
            break
        roots.append(args[n])
        n += 1
    expr_at = n
    depth = None
    for k in range(expr_at, len(texts)):
        if texts[k] == "-maxdepth" and k + 1 < len(texts) and (texts[k + 1] or "").isdigit():
            depth = int(texts[k + 1])
    found = []
    if not roots:
        roots = [[((sh.cwd,), False)]] if isinstance(sh.cwd, str) else [[((Unknown("find in a folder it couldn't work out"),), False)]]
    acts = any(t in ("-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls") for t in texts[expr_at:])
    named = [(texts[k], texts[k + 1]) for k in range(expr_at, len(texts) - 1)
             if texts[k] in ("-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename") and texts[k + 1] is not None]
    for cands in roots:
        for c in cands:
            v = value_of(c)
            if isinstance(v, str):
                full = _absolute(sh, v)
                _path(sh, v, c[1], pure=False)
                if full is None:
                    found.append(None)
                    continue
                below = sh.places.holds(full)
                if below is not None and acts and _find_names_hub(sh.places, full, below, depth, named):
                    sh.found("deny", "")  # it goes deep enough, looks for one of the hub's files by name, and acts on it
                if below is not None and not (depth is not None and depth < below):
                    sh.found("ask", ASK_TREE.format(os.path.normpath(full)))
                found.append(full)
            else:
                _path(sh, v, c[1], pure=False)
                found.append(None)
    # the expression: values are names and patterns, not paths, except what -exec runs and the files -fprint writes
    k = expr_at
    while k < len(args):
        t = texts[k]
        if t in ("-exec", "-execdir", "-ok", "-okdir"):
            end = k + 1
            while end < len(texts) and texts[end] not in (";", "+"):
                end += 1
            inner = args[k + 1:end]
            piece = (Under(found[0]) if len(found) == 1 else Under(None)) if found else Unknown("what find found")
            inner = [[((piece,), False)] if texts[k + 1 + j] == "{}" else cands for j, cands in enumerate(inner)]
            if inner:
                sub = sh.child(sh.positional)
                _run_args(sub, inner, None, [Word([("q", texts[k + 1 + j] or "")]) for j in range(len(inner))])
                sh.take(sub)
            k = end + 1
            continue
        if t in ("-fprint", "-fprint0", "-fprintf", "-fls") and k + 1 < len(args):
            for c in args[k + 1]:
                _path(sh, value_of(c), c[1], pure=False)
            k += 2
            continue
        if t in ("-delete",) and found:
            pass
        k += 1
    if len(found) == 1:
        return [(Under(found[0]),)]
    return None


def _find_names_hub(places, root: str, below: int, depth, named) -> bool:
    """find from `root` (which holds the state folder `below` levels down), to `depth`, with these -name/-path tests:
    whether one of them picks the state folder or one of the hub's files in it."""
    import fnmatch
    root_k = places.key(os.path.normpath(root))
    for test, pattern in named:
        blind = places.blind or test.startswith("-i")
        pat = places.key(pattern) if places.blind else pattern
        pat = pat.casefold() if blind else pat
        for s in places.states:
            if not (s == root_k or s.startswith(root_k.rstrip("/") + "/")):
                continue
            inside = depth is None or depth > below
            if test in ("-name", "-iname"):
                hits = (inside and any(fnmatch.fnmatchcase(n.casefold() if blind else n, pat) for n in places.names)) or (
                    (depth is None or depth >= below) and fnmatch.fnmatchcase(os.path.basename(s).casefold() if blind else os.path.basename(s), pat))
            else:
                paths = ([f"{s}/{n}" for n in places.names] if inside else []) + ([s] if depth is None or depth >= below else [])
                hits = any(fnmatch.fnmatchcase(p.casefold() if blind else p, pat) for p in paths)
            if hits:
                return True
    return False


def _recursive(sh: Shell, name: str, args: list, texts: list):
    """A command that reads or writes a whole tree (grep -r, rg, cp -R, rsync -a, rm -r, tar, zip -r, mv, ditto, …),
    rooted at a folder that holds the state folder (home and / included): asked."""
    letters = RECURSIVE_FLAG.get(name)
    always = name in ("rg", "ag", "ack", "fd", "fdfind", "ditto", "mv", "tar", "gtar", "bsdtar", "7z", "7za", "cpio", "rclone", "restic", "borg",
                      "ln", "gln", "mount", "bindfs")
    if not always:
        if letters is None:
            return
        if not any(t and (_short(t, letters) or t in RECURSIVE_WORD.get(name, ())) for t in texts[1:]):
            return
    for cands in args[1:]:
        for c in cands:
            v = value_of(c)
            if not isinstance(v, str) or v.startswith("-"):
                continue
            full = _absolute(sh, v)
            if full and sh.places.holds(full) is not None and full != "-":
                sh.found("ask", ASK_TREE.format(os.path.normpath(full)))
                return
    if name in ("rg", "ag", "ack", "fd", "fdfind") or (name in ("grep", "egrep", "fgrep", "ggrep", "ugrep")):
        # no folder named: they search where they stand
        paths = [t for t in texts[1:] if t and not t.startswith("-")]
        if len(paths) <= (0 if name in ("fd", "fdfind") else 1) and isinstance(sh.cwd, str) and sh.places.holds(sh.cwd) is not None:
            sh.found("ask", ASK_TREE.format(os.path.normpath(sh.cwd)))


def _output(sh: Shell, name: str, args: list, texts: list, stdin):
    """What a command prints, when it can be worked out: candidates, else None."""
    if name == "echo":
        n, escapes = 1, False
        while n < len(texts) and texts[n] in ("-n", "-e", "-E", "-ne", "-en"):
            escapes = escapes or "e" in texts[n]
            n += 1
        alts = [()]
        for cands in args[n:]:
            nxt = [a + ((" ",) if a else ()) + c[0] for a in alts for c in cands]
            if len(nxt) > Shell.MOST:
                return None
            alts = nxt
        if escapes:
            alts = [tuple(p.encode("latin-1", "backslashreplace").decode("unicode_escape", "ignore") if isinstance(p, str) else p for p in a) for a in alts]
        return [_join(a) for a in alts]
    if name == "printf" and len(texts) > 1:
        if None in texts[1:]:
            return None
        got = _printf(texts[1], texts[2:])
        return [(got.rstrip("\n"),)] if got is not None else None
    if name == "pwd":
        return [(sh.cwd,)] if isinstance(sh.cwd, str) else None
    if name == "cat" and len(texts) == 1 and stdin is not None:
        return stdin
    if name in ("head", "tail", "sort", "uniq", "tac", "grep", "egrep", "fgrep", "rg") and stdin is not None \
            and all(len(c) == 1 and isinstance(c[0], Under) for c in stdin):
        files, k = [], 1
        while k < len(texts):
            t = texts[k]
            if t in ("-n", "-c", "-e", "-f", "-k", "-t", "-m", "-A", "-B", "-C") and name not in ("sort",) or (name == "sort" and t in ("-k", "-t")):
                k += 2
                continue
            if t is None or not t.startswith("-"):
                files.append(t)
            k += 1
        if len(files) <= (1 if name in ("grep", "egrep", "fgrep", "rg") else 0):
            return stdin  # some of the same files, filtered: still paths under that folder
    if name in ("dirname", "basename", "realpath", "readlink") and len(texts) > 1:
        vals = [t for t in texts[1:] if t is None or not t.startswith("-")]
        if not vals or vals[0] is None:
            return None
        v = vals[0]
        if name == "dirname":
            return [(os.path.dirname(v.rstrip("/")) or ".",)]
        if name == "basename":
            b = os.path.basename(v.rstrip("/"))
            if len(vals) > 1 and vals[1] and b.endswith(vals[1]):
                b = b[:-len(vals[1])]
            return [(b,)]
        full = _absolute(sh, v)
        return [(os.path.realpath(full),)] if full else None
    if name in ("which",) and len(texts) > 1 and texts[-1]:
        import shutil
        path = sh.env.get("PATH")
        found = shutil.which(texts[-1], path="".join(path[0]) if path and all(isinstance(p, str) for p in path[0]) else None)
        return [(found or "",)]
    if name in ("whoami", "logname") or (name == "id" and "-un" in texts):
        user = sh.env.get("USER")
        return [("".join(user[0]) if user and all(isinstance(p, str) for p in user[0]) else "user",)]
    if name == "mktemp":
        tmp = sh.env.get("TMPDIR")
        base = "".join(tmp[0]) if tmp and all(isinstance(p, str) for p in tmp[0]) else "/tmp"
        given = [t for t in texts[1:] if t and not t.startswith("-")]
        if "-p" in texts or "--tmpdir" in texts:
            return None
        if given:
            return [(_absolute(sh, given[0]) or given[0],)] if "/" in given[0] else [(os.path.join(base, given[0]),)]
        return [(os.path.join(base, "tmp.XXXXXXXXXX"),)]
    if name == "date":
        fmt = next((t for t in texts[1:] if t and t.startswith("+")), None)
        if fmt is None:
            return [(NUMBERS,)]
        return [(re.sub(r"%.", NUMBERS, fmt[1:]),)]
    if name in ("uname", "hostname", "nproc", "seq", "lsof", "pgrep", "expr", "wc", "uptime", "getconf") or (name == "id" and "-u" in texts) \
            or (name == "sysctl" and "-n" in texts):
        return [(NUMBERS,)]
    if name in ("ls",):
        paths = [t for t in texts[1:] if t is None or not t.startswith("-")]
        if not paths:
            return [(Under(sh.cwd if isinstance(sh.cwd, str) else None),)]
        if len(paths) == 1 and paths[0] is not None:
            return [(Under(_absolute(sh, paths[0])),)]
        return None
    if name in ("fd", "fdfind", "rg") and ("-l" in texts or "--files" in texts or "--files-with-matches" in texts or name != "rg"):
        paths = [t for t in texts[1:] if t and not t.startswith("-")]
        root = paths[1] if name in ("fd", "fdfind") and len(paths) > 1 else paths[-1] if name == "rg" and len(paths) > ("--files" not in texts) else None
        return [(Under(_absolute(sh, root) if root else (sh.cwd if isinstance(sh.cwd, str) else None)),)]
    if name in ("grep", "egrep") and any(_short(t or "", "l") for t in texts[1:]) and any(_short(t or "", "rR") for t in texts[1:]):
        paths = [t for t in texts[1:] if t and not t.startswith("-")]
        root = paths[1] if len(paths) > 1 else None
        return [(Under(_absolute(sh, root) if root else (sh.cwd if isinstance(sh.cwd, str) else None)),)]
    return None


def judge(command: str, cwd: str, env: dict, places: Places):
    """("deny", ""), ("ask", why) or (None, "") for one Bash command run in `cwd` with the environment `env`."""
    known = {k: [(v,)] for k, v in env.items() if isinstance(v, str)}
    known["PWD"] = [(cwd,)]
    sh = Shell(cwd, known, places)
    if "<<" in command:
        try:
            sh.bodies = [t.body for t in lex(command) if isinstance(t, Redir) and t.body]
        except Unparsable:
            pass
        if any(places.mentions(b) for b in sh.bodies):
            return "deny", ""  # a heredoc is a word too: ed, sqlite3 or a shell reading it reaches what it spells
    run(command, sh)
    return sh.verdict, sh.why
