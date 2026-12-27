---
name: two-act-docs
description: "Write a page for directors + engineers: Confluence, diagram"
license: MIT
metadata:
  version: "1.3.0"
  author: "João Silva"
  tags: "documentation, technical-writing, confluence, mermaid, diagrams, runbook"
  platforms: "linux"
  related_skills: "skill-publishing, excalidraw"
---

# Two-act documentation

Technical documentation with an overview first and a technical reference after it, with
Visio-style Mermaid diagrams. This is progressive disclosure: the simple version comes
first, and the detail follows for those who need it.

"Two acts" is only this skill's name for that split. Never write "Act 1" or "Act 2" on
a page: use the headings under Page order.

## When to Use

- Writing, rewriting or reviewing a Confluence or wiki page about a system
- A runbook, architecture page, handover note or change record
- Drawing a Mermaid diagram: what connects to what, what happens in what order, which
  states it can be in
- Someone asks for a diagram of how a system connects, or how it is kept safe
- An existing page is all engineering detail and a non-technical reader cannot use it

## The two readers

You are a senior technical writer. One page serves two readers, in this order:

- **The overview is for the stakeholder.** Senior, busy, not technical. Reads for two minutes and
  must leave able to explain the system to someone else and say why it is safe.
- **The technical reference is for the engineer.** May be reading during a fault. Needs exact names,
  commands, expected results and the way back.

Both parts describe the same system and use the same names for the same things.
If they disagree, the page is wrong.

This skill covers how a page is written, not where it is filed. Filing follows the
owner's existing wiki, register or change-record procedure.

## Before writing

1. **Collect facts and their sources.** Use the live system, the repo or an existing
   page. Never fill a gap with something plausible: write "Not documented" or
   "Not tested" and list it under open points. Keep the condition
   with the fact: say what a check tested, and when.
2. **Show what you checked.** Make a table with one row for every page or repo your
   search returned: *opened* or *not checked*. Open the page for each machine involved
   first. Before writing "not documented", search the opened pages for that exact word,
   and name what you did not check. Show this table to the owner with your plan or draft.
3. **Find the right page.** Search first. Update an existing page rather than making
   a second one about the same thing.
4. **Check whether automation owns the page.** A generated page is overwritten on the
   next run, so change its source, or write a child page that links to it.
5. **Ask before writing to the page.** Draft locally until the owner agrees. Do not
   write to a shared or live wiki before that, even to create a new page. Skip the ask
   only when the owner has already asked for that page to be published.
6. **Write the one-sentence answer** to "what is this and why do we have it?".
   If you cannot, you do not understand it well enough to start.
7. **Read `references/site-notes.md` if it exists.** It holds private facts about this
   reader's own wiki, such as where pages go and which are generated. It is a local,
   unpublished file; if your owner has none and you write for the same wiki often,
   create one from `templates/site-notes-template.md` and keep it private.

## Page order

1. **Summary box:** what it is, current state, owner (a role or team), and when it was
   **last checked against the live system**, with the date and what was checked. Four
   lines at most.
2. **Overview: how it works and why it is safe**
   - What it does for us (2 or 3 sentences)
   - Picture 1: how the parts connect
   - The journey: 3 to 6 numbered steps following one real event through the picture
   - How it is kept safe: a table of *What could go wrong* / *What protects us* /
     *What is left*
   - What it depends on, and what people notice if it stops
   - Budget: about 400 words and one picture. If the overview needs more, the page
     is really two pages.
3. **Technical reference**
   - Picture 2: components, ports, accounts and trust boundaries
   - Component table: name, where it runs, runs as, listens on, config, logs
   - Routine tasks: goal, command, **expected result**
   - Changing it, and **undoing** the change
   - Faults: symptom, likely cause, check, fix
   - Where the credentials are (names and locations only)
4. **Open points:** what is untested, unknown or a known weakness, and what would
   close each one. Never drop this section to make a page look finished.

Skip a heading that has nothing to say. A small change needs a small page.

## Writing the overview

- Title the page after the system and what it does, not after a ticket, a date or
  "Notes".
- Start with the outcome, then the mechanism.
- No commands, paths, port numbers, unit names or commit ids. Those belong in the
  technical reference.
- Explain a technical term the first time, in the same sentence, or leave it out.
- Name people by role or team ("the on-call engineer"), not by personal name, unless
  the owner's policy says otherwise.
- One analogy per page at most, and only where it is accurate.
- **Be honest about security.** Say what the protection stops and what risk remains.
  Never write "fully secure", "military grade", "bulletproof" or "cannot be hacked".
- Test: could the reader answer "what happens if this breaks tonight?"

| Weak | Better |
|---|---|
| The booking site runs as a non-root systemd unit with ProtectSystem=strict. | The public website has its own limited account. If someone broke into it, they could not reach the passwords or change the records. |
| Robust CI/CD ensures seamless deployments. | Every change is tested automatically. If a new version is unhealthy, the previous one is put back. |

## Writing the technical reference

