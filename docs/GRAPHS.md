# Task graphs (DAG)

Declare a multi-agent workflow as a dependency graph. Broker dispatches tasks
when their dependencies complete.

## Spec format

YAML or JSON. Top-level:

```yaml
name: my-workflow          # optional
description: ...           # optional
tasks:                     # required, array
  - name: ...              # required, unique in graph
    agent: ...             # required, recipient agent name
    prompt: ...            # required, body of the task message
    deps: [...]            # optional, list of task names
```

## Example

```yaml
# examples/graph.yaml
name: add-health-endpoint

tasks:
  - name: plan
    agent: planner
    prompt: Design a /health endpoint.
    deps: []

  - name: research
    agent: researcher
    prompt: Find existing /health conventions.
    deps: []

  - name: implement
    agent: executor
    prompt: Build the endpoint per the plan.
    deps: [plan, research]

  - name: test
    agent: reviewer
    prompt: Run the test suite. Return pass/fail.
    deps: [implement]
```

## Validation

When a graph is launched, the broker validates:

- Every task has `name`, `agent`, `prompt`.
- Task names are unique.
- All `deps` reference existing tasks.
- No cycles (via DFS coloring).

Invalid specs are rejected; nothing is persisted.

## Lifecycle

```
  user: agentmux graph run spec.yaml
                    │
                    ▼
          ┌───────────────────┐
          │ graph: running    │  ← created in DB with all tasks as 'pending'
          └─────────┬─────────┘
                    │
                    ▼  (every 3s, runner thread)
          ┌───────────────────┐
          │ find ready tasks  │  ← pending + all deps done
          └─────────┬─────────┘
                    │
                    ▼
          ┌───────────────────┐
          │ dispatch to agent │  ← sends task message, sets task=running
          └─────────┬─────────┘
                    │
                    ▼  (agent replies with result or error)
          ┌───────────────────┐
          │ task: done/failed │  ← _progress_task updates status
          └─────────┬─────────┘
                    │
                    ▼  (when all tasks terminal)
          ┌───────────────────┐
          │ graph: done/failed│  ← fires on_graph_done hook
          └───────────────────┘
```

## Task statuses

- `pending` — waiting on deps or dispatch.
- `running` — task message sent, awaiting result.
- `done` — agent returned a `result`.
- `failed` — agent returned an `error`, or the task timed out.
- `skipped` — reserved; not currently set automatically.

## Failure semantics

By default, a task's failure does NOT cascade. Downstream tasks with a failed
dep will remain `pending` forever — their deps never become `done`.

To get a "fail-fast" graph, add a hook:

```bash
# ~/.config/agentmux/hooks.d/on_error.sh
#!/usr/bin/env bash
graph=$(echo "$AGENTMUX_PAYLOAD" | jq -r '.graph // empty')
[ -z "$graph" ] && exit 0
# ... custom logic to cancel graph ...
```

A richer failure policy (retry, skip, mark-dependents-failed) is on the roadmap.

## Commands

```bash
agentmux graph run spec.yaml                  # launch, return graph id
agentmux graph run spec.yaml --wait           # block until done/failed
agentmux graph run spec.yaml --wait --timeout 600

agentmux graph list                           # all graphs ever launched
agentmux graph list --json

agentmux graph status <graph-id>              # status + task table
agentmux graph status <graph-id> --json

agentmux graph render <graph-id>              # ASCII table
agentmux graph render <graph-id> --format dot # Graphviz DOT
agentmux graph render <graph-id> --format dot | dot -Tpng > graph.png
```

## Agent side

Agents don't need to know anything about graphs. They receive normal task
messages; the only difference is that `task` and `graph` attributes are set.

When they reply, `--ref <message-id>` is sufficient for the broker to recover
the graph metadata and progress the task:

```bash
# Minimal reply: broker resolves task/graph from the referenced task message.
agentmux send --from executor --to planner \
  --kind result \
  --ref "$message_id" \
  "implementation complete"
```

If you already have explicit task metadata, you can send it too:

```bash
agentmux send --from executor --to planner \
  --kind result \
  --ref "$message_id" \
  --task "$task_node_id" \
  --graph "$graph_id" \
  "implementation complete"
```

The example `auto_responder.sh` does this correctly — use it as a template.

## Designing good graphs

- **Keep prompts self-contained.** The executor won't have context from the
  plan automatically. Either pass plan output through shared memory, or
  write prompts that assume nothing.
- **Use shared memory for hand-offs.** Have the planner write its plan to
  `agentmux memory set graph-<id> plan "..."`, and have the executor's
  prompt instruct it to read that key.
- **Keep graphs small.** 3–8 tasks is the sweet spot. Bigger workflows
  should be composed from multiple graphs.
- **Make tasks idempotent.** Timeouts + retries may re-run them.
