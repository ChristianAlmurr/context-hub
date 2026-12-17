#!/usr/bin/env python3
"""A stand-in for the model: real Claude Code runs a scripted conversation offline, at no cost.

  python3 standin.py run --scenario S.json --record R.jsonl --home H --cwd C [--claude PATH] [--timeout N] -- <claude args>
  python3 standin.py serve --scenario S.json --record R.jsonl [--port N] [--port-file F]
  python3 standin.py show R.jsonl                       one line per request it received

It speaks enough of the Anthropic Messages API for the real `claude` binary: POST /v1/messages, streamed (SSE) or not,
and /v1/messages/count_tokens. Every request is answered from a scenario, which is data, and recorded whole (its system
prompt, messages and the tools it was offered) so a test can assert on what an agent RECEIVED. See README.md beside this
file for how to write a scenario and read the record.

Nothing reaches the network. `run` starts claude with ANTHROPIC_BASE_URL pointed here, a dummy key, a throwaway HOME,
non-essential traffic off and HTTPS_PROXY/HTTP_PROXY pointed here too, so a request for any other host arrives here as a
proxy request, is refused and recorded as foreign; on macOS claude also runs under sandbox-exec with outbound network
denied but for loopback, so even a client that ignores the proxy can't get out. `run` exits 3 when anything foreign, unmatched
or unexpected was seen, and says what.
"""
import argparse, http.server, json, os, re, shutil, signal, subprocess, sys, threading, time
from pathlib import Path

DUMMY_KEY = "sk-ant-standin-not-a-key"
SANDBOX = """(version 1)
(allow default)
(deny network-outbound)
(allow network-outbound (remote ip "localhost:*"))
(allow network-outbound (remote unix-socket))
"""
# What claude is given and nothing more: the caller's PATH, the throwaway HOME, and what keeps it local.
QUIET = {
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "DISABLE_TELEMETRY": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY": "1",
    "CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL": "1",
    "NO_PROXY": "127.0.0.1,localhost",
    "no_proxy": "127.0.0.1,localhost",
    "TERM": "dumb",
}


# ── reading a request ──

def texts(content) -> list:
    """Every piece of text in a message's content: text blocks, and the text inside tool results."""
    if isinstance(content, str):
        return [content]
    out = []
    for block in content or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            out.append(block.get("text", ""))
        elif block.get("type") == "tool_result":
            out += texts(block.get("content"))
    return out


def system_text(body: dict) -> str:
    system = body.get("system")
    return system if isinstance(system, str) else "\n".join(texts(system))


def first_user(body: dict) -> str:
    """The text of the conversation's first user message: the task (for a subagent, the prompt it was given) and what was added to it."""
    for message in body.get("messages") or []:
        if message.get("role") == "user":
            return "\n".join(texts(message.get("content")))
    return ""


def last_user(body: dict) -> str:
    for message in reversed(body.get("messages") or []):
        if message.get("role") == "user":
            return "\n".join(texts(message.get("content")))
    return ""


def turn(body: dict) -> int:
    """How many replies the conversation already holds: 0 for its first request."""
    return sum(1 for message in body.get("messages") or [] if message.get("role") == "assistant")


def tool_names(body: dict) -> list:
    return [tool.get("name") for tool in body.get("tools") or [] if isinstance(tool, dict)]


def matches(when: dict, body: dict) -> bool:
    """Whether a rule's `when` holds for a request. Every key given must hold; an empty `when` holds for all."""
    if "user" in when and when["user"] not in first_user(body):
        return False
    if "last" in when and when["last"] not in last_user(body):
        return False
    if "system" in when and when["system"] not in system_text(body):
        return False
    if "turn" in when and turn(body) != when["turn"]:
        return False
    if "tool" in when and when["tool"] not in tool_names(body):
        return False
    if "side" in when and bool(when["side"]) != (not body.get("tools")):
        return False
    return True


# ── answering ──

