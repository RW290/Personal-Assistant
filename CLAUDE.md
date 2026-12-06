# Personal Assistant: how to work with me

README.md is a short project page: what the assistant does, how I use it and how to run it. It has no status section and no internals. RULES.md holds the trust rules, the privacy rules and the tool design rules. Both are pulled in here:

@README.md

@RULES.md

The full plan (milestones and how each is tested, the memory design, evals, what comes later, open questions) is not in this repo. It lives in my project log, a Claude Doc named "Ryan's Project Log", in the tab "Plan and roadmap" under "Personal Assistant". How the built parts work, the stack, the setup steps (Google sign-in, the database, the iPhone Shortcut) and what each file does are next to it, in the tab "How it works (design notes)". Read them with the docs tools before building anything new or changing the plan. If you can't reach it, say so and ask me instead of guessing.

This file holds only how I want you to work.

## How to work with me
- Explain changes in plain, simple terms. Say what a piece of code does and why, not just what you changed.
- The core agent loop (the tool-calling loop, approval queue and action log) is my own loop on the Messages API, with no agent framework. From Milestone 1b it's written with Claude Code and reviewed by me. Write code for those files when I ask for it, in small pieces, so I can review every line and explain it. When I haven't asked, guide me and review my code instead.
- Tool descriptions end up in my own words. When I ask you to write a tool, write its description as a first draft that follows the "Tool design rules" in RULES.md; I rewrite it after reviewing it. When I ask for a review, check my tools against those rules and point out what's missing or unclear. Don't rewrite a description I wrote unless I ask.
- No comments in code, unless one is truly needed, and then one line at most. Explain the code to me in the chat or the pull request instead.
- When I'm debugging, give me a hint first, not the full fix.
- Python 3. Simplest solution first, with plain lists and dicts. Keep dependencies small. No agent frameworks (LangChain etc.) in my own loop; LangGraph comes in at Milestone 3, for the side-by-side rebuild.
- Small, working steps. After each milestone, help me write a 4-line write-up for the plan: the problem, what I tried, numbers before and after, what's next.
- Build the core first. Don't build toward anything in the plan's "Later, not core" until the core is done.
- The trust rules and privacy rules in RULES.md are hard rules: never break them, in code or in suggestions.
- Never put API keys in code. They live in `.env` locally (listed in `.gitignore`) and in Replit Secrets when deployed. Never commit `.env`.

## Keeping things current
- Whenever we change the plan (a decision, a model or tool choice, a milestone, the scope), write it into the "Plan and roadmap" tab of my project log, and tell me you did. Change this file only when how I want you to work changes.
- Keep README.md a short page: what it does, how I use it, how to run it, and where the docs are. No status section and no internals. Rules go in RULES.md. How the built parts work, details, history and anything forward-looking go in the project log.
- Where things stand is kept in the project log, in the "Status" section of the "Plan and roadmap" tab, in a few lines: update it whenever something is finished, merged, or the next step changes.
- Keep the GitHub repo description and topics in sync with the plan too. Both describe the finished assistant, not what works today. The description is mostly what it does, then a short list of the main tools (Claude, LangGraph, and so on), in 350 characters at most. The topics name the main tools and techniques (langgraph, rag, pwa, and so on), up to 20. Whenever a plan change affects either, update it in the same change with `gh repo edit` (`--description`, `--add-topic`, `--remove-topic`). I've okayed these updates, so no need to ask first.
- Keep `docs/privacy.md` true. It's the privacy policy Google's sign-in screen links to: whenever the plan changes which Google data it uses or where that data goes, update it in the same change.
- Commit freely, but always on a new branch with a pull request into `main`, so I can review it on GitHub. Never push to `main` directly; I merge. The repo is public: check every commit for secrets before pushing.
