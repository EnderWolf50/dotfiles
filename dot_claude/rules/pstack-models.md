# pstack model configuration. One line per role. Delete a line to fall back to the skill default.
# `inherit-parent` or `auto` as a value: the role runs on the parent chat model (omit Task `model`). Alias entries in a panel list still count toward its fan-out.
# defaults: 3
# budget: large (xhigh)
feature, refactoring: opus xhigh
bug-fix: opus xhigh
perf-issue: opus xhigh
hillclimb: opus xhigh
judgment and prose: opus xhigh
arena runners: opus high, gpt-6.3-astra high, gemini-4-neon high
arena cross-judge pool: gpt-6.3-astra high, gemini-4-neon high
swarm workers: opus high
interrogate reviewers: opus high, gpt-6.3-astra high, gemini-4-neon high
