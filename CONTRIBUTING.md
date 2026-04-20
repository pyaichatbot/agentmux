# Contributing

## Local setup

```bash
python3 -m pip install -e ".[dev,yaml]"
agentmux install
```

Recommended local tools:

- `tmux`
- `jq`
- `graphviz`

## Development workflow

1. Run focused tests while iterating
2. Run `pytest -q` before opening a PR
3. Update docs whenever the CLI, protocol, roles, or deployment story changes
4. Keep adapter behavior and documentation in sync

## Test commands

```bash
pytest tests/test_broker.py -q
pytest tests/test_e2e.py -q
pytest tests/test_cli.py -q
pytest -q
```

Broker socket tests require a normal local environment because they bind real
Unix sockets.

## Scope guidelines

- Keep agentmux local-first
- Avoid adding networked behavior without an explicit security model
- Prefer deterministic tests over shell-script demos for regression coverage
- Treat docs as part of the interface, not optional follow-up work

## Adding adapters

When adding or changing an adapter:

1. Define the adapter in `agentmux/adapters/`
2. Register it in `agentmux/adapters/__init__.py`
3. Add or update tests in `tests/test_cli.py`
4. Update `docs/ADAPTERS.md`

## Release checklist

1. `pytest -q`
2. Manual smoke test of broker lifecycle and one graph run
3. Review `CHANGELOG.md`
4. Confirm README install steps still match the code
