# agentmux docs

Deep-dive docs. Start with the top-level `README.md` for install and quickstart.

| doc                    | what's in it                                   |
|------------------------|------------------------------------------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, threading model, design choices. |
| [PROTOCOL.md](PROTOCOL.md)         | Wire format, message kinds, state machine.   |
| [GRAPHS.md](GRAPHS.md)             | DAG task graphs: spec, lifecycle, failures.  |
| [ROLES.md](ROLES.md)               | Role-based permissions, custom roles.        |
| [HOOKS.md](HOOKS.md)               | Event hooks, env vars, examples.             |
| [ADAPTERS.md](ADAPTERS.md)         | Built-in adapters, writing new ones.         |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Common failures and fixes.             |
| [SECURITY.md](SECURITY.md)         | Trust boundaries and supported deployments.  |

## Reading order

**New user**: `README.md` → `PROTOCOL.md` → `GRAPHS.md`.

**Extending agentmux**: `ARCHITECTURE.md` → `ADAPTERS.md` → `HOOKS.md`.

**Operating agentmux in production**: `SECURITY.md` → `ROLES.md` → `HOOKS.md` → `TROUBLESHOOTING.md`.
