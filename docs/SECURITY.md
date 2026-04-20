# Security

agentmux is a local orchestration tool, not a hardened network service.

## Trust model

- The broker listens on a local Unix socket.
- Access control is primarily the file permission on that socket path.
- Message authorization is based on registered broker identities and role policy.
- Registered identity does **not** prove an operating-system user or process owner.

## Supported deployment modes

### Supported

- Single-user Linux workstation
- Single-user macOS development machine
- Single-user WSL2 environment on Windows

### Conditionally supported

- Shared CI or jump-box usage only if each user gets an isolated socket path,
  isolated state directory, and isolated config directory

### Not supported

- Multi-user hosts where untrusted users can access the same socket path
- Exposing the broker over TCP without adding authentication and transport security
- Treating role names as a substitute for operating-system level isolation

## What the broker enforces

- Sender must be registered before it can send normal traffic
- Sender role must be allowed to send the message kind
- Sender role may be restricted to specific recipient roles
- Socket collisions are rejected so a second broker does not silently take over

## What the broker does not enforce

- Per-process or per-user operating-system identity
- Cryptographic authentication
- Encryption in transit
- Rate limiting or flood control
- Secret redaction in message bodies, hooks, or logs

## Operator guidance

- Keep the default socket mode private (`0600`)
- Run one broker per socket path
- Use separate `AGENTMUX_SOCK`, `AGENTMUX_STATE`, and `AGENTMUX_CONFIG` paths for isolated environments
- Do not place secrets in prompts or shared memory unless the local machine is trusted for that data
- Review hook scripts carefully because hooks receive full event payloads

## Incident response basics

If you suspect unsafe local access:

1. Stop the broker
2. Remove the socket and state directory
3. Rotate any credentials that may have appeared in prompts, hooks, or logs
4. Start a fresh broker with new isolated paths
