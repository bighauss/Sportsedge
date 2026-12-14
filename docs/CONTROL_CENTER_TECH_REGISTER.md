# SportsEdge external technology decision register

Checked 2026-12-14 UTC. GitHub metadata reports the default branch, latest push date, archive flag and license classification; it is not a dependency, security or legal audit. A pinned review is listed separately below. `DEFER` means no new setup; `PROTOTYPE` means a candidate for a bounded trial after its gate, not authorization to install. No package, model, service, or trial account was installed for this review.

**Default:** One existing GitHub repo, Jetpost for coordination, one private SQLite registry and one command ingress. Deterministic Python first. Never route private odds or credentials through research tools. No additional spending, credentials, subscriptions or hardware unless approved.

| Candidate | GitHub license signal / latest push | Decision | SportsEdge reason |
|---|---|---|---|
| [paperclip](https://github.com/paperclipai/paperclip) | MIT / 2026-12-14 | **DEFER** | Compare task ownership only; separate service overlaps SQLite and Jetpost. |
| [multica](https://github.com/multica-ai/multica) | NOASSERTION / 2026-12-14 | **DEFER** | Existing GitHub and Jetpost cover collaboration; review custom license and separate runtime first. |
| [gastown](https://github.com/gastownhall/gastown) | MIT / 2026-11-14 | **REUSE SELECTED COMPONENTS** | Use isolated-worktree and handoff patterns, not its scheduler or database. |
| [orca](https://github.com/stablyai/orca) | MIT / 2026-12-14 | **DEFER** | Agent workspace UI overlaps existing runtimes; no consumer-plan-to-API assumption. |
| [AionUi](https://github.com/iOfficeAI/AionUi) | Apache-2.0 / 2026-11-05 | **DEFER** | Another operator UI is not needed during first mobile dashboard build. |
| [MetaGPT](https://github.com/FoundationAgents/MetaGPT) | MIT / 2026-01-21 | **DEFER** | Role delegation is not yet blocked by the existing lightweight queue. |
| [crewAI](https://github.com/crewAIInc/crewAI) | MIT / 2026-12-14 | **DEFER** | Do not introduce a second workflow runtime for this first provider adapter. |
| [open-multi-agent](https://github.com/open-multi-agent/open-multi-agent) | MIT / 2026-12-13 | **DEFER** | Revisit approval records only if native audit controls prove insufficient. |
| [agentic-framework](https://github.com/jeweledtech/agentic-framework) | MIT / 2026-11-04 | **DEFER** | Broad automation framework adds scope before the first host is certified. |
| [grokbot-boss-mode](https://github.com/stoyanovvK/grokbot-boss-mode) | MIT / 2026-12-13 | **DEFER** | Model labels, actual adapters and permitted subscription access need verification. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | MIT / 2026-12-14 | **PROTOTYPE** | First choice for no-recurring-API-cost local inference, after host and model checks. |
| [github-mcp-server](https://github.com/github/github-mcp-server) | MIT / 2026-12-14 | **REUSE SELECTED COMPONENTS** | Reuse read-only review/tool scoping; current GitHub connector stays the default. |
| [serena](https://github.com/oraios/serena) | NOASSERTION / 2026-12-14 | **PROTOTYPE** | Try symbol-aware navigation on a public checkout only if plain search is insufficient. |
| [context7](https://github.com/upstash/context7) | MIT / 2026-12-14 | **DEFER** | Official docs search already works; remote quotas and privacy need verification. |
| [playwright-mcp](https://github.com/microsoft/playwright-mcp) | Apache-2.0 / 2026-12-14 | **PROTOTYPE** | Use only for dashboard UI checks once the local interface exists. |
| [chrome-devtools-mcp](https://github.com/ChromeDevTools/chrome-devtools-mcp) | BSD-3-Clause / 2026-12-14 | **DEFER** | Keep browser testing to one tool unless diagnostic needs justify a second. |
| [firecrawl-mcp-server](https://github.com/firecrawl/firecrawl-mcp-server) | MIT / 2026-12-14 | **REUSE SELECTED COMPONENTS** | Existing connector for permitted public lookup; no second deployment or paid extraction. |
| [apify-mcp-server](https://github.com/apify/apify-mcp-server) | MIT / 2026-12-14 | **DEFER** | Do not assume free Actor, data reuse permission, or capture authorization. |
| [MCP](https://github.com/jina-ai/MCP) | Apache-2.0 / 2026-12-03 | **DEFER** | Another search/extraction service overlaps current public lookup. |
| [dbhub](https://github.com/bytebase/dbhub) | MIT / 2026-12-10 | **DEFER** | Use SQLite CLI/read-only scripts; no database exposed to an agent connector. |
| [sentry-mcp-server](https://github.com/getsentry/sentry-mcp-server) | unverified / lookup blocked | **DEFER** | Supplied repository path returned 404; do not infer the official service is unavailable. |
| [mcp-grafana](https://github.com/grafana/mcp-grafana) | Apache-2.0 / 2026-12-11 | **DEFER** | Start with local metadata health checks; no extra monitoring service. |
| [n8n-mcp](https://github.com/czlonkowski/n8n-mcp) | MIT / 2026-12-14 | **DEFER** | A second scheduler breaks the single-dispatch requirement. |
| [servers](https://github.com/modelcontextprotocol/servers) | NOASSERTION / 2026-12-13 | **REUSE SELECTED COMPONENTS** | Use documented capability and auth patterns, not blanket installation. |
| [system-prompts-and-models-of-ai-tools](https://github.com/x1xhlol/system-prompts-and-models-of-ai-tools) | GPL-3.0 / 2026-10-12 | **REJECT** | Do not import or execute third-party proprietary prompt dumps; use public documentation only. |
| [Unbottled](https://unbottled.ai) | API, license and cost unverified | **DEFER** | A free website is not evidence of authorized free API access. Never send private data to an unverified provider. |

The incomplete ai-sub and Experiential Labs URLs are not adoption candidates until the exact original links are recovered; no missing path components were inferred.

## Pinned priority checks

| Project / source pin | Requirements, permissions and cost | Decision gate |
|---|---|---|
| [paperclip `3ebafbfb78ab`](https://github.com/paperclipai/paperclip/blob/3ebafbfb78ab17d2d92ffb85b51cb0c15018117e/docs/start/quickstart.md) | Node.js 24.11+ and pnpm for source development, embedded PostgreSQL; brings its own runtime and agents require their own authorized access. No paid setup or verified zero-cost operation assumed. | Local pilot did not prove startup and atomic checkout end to end. Revisit only with a least-privilege, local run and no duplicate scheduler. |
| [multica `e156722e51df`](https://github.com/multica-ai/multica/blob/e156722e51df67d541928b68aafa1e02da6a2d41/SELF_HOSTING.md) | Docker Compose and PostgreSQL 17; optional Node collaboration service. Project license adds terms to Apache-2.0 and excludes separately licensed enterprise directories; telemetry is documented as default-on. | Use neither the host nor the daemon until permissions and custom license are reviewed and a clear gap justifies another service. |
| [gastown `94cc82289d2e`](https://github.com/gastownhall/gastown/blob/94cc82289d2ead275a62e1db4ef1d4ada4a1f98e/docs/INSTALLING.md) | Native toolchain or Docker Compose; worktrees, Beads, Dolt and tmux. MIT signal; agent runtime cost is separate. | Reuse branch-isolation and handoff patterns. Its state store and manager would overlap SportsEdge today. |
| [llama.cpp `e1d0e16f7e9c`](https://github.com/ggml-org/llama.cpp/blob/e1d0e16f7e9c7cc7917258709e21989f0ecfd093/tools/server/README.md) | CPU/GPU local inference and quantized GGUF; runner MIT does not license the model weights. Memory depends on weights, context and backend. Host CPU, RAM and storage not yet measured. | Verify model license and digest, benchmark a small quantized model on existing hardware, and test strict structured outputs on nonprivate tasks. No model download or hardware purchase yet. |
| [github-mcp-server `e862f7f3b65b`](https://github.com/github/github-mcp-server/blob/e862f7f3b65b650f837030fa81edfeacaaa790fd/README.md) | Scoped tools and read-only mode; GitHub authorization still required. Local exchange or managed service has its own access rules. | Current connector provides needed operations; only add the official server for an identified gap under least privilege. |
| [serena `03188c1e6f84`](https://github.com/oraios/serena/blob/03188c1e6f84ea4dba9c5cc30f2ed90a67f9a0fb/LICENSE) | Split license: SolidLSP MIT, other repository components as described in the license; language-server backend. Tool and LSP process would see files they are allowed to read. | Use a public-code-only sandbox and compare against Git/rg. Do not vendor or copy code until component licenses are reviewed. |
| [context7 `9ff8295b8bb4`](https://github.com/upstash/context7/blob/9ff8295b8bb4a2be626396ad502943d98c291dad/README.md) | Documented CLI requires Node.js 22.13+; free API key is recommended for higher rate limits, but quota and service terms are not verified for this account. | Use current official-doc lookup unless an explicit missing-doc problem justifies a rate-limited integration. |

**Build priority after this pass:** keep the authenticated local command path and CBB native worker moving. Evaluate llama.cpp on the intended existing host after capacity and licensing checks; no orchestrator swap, paid API, or redundant scheduler.

### Additional database candidates from the owner handoff

- [Neon MCP](https://github.com/neondatabase/mcp-server-neon) — **DEFER**. PostgreSQL and the management API add another state store and credentials. Reopen only on evidence that SQLite cannot satisfy a required multi-host consistency or durability property.
- [MongoDB MCP](https://github.com/mongodb-js/mongodb-mcp-server) — **DEFER**. No document database requirement for the run registry. Verify current access terms and read/write scopes before reconsidering.
- [Redis MCP](https://github.com/redis/mcp-redis) — **DEFER**. No second queue/cache while durable local SQLite claims and deduplication meet the need. Revisit only with measured contention and explicit durability design.
- GitHub #687 is the durable handoff and review record; Jetpost is optional. No core queue, recovery, CI, or provider action should require a Jetpost reply, usage remaining, or the owner being awake.

The CBB, CFB, MLB and PGA audit PDFs and main-repository audit are research inputs, not releases. Reconcile each recommendation against the current exact sport branch before implementing it. The NFL worker and archived settlement evidence already supersede the older summary that capture preflight was the latest checkpoint.
