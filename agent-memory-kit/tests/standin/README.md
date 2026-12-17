# A stand-in for the model

`standin.py` is a small HTTP server that answers the Anthropic Messages API from a script. With it, the real `claude`
runs whole conversations offline and at no cost: its hooks, settings, permissions, worktrees and subagents all work as
they do for real, and only the model's replies are scripted. Every request Claude Code sends is written down, so a test
can check what a session or a helper actually received.

It is Python 3.9 standard library and has no other dependencies. It belongs to the kit's tests and isn't installed into
repositories (it isn't listed in `kit-files.txt`). The hub's tests can use it from `agent-memory-kit/tests/standin/`
without the kit depending on the hub.

## Running claude against it

```sh
python3 tests/standin/standin.py run --scenario s.json --record r.jsonl --home /tmp/h --cwd /tmp/h/repo -- -p "go" --allowedTools Bash
python3 tests/standin/standin.py show r.jsonl      # one line per request: rule, turn, tools, the last user text
```

From Python, which is how `tests/test-worktrees.py` uses it:

```python
import standin
standin.trust(home, repo)        # mark the folder trusted, or -p ignores the project's allow rules
result = standin.run(scenario, "r.jsonl", home, repo, ["-p", "go", "--allowedTools", "Bash"])
rows = standin.load("r.jsonl")
helper = standin.requests(rows, user="HELPER-")[0]
standin.context(helper)          # the system messages: where hook additionalContext lands
standin.tool_results(helper, "Bash")
```

`run` starts the server on a free loopback port and runs `claude` with:

- `ANTHROPIC_BASE_URL` pointing at the server, and a dummy `ANTHROPIC_API_KEY`;
- `HOME` set to the throwaway folder you give, so nothing of yours is read or written;
- non-essential traffic, telemetry, error reports and the auto-updater turned off;
- `HTTPS_PROXY` and `HTTP_PROXY` pointing at the server, so a request for any other host reaches it and is refused;
- on macOS, `sandbox-exec` with a profile that denies every outbound connection except to localhost.

It returns `{code, stdout, stderr, trouble, seconds}`. `trouble` lists every request that went wrong: a foreign host, a
request no rule matched, a POST to a model path it doesn't answer (only `/v1/messages` and `/v1/messages/count_tokens`
exactly, any query aside), a method to another host (CONNECT, GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS), a content-length it can't read, and any request it
failed on (a client hanging up is not trouble). Any other request to its own address (`GET /`, `/favicon.ico`, a POST off
the model paths) is answered 404 and recorded as `probe`, not trouble: Context Hub, among others, looks at listening
loopback ports with `GET /` to find dev servers. Each row's `key_ok` says whether the dummy key came through. The command-line `run` exits 3 when there was trouble. A test should fail on it,
because a quiet stand-in could be hiding a request it never answered.

When there is no `claude` (`--claude`, then `$CLAUDE`, then the `PATH`), `run` raises `FileNotFoundError` and the
command-line `run` exits 2. Tests should skip with one line, not fail.

## Writing a scenario

A scenario is JSON with an ordered list of rules. For each request, the first rule whose `when` matches gives the reply:

```json
{"rules": [
  {"name": "orchestrator launches a helper", "when": {"user": "ORCH-1", "turn": 0},
   "reply": [{"text": "Launching."},
             {"tool": "Agent", "input": {"description": "Look", "prompt": "HELPER-1: look around", "subagent_type": "general-purpose",
                                        "isolation": "worktree", "run_in_background": false}}]},
  {"name": "helper looks", "when": {"user": "HELPER-1", "turn": 0},
   "reply": [{"tool": "Bash", "input": {"command": "pwd; ls -ld memory", "description": "look"}}]},
  {"name": "helper ends", "when": {"user": "HELPER-1", "turn": 1}, "reply": [{"text": "done"}]},
  {"name": "orchestrator ends", "when": {"user": "ORCH-1", "turn": 1}, "reply": [{"text": "all done"}]}
], "default": [{"text": "ok"}]}
```

What `when` can match. Every key you give must match:

| key | matches when |
|---|---|
| `user` | the conversation's first user text contains this. Give each conversation a marker in its prompt (`ORCH-1`, `HELPER-1`), and the helper's prompt tells the two apart |
| `last` | the last user text (a tool result counts) contains this |
| `system` | the system prompt contains this |
| `turn` | the number of assistant messages so far, so 0 is the first reply, 1 comes after the first tool result, and so on |
| `tool` | this tool is among the tools offered |
| `side` | true for Claude Code's side calls (a title, a summary: requests with no tools); false for the conversation itself |

`times: N` on a rule makes it answer N times, then pass to the next rule. `default` answers anything no rule matched. A
request with no match and no default gets a 400 and is listed as trouble.

A reply is a list of blocks: `{"text": "…"}` or `{"tool": "Name", "input": {…}}`. Tool calls get ids
`toolu_standin_0001` and so on, and the stop reason is `tool_use` when the reply has one. Replies stream as SSE, as
Claude Code asks for them.

## The record

`--record` is JSON lines, one row per request: `n`, `at`, `path`, `rule` (the name that answered, `null` for none), `key_ok`,
`session`, `model`, `turn`, `tools`, `system`, `messages` (the request's messages, whole) and `reply`. Foreign requests
get a row too, with `foreign` set. `show` prints a summary.

## Limits

- Only what Claude Code 2.1.351 was seen to send is answered: `POST /v1/messages` (streamed), and `count_tokens` with a
  token count it doesn't compute. Nothing else was sent in these runs. A later version that calls other endpoints shows
  up as trouble, not as a pass.
- The model is a script. It doesn't read what it is told, so a test checks what the session received and what its
  commands did, never whether a model would have used it well.
- Token counts and usage are fixed small numbers, and there is no prompt cache, thinking or images.
- The sandbox is macOS only (`sandbox-exec`). On Linux the proxy variables still send other hosts to the stand-in, which
  refuses them, but nothing in the kernel stops a client that ignores them.
- `claude -p --worktree` leaves its worktree locked, and Claude Code keeps a helper's worktree when it has changes. Make
  the test's repositories in a throwaway folder and remove the folder.
- Each run takes about a second; each turn is one request.
