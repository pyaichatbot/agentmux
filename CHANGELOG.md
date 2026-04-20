# Changelog

## 0.4.0 - 2026-04-20

- fixed DAG task completion so graph replies can progress from `--ref` alone
- enforced registered sender identities before broker dispatch
- prevented duplicate live brokers from silently taking over the socket path
- applied adapter `env` and `pre_prompt` during spawn
- added deterministic e2e coverage for graph success and timeout failure flows
- improved graph status output with failure/result detail
- documented security boundaries, contributor workflow, and rollout guidance
