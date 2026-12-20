# Optional Paperclip coordination

[Paperclip](https://github.com/paperclipai/paperclip) is an MIT-licensed
Node.js/React agent coordination application. Its upstream README lists
Node.js 24.11+ and pnpm 9.15+ for source development. Local installations
use an embedded PostgreSQL database. Source development may also need Rust
for the native runner. Review the current upstream instructions before
installing.

The [Codex adapter](https://docs.paperclip.ing/docs/reference/adapters/codex)
uses the Codex CLI and authentication on the host. Upstream describes the
classic `codex_local` adapter and a newer Paperclip Runner. The documented
automatic runner qualification covers macOS and Linux, with Windows using
legacy selection. Check the installed version's adapter test before assigning
work. Agent usage can incur provider costs.

## Local review packet

```powershell
python -m polyreversal.coordination_packet --calibration reports/calibration-forward.json --graph reports/lead-lag-live.json --output reports/paperclip-review.json
```

The packet contains curated task descriptions and numeric aggregate evidence.
Its format is local to PolyReversal. The optional sync command translates
it into Paperclip issues through the local API. The default is a dry run.

```powershell
python -m polyreversal.paperclip_sync --packet reports/paperclip-review.json --company COMPANY_ID
```

With a running local instance and a configured company, `--publish` creates
backlog issues. Add `--coordinator-agent AGENT_ID` to assign a separate
coordination issue to an existing agent. That issue is created with
todo status and can start agent work. Configure provider budgets and
workspace permissions before publishing. If authentication is required,
set `PAPERCLIP_API_KEY` in the environment. The client accepts loopback
HTTP only, skips existing marked issues and does not automatically retry
failed writes. Check the issue list after an error before retrying.

The client creates no agents and never starts services. Assign separate
research and review workspaces, and configure budgets and approval gates in Paperclip.
Keep credentials and live trading outside agent workspaces.

The upstream quickstart describes `npx paperclipai@latest onboard --yes`
for a trusted loopback instance. Review and pin a release before installing.
The sync client has offline tests. No Paperclip instance or provider
authentication has been tested here.
