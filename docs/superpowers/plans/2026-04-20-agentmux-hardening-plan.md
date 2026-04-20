# Agentmux Hardening Plan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Raise `agentmux` from a personal prototype to an end-to-end enterprise-ready multi-agent orchestration tool with correct DAG behavior, enforceable roles, safe broker lifecycle, and trustworthy adapter/runtime behavior.

**Architecture:** Harden the broker first because it is the system-of-record for authorization, task progression, and daemon lifecycle. Then make the CLI and adapters honor the documented contract, add realistic end-to-end verification around the broker/tmux boundary, and only after that tighten packaging, release, and operational rollout concerns for broader organizational use.

**Tech Stack:** Python 3.10+, argparse CLI, SQLite, Unix sockets, tmux, pytest

---

## File Map

- Modify: `agentmux/broker.py`
  Broker dispatch, authorization, timeout handling, daemon startup safety.
- Modify: `agentmux/store.py`
  Message lookup helpers and state transitions needed to infer graph/task metadata from refs.
- Modify: `agentmux/cli.py`
  Spawn behavior, adapter env propagation, prompt injection, safer broker commands.
- Modify: `agentmux/adapters/base.py`
  Adapter launch contract if shell quoting/env handling needs a first-class API.
- Modify: `agentmux/templates.py`
  Generated `AGENTS.md` protocol contract.
- Modify: `README.md`
  Correct user-facing workflow and rollout expectations.
- Modify: `docs/ADAPTERS.md`
  Adapter contract and examples.
- Modify: `docs/GRAPHS.md`
  Graph reply contract and examples.
- Modify: `docs/TROUBLESHOOTING.md`
  Broker startup collision and recovery guidance.
- Test: `tests/test_broker.py`
  Authorization, graph progression, daemon startup, timeout behavior.
- Test: `tests/test_cli.py`
  Spawn/adapter contract tests.
- Test: `tests/test_store.py`
  Message lookup helpers.
- Create: `tests/test_e2e.py`
  High-value broker/CLI integration tests without real LLM CLIs.

## Phase 1 Exit Criteria: Personal Prototype -> Correct Personal Tool

- DAG tasks complete when an agent replies with the minimal documented information.
- Only registered identities can send messages unless explicitly configured otherwise.
- Starting the broker twice fails safely instead of stealing the socket.
- Adapter spawn behavior matches docs or docs are reduced to match the actual contract.
- Local tests cover the above paths.

### Task 1: Fix DAG completion semantics

**Files:**
- Modify: `agentmux/broker.py`
- Modify: `agentmux/store.py`
- Modify: `tests/test_broker.py`
- Modify: `tests/test_store.py`
- Modify: `README.md`
- Modify: `docs/GRAPHS.md`
- Modify: `agentmux/templates.py`

- [ ] **Step 1: Write the failing tests**

Add tests for:
- graph task completes when `result` includes only `ref`
- graph task fails when timeout-generated `error` references a graph task
- duplicate completion reply does not regress task state

- [ ] **Step 2: Run the targeted tests to verify failure**

Run: `pytest tests/test_broker.py tests/test_store.py -q`
Expected: FAIL on the new graph-completion cases.

- [ ] **Step 3: Add message lookup helpers in the store**

Implement store helpers roughly shaped like:

```python
def get_message(self, msg_id: str) -> Optional[Dict[str, Any]]:
    ...
```

Use them to recover the original task/graph metadata from `ref_id`.

- [ ] **Step 4: Make broker completion infer task/graph from the referenced task**

Update `dispatch()` so `ack`/`result`/`error` can resolve the original message by `ref_id`, then:
- mark the original task acked/completed
- derive `task_id` and `graph_id` when missing
- advance the DAG based on the resolved task

- [ ] **Step 5: Align docs with the actual minimal reply contract**

Choose one contract and make it consistent everywhere:
- preferred: `--ref` only is sufficient because broker recovers metadata
- acceptable fallback: CLI auto-carries task/graph when replying from inbox context

- [ ] **Step 6: Run the targeted tests**

