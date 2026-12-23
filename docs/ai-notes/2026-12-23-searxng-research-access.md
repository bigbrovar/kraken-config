# SearXNG: home-network access for scripts, Chinese engines (2026-12-23)

## What
`configs/media-apps/searxng/`:
- `search.formats: [html, json]`: scripts on the home network (the research assistant on flosspad) can read results as JSON. The web UI is unchanged.
- Engines turned on: `baidu`, `sogou`, `360search`, `bing` (all off in SearXNG's defaults), and `reddit` (was disabled here).
- A `limiter.toml` (new ConfigMap key, copied in by the init container next to `settings.yml`):
  - `trusted_proxies` adds `10.42.0.0/16` (the pod network, where Traefik runs). Traefik keeps the real client IP
    (`externalTrafficPolicy: Local` on its LoadBalancer) and sends it in `X-Forwarded-For`, so the limiter now judges the
    real client instead of Traefik's pod IP.
  - `pass_ip = ['172.42.0.0/23']`: the home LAN skips the rate limit and the browser checks.
- Reloader annotation on the Deployment so settings changes restart the pod.

## Why
The owner asked for the assistant to be able to use the instance for research without getting around the limiter.
With `limiter: true` and only the HTML format, any script got `429 Too Many Requests`. The limiter stays on: it protects
the instance's IP from being blocked by the upstream engines when something hammers it. Only the home LAN is exempt,
and the Traefik `rate-limit-10rps` middleware still applies to everyone.

## Check after sync
    kubectl -n media rollout status deploy/searxng
    curl -s 'https://search.homelab.org.ng/search?q=test&format=json' | head -c 200       # from flosspad: JSON, not 429
