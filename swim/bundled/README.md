# Bundled skills

Skills Swim ships with. At startup `agents.seed_bundled()` copies each one into Zero's library, once (a skill the owner
removes is not brought back; one the owner edited is never overwritten). Other workspaces tick them in Preferences.

- `skills/*` (9 legal skills: review-contract, triage-nda, legal-risk-assessment, compliance-check, vendor-check,
  legal-response, brief, meeting-briefing, signature-request): from Anthropic's `legal` plugin,
  https://github.com/anthropics/knowledge-work-plugins/tree/main/legal (v1.3.0, Apache-2.0, `LICENSE-anthropic-legal`).
  Changed: the link to the plugin's CONNECTORS.md (not shipped) is a one-line explanation of the `~~category` placeholders.

## Specialists

`agents/*` (SDR, Demand Jenny for demand generation, Asset producer, Accountant, Project manager, Warden for defensive security): general agents that
`agents.seed_agents()` makes in Zero at startup, once each, ready for any workspace to hire (Agents → Hire). Each is a
brief (`agent.md`) that works from Swim's own panels: Knowledge, People, the Inbox, the backlog, the calendar, the books.
One the owner removes is not brought back; one they edit is never overwritten. Written for Swim, no outside source, but for
Demand Jenny's skills (`agents/demand-jenny/skills/*`: ads, ad-creative, conversion-tracking, attribution, analytics,
ab-testing, cro, marketing-plan, product-marketing, seo-audit, ai-seo, schema): from https://github.com/coreyhaines31/marketingskills (commit
52e78c7, 2026-12-21, MIT, `LICENSE-marketingskills`). Changed: their `evals/` folders left out. They are her own copies,
which she edits; not kept in step with upstream.

## Installed on request

Not shipped here: optional skills are fetched from their repo by `swim install <id>` (`agents.EXTRAS`), into
`$SWIM_HOME/extras/<id>/`, and kept in step daily (skillsync.py). `avalanche`, how to write, run and debug Avalanche
workflows, from https://github.com/avalanche-run/avalanche/tree/main/skills/avalanche (MIT).