Run: `pytest tests/test_broker.py tests/test_store.py -q`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add agentmux/broker.py agentmux/store.py agentmux/templates.py README.md docs/GRAPHS.md tests/test_broker.py tests/test_store.py
git commit -m "fix: recover DAG task metadata from message refs"
```

### Task 2: Enforce sender identity and role authorization

**Files:**
- Modify: `agentmux/broker.py`
- Modify: `agentmux/roles.py`
- Modify: `README.md`
- Modify: `docs/PROTOCOL.md`
- Modify: `tests/test_broker.py`

- [ ] **Step 1: Write the failing tests**

Add tests for:
- unregistered sender is rejected
- registered sender with disallowed kind is rejected
- registered sender with allowed role succeeds
- broker-owned synthetic messages still work

- [ ] **Step 2: Run the targeted tests to verify failure**

Run: `pytest tests/test_broker.py -q`
Expected: FAIL on the new auth cases.

- [ ] **Step 3: Make sender registration explicit**

In broker dispatch:
- require `msg.sender` to be a registered agent for normal user/agent traffic
- allow a narrow internal exception for broker-originated identities such as `agentmux-broker`

- [ ] **Step 4: Tighten permission errors**

Return clear errors for:
- unknown sender
- unknown recipient if that is disallowed
- role/kind mismatch

- [ ] **Step 5: Update protocol docs**

State clearly that registration is required before sending and that role enforcement depends on registered identities, not self-declared names.

- [ ] **Step 6: Run the targeted tests**

Run: `pytest tests/test_broker.py -q`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add agentmux/broker.py agentmux/roles.py README.md docs/PROTOCOL.md tests/test_broker.py
git commit -m "fix: require registered sender identities for broker dispatch"
```

### Task 3: Make broker startup/shutdown safe

**Files:**
- Modify: `agentmux/broker.py`
- Modify: `agentmux/cli.py`
- Modify: `docs/TROUBLESHOOTING.md`
- Modify: `tests/test_broker.py`

- [ ] **Step 1: Write the failing tests**

Add tests for:
- live broker prevents second startup on the same socket
- stale socket file is cleaned up and startup proceeds
- stale pid file does not block startup forever

- [ ] **Step 2: Run the targeted tests to verify failure**

Run: `pytest tests/test_broker.py -q`
Expected: FAIL on the daemon collision cases.

- [ ] **Step 3: Add explicit startup checks**

Implement startup logic:
- if socket exists and responds to ping, abort startup
- if socket exists but no process is serving it, clean it up
- pid file is advisory, not the sole lock

- [ ] **Step 4: Improve operator-facing CLI messages**

Make `agentmux daemon` and `agentmux status` clearly report:
- broker already running
- stale socket cleaned
- pid mismatch/stale pid detected

- [ ] **Step 5: Run the targeted tests**

Run: `pytest tests/test_broker.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add agentmux/broker.py agentmux/cli.py docs/TROUBLESHOOTING.md tests/test_broker.py
git commit -m "fix: prevent split-brain broker startup"
```

### Task 4: Make adapter spawn behavior match the documented contract

**Files:**
- Modify: `agentmux/cli.py`
- Modify: `agentmux/adapters/base.py`
- Modify: `docs/ADAPTERS.md`
- Modify: `tests/test_cli.py`

- [ ] **Step 1: Write the failing tests**

Add tests for:
- `adapter.env` is included in spawned pane env
- `pre_prompt` is injected when configured
- `shell` adapter behavior remains sane
- custom `--run` still works

- [ ] **Step 2: Run the targeted tests to verify failure**

Run: `pytest tests/test_cli.py -q`
Expected: FAIL on adapter env/prompt cases.

- [ ] **Step 3: Pick and codify the adapter launch model**

Recommended:
- `tmux.new_window(..., env=merged_env)` where `merged_env = base_env + adapter.env`
- launch the command first
- send `pre_prompt` as a separate `tmux.send_keys(..., enter=True)` only when non-empty

If shell quoting becomes fragile, extend `Adapter` with a list-based launch API instead of string concatenation.