class Standin:
    """The server: answers from a scenario and records every request. Use as a context manager, or serve()."""

    def __init__(self, scenario: dict, record: str, port: int = 0):
        self.rules = list(scenario.get("rules") or [])
        self.default = scenario.get("default")
        self.record_path = record
        self.lock = threading.Lock()
        self.count = 0
        self.used = {}  # rule index -> how many times it answered, for `times`
        self.ids = 0  # tool_use ids handed out
        self.trouble = []  # what a test must hear about: foreign hosts, unmatched requests, unknown paths
        Path(record).parent.mkdir(parents=True, exist_ok=True)
        open(record, "w").close()
        standin = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_CONNECT(self):  # a request for another host, through the proxy we named
                standin.note({"foreign": self.path, "method": "CONNECT"})
                self.send_response(403)
                self.send_header("content-length", "0")
                self.end_headers()
                self.close_connection = True

            def do_GET(self):
                self.other()

            def do_PUT(self):
                self.other()

            def do_DELETE(self):
                self.other()

            def do_HEAD(self):
                self.other()

            def do_PATCH(self):
                self.other()

            def do_OPTIONS(self):
                self.other()

            def other(self):
                # Another host is trouble. A request to this one that isn't for the model (GET /, /favicon.ico, ...) is a probe:
                # something on the Mac looking at listening loopback ports, as Context Hub does to find dev servers. Recorded, not trouble.
                foreign = self.path.startswith("http://") or self.path.startswith("https://")
                standin.note({"foreign" if foreign else "probe": self.path, "method": self.command})
                self.answer(404, {"type": "error", "error": {"type": "not_found_error", "message": "standin: nothing here"}})

            def do_POST(self):
                if self.path.startswith("http://") or self.path.startswith("https://") or not self.path.startswith("/v1/messages"):
                    return self.other()  # another host is trouble; a POST here that isn't for the model is a probe
                try:
                    size = int(self.headers.get("content-length") or 0)
                    if size < 0:
                        raise ValueError(size)
                except ValueError:  # a length that can't be read: trouble to report, not a traceback
                    standin.note({"unexpected": self.path, "method": "POST", "why": f"content-length {self.headers.get('content-length')!r}"})
                    self.close_connection = True
                    return self.answer(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "standin: bad content-length"}})
                raw = self.rfile.read(size)
                try:
                    body = json.loads(raw)
                except ValueError:
                    body = None
                if not isinstance(body, dict):
                    standin.note({"unexpected": self.path, "method": "POST", "why": "body is not a JSON object"})
                    return self.answer(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "standin: not JSON"}})
                key = self.headers.get("x-api-key") or ""
                where = self.path.split("?", 1)[0]  # the query (?beta=true) aside, only these two paths are answered
                if where == "/v1/messages/count_tokens":
                    standin.note({"count_tokens": True, "key_ok": key == DUMMY_KEY})
                    return self.answer(200, {"input_tokens": max(1, len(raw) // 4)})
                if where != "/v1/messages":
                    standin.note({"unexpected": self.path, "method": "POST"})
                    return self.answer(404, {"type": "error", "error": {"type": "not_found_error", "message": "standin: nothing here"}})
                rule, blocks = standin.reply(body)
                standin.note({"path": self.path, "rule": rule, "key_ok": key == DUMMY_KEY,
                              "session": self.headers.get("x-claude-code-session-id") or "", "model": body.get("model"),
                              "turn": turn(body), "tools": tool_names(body), "system": system_text(body),
                              "messages": body.get("messages") or [], "reply": blocks})
                if blocks is None:
                    standin.trouble.append(f"no rule answers a request (turn {turn(body)}, first user text: {first_user(body)[-160:]!r})")
                    return self.answer(400, {"type": "error", "error": {"type": "invalid_request_error",
                                                                        "message": "standin: no rule of the scenario answers this request"}})
                message = standin.message(body, blocks)
                if body.get("stream"):
                    return self.stream(message)
                return self.answer(200, message)

            def answer(self, code: int, data: dict):
                out = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def stream(self, message: dict):
                parts = []
                def event(name, data):
                    parts.append(f"event: {name}\ndata: {json.dumps(data)}\n\n")
                head = dict(message, content=[], stop_reason=None)
                event("message_start", {"type": "message_start", "message": head})
                for index, block in enumerate(message["content"]):
                    if block["type"] == "text":
                        event("content_block_start", {"type": "content_block_start", "index": index, "content_block": {"type": "text", "text": ""}})
                        event("content_block_delta", {"type": "content_block_delta", "index": index, "delta": {"type": "text_delta", "text": block["text"]}})
                    else:
                        event("content_block_start", {"type": "content_block_start", "index": index,
                                                      "content_block": {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}})
                        event("content_block_delta", {"type": "content_block_delta", "index": index,
                                                      "delta": {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}})
                    event("content_block_stop", {"type": "content_block_stop", "index": index})
                event("message_delta", {"type": "message_delta", "delta": {"stop_reason": message["stop_reason"], "stop_sequence": None},
                                        "usage": {"output_tokens": message["usage"]["output_tokens"]}})
                event("message_stop", {"type": "message_stop"})
                out = "".join(parts).encode()
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("cache-control", "no-cache")
                self.send_header("content-length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        class Server(http.server.ThreadingHTTPServer):
            def handle_error(self, request, client_address):  # a client that hangs up is no trouble; anything else is, without a traceback
                kind, error = sys.exc_info()[:2]
                if not isinstance(error, (ConnectionResetError, BrokenPipeError)):
                    standin.trouble.append(f"the stand-in failed on a request: {kind.__name__}: {error}")

        self.server = Server(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = None

    def note(self, row: dict):
        with self.lock:
            self.count += 1
            row = {"n": self.count, "at": round(time.time(), 3), **row}
            if "foreign" in row:
                self.trouble.append(f"claude tried to reach another host: {row['method']} {row['foreign']}")
            if "unexpected" in row:
                self.trouble.append(f"an unexpected request: {row['method']} {row['unexpected']}")
            with open(self.record_path, "a") as f:
                f.write(json.dumps(row) + "\n")

    def reply(self, body: dict):
        """(the name of the rule that answers, its content blocks), or (None, None) when none does."""
        with self.lock:
            for index, rule in enumerate(self.rules):
                times = rule.get("times")
                if times is not None and self.used.get(index, 0) >= times:
                    continue
                if matches(rule.get("when") or {}, body):
                    self.used[index] = self.used.get(index, 0) + 1
                    return rule.get("name") or f"rule {index + 1}", rule.get("reply") or [{"text": "ok"}]
        if self.default is not None:
            return "default", self.default
        return None, None

    def message(self, body: dict, blocks: list) -> dict:
        content = []
        with self.lock:
            for block in blocks:
                if "tool" in block:
                    self.ids += 1
                    content.append({"type": "tool_use", "id": f"toolu_standin_{self.ids:04d}", "name": block["tool"], "input": block.get("input") or {}})
                else:
                    content.append({"type": "text", "text": str(block.get("text", ""))})
        stop = "tool_use" if any(block["type"] == "tool_use" for block in content) else "end_turn"
        return {"id": f"msg_standin_{self.count}", "type": "message", "role": "assistant", "model": body.get("model") or "standin",
                "content": content, "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 5, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}

    def __enter__(self):
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


# ── running claude against it ──

def claude_env(url: str, home: str, path: str = None, extra: dict = None) -> dict:
    """The whole environment claude is started with: nothing of the caller's but PATH (and what `extra` adds)."""
    env = {"PATH": path or os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin"), "HOME": home,
           "ANTHROPIC_BASE_URL": url, "ANTHROPIC_API_KEY": DUMMY_KEY,
           "HTTPS_PROXY": url, "HTTP_PROXY": url, "https_proxy": url, "http_proxy": url, **QUIET}
    env.update(extra or {})
    return env


def find_claude(given: str = None) -> str:
    """The claude to run: the one named, else CLAUDE in the environment, else the first on the PATH. "" when there is none."""
    for candidate in (given, os.environ.get("CLAUDE"), shutil.which("claude")):
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    return ""


def run(scenario: dict, record: str, home: str, cwd: str, args: list, claude: str = None, timeout: int = 120,
        extra_env: dict = None, sandbox: bool = True) -> dict:
    """Start the stand-in, run claude once with `args` in `cwd`, stop the stand-in.

    Returns {"code", "stdout", "stderr", "trouble", "seconds"}: `trouble` lists what a test must fail on (a foreign host, a request no
    rule answered, an unknown path). Raises FileNotFoundError when there is no claude.
    """
    binary = find_claude(claude)
    if not binary:
        raise FileNotFoundError("claude is not installed")
    Path(home).mkdir(parents=True, exist_ok=True)
    started = time.time()
    with Standin(scenario, record) as standin:
        command = [binary, *args]
        if sandbox and sys.platform == "darwin" and os.access("/usr/bin/sandbox-exec", os.X_OK):
            profile = Path(home) / ".standin-sandbox.sb"
            profile.write_text(SANDBOX)
            command = ["/usr/bin/sandbox-exec", "-f", str(profile), *command]
        process = subprocess.Popen(command, cwd=cwd, env=claude_env(standin.url, home, extra=extra_env), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            out, err = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)  # claude and whatever it started, and nothing else: its own process group
            out, err = process.communicate()
            standin.trouble.append(f"claude did not finish within {timeout} seconds and was stopped")
        trouble = list(standin.trouble)
    return {"code": process.returncode, "stdout": out, "stderr": err, "trouble": trouble, "seconds": round(time.time() - started, 2)}


# ── reading the record ──

def load(record: str) -> list:
    """Every row the stand-in recorded, in order."""
    with open(record) as f:
        return [json.loads(line) for line in f if line.strip()]


def requests(rows: list, user: str = None, turn_: int = None) -> list:
    """The model requests (not count_tokens or trouble), optionally those whose conversation's first user text holds `user`, at turn `turn_`."""
    found = [row for row in rows if "messages" in row]
    if user is not None:
        found = [row for row in found if user in first_user(row)]
    if turn_ is not None:
        found = [row for row in found if row["turn"] == turn_]
    return found


def context(row: dict) -> str:
    """What Claude Code added to the conversation as system messages: where a hook's additionalContext (SessionStart,
    SubagentStart, PreToolUse, PostToolUse) and the environment block arrive."""
    return "\n".join(text for message in row.get("messages") or [] if message.get("role") == "system" for text in texts(message.get("content")))


def trust(home: str, *folders: str):
    """Mark folders as trusted in the throwaway HOME's ~/.claude.json, as accepting the trust dialog would: a -p run in an untrusted
    folder ignores the project's allow rules."""
    path = Path(home) / ".claude.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        data = {}
    projects = data.setdefault("projects", {})
    for folder in folders:
        projects.setdefault(os.path.realpath(folder), {})["hasTrustDialogAccepted"] = True
    path.write_text(json.dumps(data, indent=2))


def tool_calls(row: dict) -> list:
    """Every tool call made in the conversation so far, as (id, name, input), from the messages the request carries."""
    calls = []
    for message in row.get("messages") or []:
        if message.get("role") == "assistant" and isinstance(message.get("content"), list):
            calls += [(b.get("id"), b.get("name"), b.get("input")) for b in message["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]
    return calls


def tool_results(row: dict, name: str = None) -> list:
    """The text of each tool result the conversation holds so far (of the tool `name` only, when given), in order."""
    names = {call_id: tool for call_id, tool, _ in tool_calls(row)}
    out = []
    for message in row.get("messages") or []:
        if message.get("role") == "user" and isinstance(message.get("content"), list):
            for block in message["content"]:
                if isinstance(block, dict) and block.get("type") == "tool_result" and (name is None or names.get(block.get("tool_use_id")) == name):
                    out.append("\n".join(texts(block.get("content"))))
    return out


def show(record: str):
    for row in load(record):
        if "messages" in row:
            print(f"{row['n']:>3} turn {row['turn']} rule={row['rule']!s:30} tools={len(row['tools'])} first user: {first_user(row)[-80:]!r}")
        else:
            print(f"{row['n']:>3} {json.dumps({k: v for k, v in row.items() if k not in ('n', 'at')})}")


def main():
    ap = argparse.ArgumentParser(description="A stand-in for the model, so real Claude Code runs offline.")
    sub = ap.add_subparsers(dest="verb", required=True)
    r = sub.add_parser("run", help="run claude once against a scenario")
    s = sub.add_parser("serve", help="serve a scenario until stopped")
    for p in (r, s):
        p.add_argument("--scenario", required=True)
        p.add_argument("--record", required=True)
    r.add_argument("--home", required=True)
    r.add_argument("--cwd", required=True)
    r.add_argument("--claude")
    r.add_argument("--timeout", type=int, default=120)
    r.add_argument("--no-sandbox", action="store_true", help="don't wrap claude in sandbox-exec")
    r.add_argument("args", nargs=argparse.REMAINDER)
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--port-file")
    w = sub.add_parser("show", help="one line per row of a record")
    w.add_argument("record")
    a = ap.parse_args()
    if a.verb == "show":
        return show(a.record)
    scenario = json.loads(Path(a.scenario).read_text())
    if a.verb == "serve":
        with Standin(scenario, a.record, a.port) as standin:
            if a.port_file:
                Path(a.port_file).write_text(str(standin.port))
            print(standin.url, flush=True)
            try:
                while True:
                    time.sleep(3600)
            except KeyboardInterrupt:
                return
    args = a.args[1:] if a.args[:1] == ["--"] else a.args
    try:
        result = run(scenario, a.record, a.home, a.cwd, args, a.claude, a.timeout, sandbox=not a.no_sandbox)
    except FileNotFoundError as missing:
        print(f"standin: {missing}", file=sys.stderr)
        sys.exit(2)
    sys.stdout.write(result["stdout"])
    sys.stderr.write(result["stderr"])
    for line in result["trouble"]:
        print(f"standin: {line}", file=sys.stderr)
    sys.exit(3 if result["trouble"] else result["code"])


if __name__ == "__main__":
    main()
