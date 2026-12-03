# Notice

`code-optimiser` is an original skill. Its first outline came from the
`optimize` example skill in
[claude-code-ultimate-guide](https://github.com/FlorianBruniaux/claude-code-ultimate-guide)
by Florian Bruniaux
(`examples/skills/optimize/SKILL.md`). That outline lists the places to look
for slow code (nested loops, sync I/O, N+1 queries, bundle size) and a report
shape.

That repository is licensed under Creative Commons Attribution-ShareAlike 4.0
International (CC BY-SA 4.0). This plugin is MIT. To keep the two licences
apart, no text, table or code was copied from that file. Everything here was
written again from general engineering practice, with a different method (a
baseline, a scanner, a proof for each change, three ordered lenses), new
references, a security and caching scope, and new scripts. Credit is given
because the idea of a performance skill started there.

The security checklist uses the category names and order of the OWASP Top
10:2025 (<https://top10.owasp.org/2025/>). OWASP content is licensed under CC
BY-SA 4.0. Only the names are used. The checks, questions and fix patterns are
written for this skill. The LLM add-on points to the OWASP Top 10 for LLM
Applications (<https://genai.owasp.org/llm-top-10/>) and does not copy it.
