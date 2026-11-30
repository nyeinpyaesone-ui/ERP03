# ERP03 MCP policy

This file documents intended agent boundaries; it is not an MCP server configuration.

## Configuration rule
Do not add a project `.mcp.json` until a real MCP server has been selected and its supported transport, command or endpoint, authentication, and environment-variable contract have been verified.

When adding a server, use the host application's documented `mcpServers` schema. Reference credentials through environment variables; never place tokens or passwords in this repository.

## Intended access boundaries
- Repository filesystem access is limited to the ERP03 working tree.
- Source-control access is limited to the repository and must preserve protected-branch and review policies.
- Browser access is limited to explicitly approved documentation and test targets.
- No production access, deployment, migration, secret mutation, or policy-gate changes without explicit authorization.

## Safety
- Do not grant broad shell access or automatic MCP approvals to untrusted tasks.
- Do not invent server commands, endpoints, or credentials.
- Keep secrets outside the repository and use OS permissions and CI secret stores.
