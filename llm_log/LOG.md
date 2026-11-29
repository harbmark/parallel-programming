# LLM interaction log

Format per entry: date/time, team member, tool and model, prompt, response, files touched.

## Session register
| Member | Tool | Model | Where the full transcript is kept |
|---|---|---|---|
| Mark | Claude (chat, claude.ai) | Claude Sonnet 5.5 | llm_log_full.zip, sent to the instructor (see "Full transcripts") |

## Entry: Part 2 (MPI 1D strips) - verification, tests, README, report material

- Date: 2026-11-20 to 2026-11-21 (Asia/Beirut)
- Team member: Mark
- Tool and model: Claude (claude.ai chat), Claude Sonnet 5.5
- Purpose: audit of Matheos's strips solver, correctness and cross-VM test scripts,
  README Part 2 section, deadlock paragraph, strip decomposition figure, repo layout
- Full prompts and responses: in llm_log_full.zip (sent to the instructor)
- Files created or modified with Claude's help (whole files):
  part2/scripts/run_correctness.sh, part2/scripts/run_crossvm.sh, README.md,
  docs/report/deadlock.md, docs/report/strip_decomposition.svg, docs/hosts,
  .gitignore, AGENTS.md, CLAUDE.md, Makefile (debug target added)
- Verified by the team: pass=82 fail=0 (one VM), pass=27 fail=0 (three VMs), identical
  binary SHA-256 on all three VMs

## Full transcripts
The complete AI conversations of all three members (Mark, Matheos, Maroun) contain
credentials and unrelated personal chats, so they are not in the public repository.
They were sent to the instructor directly as a zip file (llm_log_full.zip) on Teams.
