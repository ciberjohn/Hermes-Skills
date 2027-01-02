# Hermes Skills

A growing collection of reusable Hermes Agent skills, built to be installed, extended, and adapted through natural language — no YAML, no config files, no manual directory wrangling.

**By [João Silva](https://github.com/ciberjohn)**

---

## Installation

Every skill in this repo is designed to be installed the way you would tell a colleague what to do: in natural language.

Each skill lives in its own folder with a README containing a **copy-paste install prompt**. Send that prompt to your Hermes agent and it handles the rest — cloning the repo, placing the files in `~/.hermes/skills/`, and asking you the configuration questions it needs.

Once installed, the skill is available as a slash command (`/medium-story`, `/short-videos`, `/excalidraw`, `/ai-projects`) — or you can invoke it naturally by describing what you want.

### Current Skills

| Skill | What it does | Pipeline | Slash command |
|-------|-------------|----------|---------------|
| [skill-writer](skill-writer/) | Meta-skill: creates new Hermes Agent skills from a description. Generates SKILL.md, README.md, .gitignore, templates, and runs peer review | 8 steps: intake → research → generate → create supporting → sanitize → review → commit | `/skill-writer [description]` |
| [medium-story](medium-story/) | Produces a full article package (markdown, illustration, video script, LinkedIn post, YouTube script) from a single topic prompt. Markdown is the deliverable; HTML is opt-in. Includes a mandatory anti-AI-slop writing pass (Step 6b), a mandatory AI-generated illustration with the recurring series character (Step 6c), and a mandatory step linking your own repositories (Step 6d) | 10 steps: sync → cross-ref → research → write → anti-slop pass → illustration → self-repo links → 4 parallel output agents → git | `/medium-story [topic]` |
| [ciberjohn-no-slop](ciberjohn-no-slop/) | General-purpose writing constraints that make output sound human, not AI-generated. Banned vocabulary, structural rules, punctuation discipline, accuracy rules, plus a verification script | Enforce → self-check → run `no_slop_check.py` → ship | `/ciberjohn-no-slop` |
| [short-videos](short-videos/) | Generates 90-second video scripts and standalone LinkedIn posts | 6 steps: sync → research → 3 parallel agents → git | `/short-videos [topic]` |
| [excalidraw](excalidraw/) | Creates Excalidraw diagrams as JSON files, saved to a GitHub repo | Python helpers → JSON generation → git push | `/excalidraw [description]` |
| [openrouter-image-gen](openrouter-image-gen/) | Generates images via the OpenRouter API — cheap models, no GPU. Walks the embedded-JSON response for the image, vision-verifies the result, and ships a recurring-character spec for consistent series art | Generate → verify → save PNG | `/openrouter-image-gen [prompt]` |
| [ai-projects](ai-projects/) | Syncs a Git repository of AI projects to a local directory | Clone → pull → status report | `/ai-projects [action]` |
| [3dprinter](3dprinter/) | Slices STL/3MF files headlessly with OrcaSlicer for a Flashforge AD5X and drives the printer's LAN API — material-station asks, SOP-tuned profiles, bed-temp verification, upload/print | Slice → verify temps → confirm channels → upload → print | `"print this STL"` |
| [openscad-cad](openscad-cad/) | DESIGN stage of 3D printing: turns a sketch, annotated photo, or spoken dimensions into a parametric OpenSCAD model and a verified binary STL, then hands off to 3dprinter for slicing | Sketch/dims → parametric .scad → render STL → verify (manifold, envelope, preview) → hand off to slice | `"design me a bracket 40x25x12"` |
| [t3mp3st-autonomous-security](t3mp3st-autonomous-security/) | Autonomous security ops — installs T3MP3ST for recon, scanning, CVE hunting, and kill-chain ops with an LLM-driven AI agent | Setup → verify → configure scope → autonomous hunting → fleet assessment | `/t3mp3st-autonomous-security [target]` |
| [social-poster](social-poster/) | Direct OAuth social media posting — no Docker, no database. Generate URLs, exchange PINs/codes, store tokens, and post via direct API calls | OAuth → token vault → post → schedule | `"post this to X"` |
| [uk-business-consultant](uk-business-consultant/) | UK business consultant — two-mode framework for side hustles (£500–£2k/mo) and full-time ventures (£3k–£8k/mo). Includes viability scorecard, financial modelling, UK tax/regs, low-cost marketing playbook | Understand → Scorecard → Model → Recommend → Deliver | `/uk-business-consultant [goal]` |
| [technical-trainer](technical-trainer/) | Full lifecycle technical course creation — AI and Linux courses in English (UK) and Portuguese (PT). Market research, fact-checked content, bilingual production, and B2B packaging via parallel sub-agents | 6 steps: Intake → Market Research → Curriculum Design → 4 parallel sub-agents (Fact Checker, Technical Writer, Translator, B2B Specialist) → Repository Assembly → Delivery | `"Create a course on [topic]"` |
| [transcribe](transcribe/) | Local speech-to-text: transcribe audio (Dropbox links, uploads, URLs) with CrisperWhisper and commit verbatim + intended transcripts to a private GitHub repo — one dated folder per audio | Fetch → transcribe (verbatim + intended) → dated folder → git commit + push | `"transcribe this Dropbox link"` |
| [gymcoach](gymcoach/) | Personal fitness coach for a beginner (sedentary, low flexibility, 50+). Coaches via Discord — analyses gym photos, builds progressive plans | photo analysis → phased plan → track | `"gymcoach"` |
| [puregym-peak-planner](puregym-peak-planner/) | Finds the genuinely quiet hours at your own PureGym. The member API has live attendance only, so it samples the headcount on a schedule, blends it with a published-pattern prior, and labels every slot measured/emerging/early/modelled. Ships an optional stdlib-only dashboard and a credential layer that reads the PIN from Proton Pass, HashiCorp Vault, 1Password, SOPS or a 0600 file | sample → blend → brief → (optional) dashboard | `"when's the gym quietest?"` |
| [joplin-brain](joplin-brain/) | Self-filing second brain on Joplin: capture anything into INBOX in under ten seconds, file it on a schedule with a deterministic classifier, and answer with grounded retrieval from your own notes | Capture → daily FILER (dry-run default) → grounded ASK → AGENT LOG | `"save this to my second brain"` |
| [data-brokers](data-brokers/) | Approval-gated data-broker removal letters: the assistant proposes batches through a local agent API, the owner approves on a dashboard (hash + 24 h expiry + daily cap), and replies are logged as outcomes without copying broker text. Ships the `dbr.py` client and the operating rules | status → propose → dashboard approval → send script → log replies | `"what do the data brokers hold?"` |
| [jev](jev/) | Typed, calibrated decisions from TypeSafe's Jev (System One) model — a choice, a score, or a yes/no probability instead of an LLM text call. For routing, classification, extraction, ranking, guardrails and gating | State + typed questions → `/v1/systemone` → typed answers → code branches | `"use the jev skill"` |
| [paperclip-creator](paperclip-creator/) | Deploys Paperclip — the open-source agent-company platform — into a container and wires a Hermes Agent profile in as a worker. Front-loads the traps that make a healthy self-hosted install look broken: a browser API that needs a secure context, an HTTPS cookie policy, organisation-prefixed routes, and adapter transport rules | Decide → deploy → HTTPS → bootstrap + lock registration → wire the Hermes gateway → verify | `"deploy paperclip"` |
| [proxmox-estate](proxmox-estate/) | One operational playbook for a Proxmox host: inventory LXC containers and QEMU VMs, place a workload by credential surface rather than free RAM, deploy and harden it, expose it over HTTPS on a private overlay, and prove a backup restores. Includes the VM story (`qm`) alongside LXC, and the failure modes that look like success — sizing from a ceiling, a build "failing" on a echoed log line, and a backup that decompresses but holds no data | Recon → security gate → placement → size → VM/LXC ops → rollback + backups → install + harden → HTTPS → verify | `"deploy this on my PVE estate"` |
| [transcript-driven-cutting](transcript-driven-cutting/) | **HyperFrames add-on.** Install HyperFrames, drive it with your own local Hermes agent and model, and you can edit video, build motion graphics, add voiceover, render and publish — everything HyperFrames allows. This skill adds the ear it lacks: transcribe the raw footage locally first, then cut on word-level timings instead of estimates. Locate a spoken phrase to the millisecond, turn a cut list into frame-snapped HyperFrames clip markup, and prove the render with silence detection. Ships `asr.py` — `transcribe`, `find`, `clips` | probe → extract 16 kHz mono → transcribe → find phrase → clips → render → verify | `"cut this to the good take"` |
| [two-act-docs](two-act-docs/) | Technical documentation in two parts, with Visio-style Mermaid diagrams. The overview gives senior non-technical stakeholders what a system does, how it connects and how it is kept safe, in about 400 words and one picture; the technical reference gives engineers exact components, commands with expected results, faults and the undo. Ships two Mermaid templates, a pre-publish checklist, and a site-notes template for a private notes file your agent keeps locally, so it learns your own wiki's quirks without publishing them | two readers → collect facts → overview → technical reference → render and look at the diagrams → review → publish | `"document the backup system in two acts"` |
| [phone-agent-front-door](phone-agent-front-door/) | Puts a Twilio voice menu in front of your own AI agent: cached answers on digits 1 and 2, a six-digit PIN before the agent on digit 4, and a trust boundary that holds because the write functions were never written. Ships a working FastAPI gateway, a pre-flight that writes nothing, the four-shape secrets ladder, and the four failures that cost a working day (number region, signing token, blank parameters, proxy URL) | prerequisites → number region → secrets ladder → HTTPS → menu-first gateway → verify without dialling → harden | `"put my agent behind a phone number"` |

### Alternative: Install via Skills Hub CLI (Advanced)

Hermes also has a built-in Skills Hub with CLI commands for power users:

```bash
# Add this repo as a permanent tap (external source)
hermes skills tap add ciberjohn/Hermes-Skills

# Install a specific skill from the tap
hermes skills install ciberjohn/Hermes-Skills/medium-story

# Or install directly from a URL
hermes skills install https://raw.githubusercontent.com/ciberjohn/Hermes-Skills/main/medium-story/SKILL.md

# List installed skills
hermes skills list

# Browse available skills from all sources
hermes skills browse

# Search across hub sources
hermes skills search pipeline
```

Taps add the entire repo as an external skill directory. Skills update automatically when you update the repo.

### Natural Language Auto-Discovery

You can also install a skill simply by telling your Hermes agent what you want:

> "I need to write a Medium article about why SSH key management still fails in 2026."

If the `medium-story` skill is installed, Hermes automatically matches your goal to the skill's description, loads the full instructions, and runs the pipeline. No slash command needed.

The same applies to every installed skill. The skill descriptions at the top of each `SKILL.md` file are what Hermes uses for discovery, so the more descriptive they are, the better the agent picks the right one.

---

## How Skills Work

Skills are an open standard (compatible with [agentskills.io](https://agentskills.io)). Each skill is a folder containing a `SKILL.md` file with metadata and instructions that tell your Hermes agent how to perform a specific task. Skills can also bundle scripts, reference materials, and templates.

Once a skill is in your `~/.hermes/skills/` directory, Hermes discovers it at startup and loads only the name and description — just enough to know when it might be relevant. When you give Hermes a task that matches a skill's description, it loads the full instructions and executes the pipeline.

**You never manage sessions, approve permission prompts, or restart stalled processes.** The agent handles everything.

---

## The Pattern

These skills follow the same architecture that runs my own fleet: a main agent that delegates work to specialised sub-agents, communicates through messaging gateways, and runs on a schedule through Hermes cron. You do not need that exact setup to use the skills. They work with any Hermes profile.

The key insight is that the skill system lets you package operational knowledge as something an agent can load and follow, the same way a human engineer reads a runbook. The more skills you build, the more your agent understands about your infrastructure, your workflows, and your preferences — all expressed in natural language, all stored as plain markdown files.

---

## Repository Structure

```
Hermes-Skills/
├── skill-writer/             # Meta-skill: creates new skills
├── medium-story/             # Medium article pipeline
├── ciberjohn-no-slop/        # Anti-AI-slop writing constraints + checker
├── short-videos/             # Short video pipeline
├── excalidraw/               # Diagram generation
├── openrouter-image-gen/     # Image generation via OpenRouter API
├── ai-projects/              # Repository sync
├── 3dprinter/                # Flashforge AD5X headless slicing + printing
├── openscad-cad/             # Parametric design: sketch/dims → OpenSCAD → STL
├── t3mp3st-autonomous-security/# Autonomous security ops
├── social-poster/            # Direct OAuth social media posting
├── technical-trainer/        # Course creation pipeline
├── transcribe/               # Local audio transcription pipeline
├── gymcoach/                 # Personal fitness coach skill
├── puregym-peak-planner/     # Gym quiet-hours sampler, advisor and dashboard
├── joplin-brain/             # Self-filing second brain on Joplin
├── data-brokers/             # Approval-gated data-broker removal letters (agent client + rules)
├── uk-business-consultant/   # UK business consultant skill
├── jev/                      # Typed decisions via TypeSafe's Jev (System One)
├── paperclip-creator/        # Self-hosted agent-company platform + Hermes gateway wiring
├── proxmox-estate/           # Proxmox LXC + VM estate: deploy, operate, back up, restore
├── transcript-driven-cutting/ # HyperFrames add-on: word-level transcript → cut list → clip markup → verified render
├── phone-agent-front-door/   # Twilio voice IVR in front of your own agent
├── two-act-docs/             # Wiki pages: overview + technical reference, with Mermaid diagrams
├── templates/                # Shared templates
│   └── persona-template.md   # Writing voice template
└── scripts/                  # Shared scripts
    └── md_to_html.py         # Markdown → HTML converter
```

---

## Future Skills

This is a living collection. Planned additions include security scanning pipelines, infrastructure health monitors, backup orchestrators, and notification dispatchers — all following the same pattern of natural-language configuration and agent-native execution.

---

## License

MIT — use freely, adapt as needed. Attribution appreciated but not required.