- [ ] **Step 4: Update docs to match the real behavior**

Make the docs precise about:
- when `pre_prompt` is sent
- when adapter env is applied
- expectations for interactive vs scripted agents

- [ ] **Step 5: Run the targeted tests**

Run: `pytest tests/test_cli.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add agentmux/cli.py agentmux/adapters/base.py docs/ADAPTERS.md tests/test_cli.py
git commit -m "fix: honor adapter environment and pre-prompt settings"
```

## Phase 2 Exit Criteria: Team-Safe

- The tool has realistic end-to-end coverage around the broker/CLI contract.
- Failure modes are visible and recoverable by another engineer, not only the author.
- Install, demo, and docs produce the same behavior the code implements.
- Test suite runs reliably in a default contributor environment.

### Task 5: Build a deterministic end-to-end test harness

**Files:**
- Create: `tests/test_e2e.py`
- Modify: `tests/conftest.py`
- Modify: `examples/auto_responder.sh` if needed for stable test fixtures

- [ ] **Step 1: Write the first e2e scenario**

Create a scenario that covers:
- broker startup
- planner/executor registration
- graph launch
- ack + result path
- graph reaches `done`

- [ ] **Step 2: Add a failure-path scenario**

Cover:
- missing ack timeout
- error propagation
- graph reaches `failed`

- [ ] **Step 3: Make the tests environment-safe**

Avoid assumptions that break on macOS sandboxed temp dirs or missing tmux by:
- isolating socket/config/state paths
- stubbing tmux nudges where needed
- using direct broker/client calls where tmux is not the behavior under test

- [ ] **Step 4: Run the new e2e tests**

Run: `pytest tests/test_e2e.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/test_e2e.py tests/conftest.py examples/auto_responder.sh
git commit -m "test: add deterministic e2e coverage for broker workflows"
```

### Task 6: Normalize install and contributor setup

**Files:**
- Modify: `scripts/install.sh`
- Modify: `pyproject.toml`
- Modify: `README.md`
- Modify: `docs/README.md`

- [ ] **Step 1: Audit install assumptions**

Document exactly what is required:
- supported OS targets
- Python version
- tmux version
- optional deps for YAML and demo scripts

- [ ] **Step 2: Remove install ambiguity**

Recommended changes:
- ensure `pyyaml` is clearly required for YAML graph users
- ensure `jq` is clearly required for demo scripts
- make manual install and scripted install produce the same artifacts

- [ ] **Step 3: Add a contributor smoke-test section**

Provide one minimal command sequence that proves a fresh install works end-to-end.

- [ ] **Step 4: Run the smoke path manually**

Run:
- `python -m pip install -e .`
- `agentmux install`
- a minimal broker + register + send/inbox flow

Expected: works exactly as documented.

- [ ] **Step 5: Commit**

```bash
git add scripts/install.sh pyproject.toml README.md docs/README.md
git commit -m "docs: align installation and contributor setup with actual runtime"
```

### Task 7: Improve observability and operator ergonomics

**Files:**
- Modify: `agentmux/cli.py`
- Modify: `agentmux/dashboard.py`
- Modify: `README.md`
- Modify: `docs/TROUBLESHOOTING.md`
- Modify: `tests/test_cli.py`

- [ ] **Step 1: Add targeted operator use-cases**

Prioritize:
- clear broker-health reporting
- clearer graph failure reasons in CLI output
- safer stop/kill behavior
- better stale-state guidance

- [ ] **Step 2: Write tests for CLI/operator output where stable**

Cover:
- duplicate daemon start
- broker down
- graph failed status rendering

- [ ] **Step 3: Implement the minimal UX improvements**

Keep scope narrow: fix confusing operational edges without redesigning the UI.

- [ ] **Step 4: Run the tests**

Run: `pytest tests/test_cli.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add agentmux/cli.py agentmux/dashboard.py README.md docs/TROUBLESHOOTING.md tests/test_cli.py
git commit -m "feat: improve operator visibility for broker and graph state"
```

## Phase 3 Exit Criteria: Org-Rollout

