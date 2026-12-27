# two-act-docs

Technical documentation in two parts, with Visio-style Mermaid diagrams.

One page serves two readers. The **Overview** is for senior, non-technical stakeholders: what
the system does, how the parts connect, and how it is kept safe — in about 400 words
and one picture, with an honest line about the risk that remains. The **Technical
reference** is for engineers: components, commands with their expected result, faults, and the undo for
every change. Both parts use the same names for the same things.

This is progressive disclosure: the simple version first, then the detail. "Two acts" is
the skill's name for it and does not appear on the pages it writes.

Ships two Mermaid templates built on an invented room booking system, the rules that
make a diagram readable at page width, and a site-notes template for a private notes
file your agent keeps locally, so it can learn your own wiki's quirks without
publishing them.

## Prerequisites

- A wiki you can edit (Confluence, MediaWiki, a GitHub wiki, or any Markdown that
  renders images). No plugin is assumed.
- For rendering diagrams: Node.js with `npx` and a network connection. The first
  `mermaid-cli` run downloads a headless browser, so it is slow.
- A way to attach an image to a page, and a way to read the page back afterwards.
- Optional: a place to keep private wiki facts (`references/site-notes.md`) out of
  version control. Never a password: this skill needs no credential, and the page
  itself must never contain one.
- Tested on Linux (2026-12-26). macOS and Windows are untested; on Windows use WSL, or
  let your agent do the copying with the install prompt below.

## Installation

Copy the skill into your Hermes skills directory. The clone is the current `main`: if
you want to pin what you install, check out a tag or commit, and read the files before
copying them.

```bash
tmp=$(mktemp -d)
git clone https://github.com/ciberjohn/Hermes-Skills.git "$tmp/hermes-skills"
mkdir -p ~/.hermes/skills/creative/two-act-docs/templates
cp "$tmp/hermes-skills/two-act-docs/SKILL.md" \
   "$tmp/hermes-skills/two-act-docs/README.md" \
   "$tmp/hermes-skills/two-act-docs/.gitignore" \
   ~/.hermes/skills/creative/two-act-docs/
cp "$tmp/hermes-skills/two-act-docs/templates/act1-connections.mmd" \
   "$tmp/hermes-skills/two-act-docs/templates/act2-components.mmd" \
   "$tmp/hermes-skills/two-act-docs/templates/site-notes-template.md" \
   ~/.hermes/skills/creative/two-act-docs/templates/
rm -rf "$tmp"        # the temporary clone can be deleted; the files are already in place
```

### Install with your agent instead

```text
"Install the two-act-docs skill from github.com/ciberjohn/Hermes-Skills. Clone the
repo, copy SKILL.md, README.md and .gitignore into
~/.hermes/skills/creative/two-act-docs/, then copy
templates/act1-connections.mmd, templates/act2-components.mmd and
templates/site-notes-template.md into ~/.hermes/skills/creative/two-act-docs/templates/.
Create the subdirectories if they do not exist. Then ask me these questions one at a
time and write my answers into references/site-notes.md, following the six headings in
templates/site-notes-template.md. That file stays local: it is not part of the repo.
1. Which wiki do you write in, and at what address?
2. Does it render Mermaid itself? If not, how is an image attached to a page and
   referenced from it?
3. Which pages does automation rebuild, where do the source and its runbook live, and
   how do you publish to a generated page?
4. Whose policy governs what may appear on a page, and where is that policy written
   down?
5. Where is a new page registered or linked?
6. Who approves a page you did not ask for, and how should the live page be read back
   afterwards?
Never ask me for a password, token or key: this skill needs none, and nothing like
that may go in site-notes.md. Then tell me the skill is ready and show me an example:
'document the <system> in two acts'."
```

## Files

| File | What it is |
|---|---|
| `SKILL.md` | The skill: the page order, the writing rules for each part, diagram rules, confidentiality and the pre-publish checklist |
| `README.md` | This file: prerequisites, installation, files and examples |
| `templates/act1-connections.mmd` | Mermaid starting point for the stakeholder picture: one question, trust-boundary subgraphs, colour by trust |
| `templates/act2-components.mmd` | Mermaid starting point for the engineer picture: accounts, ports, data stores |
| `templates/site-notes-template.md` | Blank private notes on your own wiki; save as `references/site-notes.md` and fill it in |
| `.gitignore` | Keeps rendered images and private notes out of a clone |

## Directory structure

```text
two-act-docs/
├── SKILL.md
├── README.md
├── .gitignore
└── templates/
    ├── act1-connections.mmd
    ├── act2-components.mmd
    └── site-notes-template.md
```

Your own copy gains two private files that this repo deliberately does not ship:

```text
~/.hermes/skills/creative/two-act-docs/references/
├── site-notes.md    # your wiki: where pages go, which are generated, who approves
└── lessons.md       # corrections from you or a reviewer: date, mistake, rule
```

## How to use

Ask in plain language:

```text
"Document the backup system in two acts"
"Rewrite this Confluence page so a non-technical director can read the overview"
"Draw me a diagram of how the booking flow is kept safe"
"Review this runbook against the two-act checklist"
```

The agent reads `references/site-notes.md` if it exists, checks the live system or the
repo for facts (never filling a gap with something plausible), then writes the page in
the order given in `SKILL.md`, under Page order.

## Output files

| Output | Where |
|---|---|
| The page, in Markdown | Your wiki, or a file you paste into it |
| `.mmd` source for each diagram | Beside the page or in your repo, so it can be changed later |
| Rendered PNG | Attached to the page as an image |
| `references/site-notes.md`, `references/lessons.md` | Local to your install, never committed |

## Customising

- **Your wiki's habits.** Fill in `references/site-notes.md` once. Whether Mermaid
  renders there, which pages automation rebuilds, who approves a page — the agent
  reads that before every page.
- **The picture style.** The templates set colours for three trust levels and a grey
  boundary box. Change the palette in the `classDef` and `style` lines and keep them
  consistent; never let colour be the only signal.
- **Your house style.** The Style section is British English, ISO dates and no
  filler. Swap it for yours, once, rather than correcting each page.
- **Filing.** This skill covers how a page is written, not where it is filed. Point
  the agent at your own register or procedure in site-notes.

## Contributing and licence

MIT. Issues and pull requests welcome at
[github.com/ciberjohn/Hermes-Skills](https://github.com/ciberjohn/Hermes-Skills).

The example system in both templates is invented. Nothing in this skill names a
real host or address; keep it that way if you send a change.
