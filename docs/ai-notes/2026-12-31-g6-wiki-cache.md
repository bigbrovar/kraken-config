# G6 wiki: browsers ask for changed files (2026-12-31)

**What:** Caddy in `configs/car/g6-wiki/site.yaml` sends `Cache-Control: no-cache` for everything outside `/_astro/`. `caddyfile-version` goes from 1 to 2, which restarts the pod `g6-site`; the wiki is away for a short time while it restarts.

**Why:** Caddy sent no `Cache-Control`, so browsers guessed how long to keep a file. After the new front page went live on 31 December, a browser with the old `home.js` ran it on the new page: the car map and the Ask button failed.

**How it works:** `no-cache` does not forbid keeping a file. The browser asks each time and gets a 304 without content when nothing changed. Files in `/_astro/` carry a hash in their name, so they need no rule.

**Undo:** revert the pull request.
