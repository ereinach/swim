# Bundled skills

Skills Swim ships with. At startup `agents.seed_bundled()` copies each one into Zero's library, once (a skill the owner
removes is not brought back; one the owner edited is never overwritten). Other workspaces tick them in Preferences.

- `skills/*` (9 legal skills: review-contract, triage-nda, legal-risk-assessment, compliance-check, vendor-check,
  legal-response, brief, meeting-briefing, signature-request): from Anthropic's `legal` plugin,
  https://github.com/anthropics/knowledge-work-plugins/tree/main/legal (v1.3.0, Apache-2.0, `LICENSE-anthropic-legal`).
  Changed: the link to the plugin's CONNECTORS.md (not shipped) is a one-line explanation of the `~~category` placeholders.