- One fact per line, exact, in `code style`. Commands must be ready to paste.
- State where each command runs and with which account.
- Give the expected result. A command without one cannot be checked.
- Every change procedure has an undo beside it.
- Put a warning **before** the step it applies to.
- Separate "tested" from "expected to work"; if you ran a command while writing,
  say so and give the date.
- Give the result that means it works. Call any other result unexplained; do not name
  a cause you have not confirmed.

## Style

- British English, short sentences, active voice, dates as 2026-12-26, times with zone.
- Tables for facts to look up, numbered lists for steps, prose for reasons.
- No filler: remove "simply", "just", "seamless", "leverage", "it is important to note".
- Headings that say something: "Undo a deploy", not "Miscellaneous".

## Diagrams

Draw a diagram when connections matter. **One diagram answers one question**; put
that question in the caption. If it needs more than about 12 boxes, split it.

| Question | Mermaid type |
|---|---|
| What connects to what? | `flowchart LR` |
| What happens, in what order? | `sequenceDiagram` |
| Which states can it be in? | `stateDiagram-v2` |

Make it read like a good Visio drawing:

- Main flow left to right, outside systems first and data last. If the picture comes
  out wider than about 3 times its height, use `flowchart TB`: the text will be too
  small on the page.
- **Overview picture:** one `subgraph` per trust boundary (Internet, private network, server),
  named for the boundary, because it is what a security reader looks for.
- **Technical picture:** the same boundaries, and inside the server boundary one `subgraph` per
  runtime account, named `Runs as <account>`.
- An arrow must end on the box it really reaches, not on the group around it: if the
  gateway can reach only the website, draw the arrow to the website.
- A boundary box is a security claim. Never move a box across it to tidy the layout:
  redraw or split the picture.
- Shape means type: `([person])`, `[service]`, `[(stored data)]`, `{decision}`.
- Colour means trust, never decoration, and never the only signal.
- Label every arrow with a verb: "shows pages to", not "HTTP".
- Solid arrow for normal flow, dotted for control or occasional use.
- Overview pictures use plain names: no ports, accounts or addresses. Technical ones add
  ports and accounts.
- Quote labels that contain brackets, slashes or colons: `A["text (more)"]`.

Start from `templates/act1-connections.mmd` and `templates/act2-components.mmd`. They
show an invented room booking system: replace every name.

### Putting a diagram on the page

Many Confluence sites have **no Mermaid macro**, and there a Mermaid block shows as
plain code. Unless you have seen Mermaid work on this site, publish an image. Only
after the owner has agreed to the page (see Before writing).

1. Keep the `.mmd` source, so the picture can be changed later.
2. Render it: `npx -y @mermaid-js/mermaid-cli@12.2.0 -i in.mmd -o out.png -b white -s 2`
   That version was tested on Linux on 2026-12-26; the first run downloads a headless
   browser, so it is slow and needs a network. If you change the version, do it
   deliberately and say which one you used. If the browser will not start, **do not
   disable its sandbox**: render as a normal user, or on another machine. If no image
   can be made, say so.
3. **Open the rendered PNG and look at it.** Check for cut-off text, crossed lines,
   arrows that loop outside the picture and labels too small to read at page width. A
   tangled arrow usually means the diagram answers two questions: split it. Fix and
   render again. If you cannot view images, say so in the reply and do not claim the
   image was checked.
4. Attach the PNG to the page and insert it as an image. Keep the `.mmd` source with it.
5. Write alt text that states the message, and a caption with the question answered.

## Confidentiality

This applies to **pictures, alt text and screenshots too**. Follow the owner's own policy
where there is one.
Never publish passwords, tokens, keys, IP addresses, network ranges, personal
emails, home locations or client names. Give the name and location of a credential,
never its value. If unsure, leave it out and say so.
A screenshot can leak all of that on its own: crop the browser chrome, the URL bar,
page titles, breadcrumbs, avatars and notification pop-ups before you attach it.

## Review before publishing

Read the page twice, once as each reader.

- [ ] Can the overview be read alone, with no unexplained term?
- [ ] Is the overview within about 400 words and one picture, with no commands or
      hostnames in it?
- [ ] Does it say what is protected **and** what risk is left?
- [ ] Does every name match between the two parts, tables and diagrams?
- [ ] Is every fact sourced, and everything untested marked?
- [ ] Does every "not documented" or "protected by" claim match the table of what was
      opened, and does "protected" name any part that is public or has no login?
- [ ] Does every command have an expected result, and every change an undo?
- [ ] Has each rendered image been looked at, and its alt text written?
- [ ] Any secret, address, name or personal detail, including in images and
      screenshots?
- [ ] Does each open point say what would close it?
- [ ] Will automation overwrite this page?
- [ ] If this page records a change, is it updated as part of finishing that change, not
      left for later?

Then ask the owner before publishing, unless they already asked for that page to be
published. After publishing, read the live page back and re-check it against the
Confidentiality list: names, addresses, images. Old versions of a page keep whatever
was removed, so a corrected page is not a corrected history.

## Lessons learned

When the owner or a reviewer corrects you, add a line to `references/lessons.md` (create
it if needed): date, mistake, rule. Read that file before each new page. Keep it under 20
lines, merge similar ones, and never record secrets or client details there. It is a
private file: never publish it.
