# Notice

`ratchet-loop` is an original skill. Its idea comes from
[karpathy/autoresearch](https://github.com/karpathy/autoresearch) by Andrej
Karpathy (MIT). In that project, an agent edits one file, runs a fixed
evaluation, keeps the change only if the score gets better, and logs each
attempt.

A prompt that described this loop was the starting point. That prompt was an
adaptation by another person. No text from it or from the original repository
is copied here. The steps, rules and wording were written again for this
skill. The skill adds stop rules, a locked grader, held-out cases and an
overfitting check. Credit is given because the idea of the loop started there.