- Multiple engineers can install, operate, and extend the tool without tribal knowledge.
- Security/authorization expectations are explicit and enforced.
- Release, support, and rollout docs reflect the tool’s actual maturity and constraints.
- The repo is publishable as a maintained project rather than a demo snapshot.

### Task 8: Define security and trust boundaries explicitly

**Files:**
- Modify: `README.md`
- Modify: `docs/ARCHITECTURE.md`
- Modify: `docs/PROTOCOL.md`
- Create: `docs/SECURITY.md`

- [ ] **Step 1: Write down the actual trust model**

Cover:
- local-only scope
- Unix socket permission assumptions
- what registration guarantees
- what it does not protect against
- expectations for shared multi-user hosts

- [ ] **Step 2: Document supported deployment modes**

Separate:
- personal workstation
- trusted team workstation/WSL
- unsupported or higher-risk multi-user setups

- [ ] **Step 3: Add operator guidance**

Include:
- safe socket path choices
- config directory ownership expectations
- cleanup/recovery steps

- [ ] **Step 4: Review docs against code**

No aspirational language that the code does not already satisfy.

- [ ] **Step 5: Commit**

```bash
git add README.md docs/ARCHITECTURE.md docs/PROTOCOL.md docs/SECURITY.md
git commit -m "docs: define security model and supported deployment boundaries"
```

### Task 9: Prepare release-quality repository hygiene

**Files:**
- Create or modify later when repo is git-initialized: `.gitignore`, `.gitattributes`, issue templates, release notes template, contribution docs
- Modify: `README.md`
- Create: `CONTRIBUTING.md`
- Create: `CHANGELOG.md`

- [ ] **Step 1: Initialize repository hygiene once the code is Phase-2 clean**

Do not do this before the broker/CLI correctness fixes land.

- [ ] **Step 2: Add maintainer-facing contributor docs**

Cover:
- local development
- test commands
- supported scope
- how to add adapters safely

- [ ] **Step 3: Add release notes discipline**

Track user-visible fixes and known limitations.

- [ ] **Step 4: Commit**

```bash
git add .gitignore .gitattributes CONTRIBUTING.md CHANGELOG.md README.md
git commit -m "chore: add release-quality repo hygiene and contributor docs"
```

### Task 10: Gate public publish and org rollout

**Files:**
- No code-first requirement; this is a release checkpoint.

- [ ] **Step 1: Run the full verification suite**

Run: `pytest -q`
Expected: PASS.

- [ ] **Step 2: Execute a manual scripted smoke walkthrough**

Verify:
- install
- daemon lifecycle
- agent registration
- send/inbox/history
- graph success path
- graph failure path
- adapter spawn path

- [ ] **Step 3: Freeze the rollout statement**

Only after all previous tasks pass, decide one of:
- personal alpha
- team beta
- org pilot
- public release

- [ ] **Step 4: Initialize git and publish**

Only if all gates above are green:

```bash
git init
git add .
git commit -m "chore: initial import of hardened agentmux"
git branch -M main
git remote add origin https://github.com/pyaichatbot/agentmux.git
git push -u origin main
```

- [ ] **Step 5: Commit follow-up release notes if needed**

```bash
git add CHANGELOG.md README.md
git commit -m "docs: publish rollout status and release notes"
git push
```

## Recommended Execution Order

1. Task 1: DAG completion semantics
2. Task 2: sender identity and authorization
3. Task 3: broker startup safety
4. Task 4: adapter contract
5. Task 5: deterministic e2e harness
6. Task 6: install normalization
7. Task 7: observability and ergonomics
8. Task 8: security/trust boundaries
9. Task 9: repo hygiene
10. Task 10: public publish gate

## Publish Decision Right Now

Do **not** initialize or push the repo yet.

Reasons:
- core DAG behavior is currently inconsistent with the public contract
- role enforcement is bypassable
- daemon startup can create split-brain state
- adapter behavior does not match docs
- the workspace is not currently a git repository

Publishing before Tasks 1-5 are complete would lock in avoidable trust debt.
