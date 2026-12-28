#!/bin/sh
# Saves the results. The price cache is ignored by git, so no price file can slip in.
set -e
git config user.name "micro-profit-lab"
git config user.email "lab@localhost"
git add results
git diff --cached --quiet && exit 0
git commit -q -m "$1 [skip ci]"
for i in 1 2 3; do git pull -q --rebase origin main && git push -q origin HEAD:main && exit 0; sleep 5; done
exit 1
