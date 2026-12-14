---
name: new-adr
description: Record or change a design decision in the docs vault - a dated update in an existing ADR, or a new ADR (possibly superseding one) plus the Decision Register entry. Use when a team decision is made or changed, or when code would contradict an ADR.
---

# New ADR or ADR update

Folder: `docs/PraticalPlan/02 Decisions/`. Index: `Decision Register.md`. ADR format: `docs/Dev_Strategy.md` §19 (Status / Context / Decision / Consequences). Never edit a decision silently.

## Changing an existing ADR

1. Add a dated section in the Decision part, after the last update:
   `### Update YYYY-MM-DD: <what changed> (<who decided>, #issue)`. Say what the old text said and why it changed. Do not rewrite the old text; strike it (`~~…~~`) only if a reader could act on it, and point to the update.
2. Frontmatter: set `updated: YYYY-MM-DD`.
3. Glossary: add or fix the terms the update touches.
4. Decision Register: add the change to the dated "What changed on YYYY-MM-DD" section (create it if today has none); change the Status column only if the status changed.
5. Pages that repeat the old decision (Safety Rules, architecture notes, `CLAUDE.md`): update them and cite `ADR-0NN update YYYY-MM-DD`.

## New ADR

1. Next free number: `ls "docs/PraticalPlan/02 Decisions"`. File `ADR-0NN <Title>.md`.
2. Copy the structure of a recent ADR (e.g. `ADR-024 OTA Firmware Updates.md`): frontmatter (`title: ADR-0NN — <Title>`, `type: adr`, `status: proposed|accepted`, `date`, `updated`, `project: SEA autonomous drone`, `tags`), a status callout (who accepted it, when, issue/PR), then `## 1. Context`, `## 2. Options considered`, `## 3. Decision`, `## 4. Consequences`, `## 5. Related pages`, `## 6. Glossary`.
3. Superseding: the new ADR says `Supersedes [[ADR-0XX …|ADR-0XX]]`; the old one gets a dated update and status `superseded`, pointing to the new one.
4. Decision Register: a row in §1 and a line in the dated "What changed" section.
5. `CLAUDE.md` ADR index table: add the number in its area.

Links are Obsidian wikilinks (`[[ADR-011 FC UART Allocation|ADR-011]]`), dates absolute, English only.
