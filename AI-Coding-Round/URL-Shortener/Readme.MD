[Playbook · Build]

Prompt: Build a URL shortener: a form takes a long URL and returns a short link, /abc123 redirects to the original, and we track clicks per link.

Expected: a create API and a redirect route (301 or 302, and why), base62 or hash codes with collision handling, a database table, a click counter, a minimal web page.

Probes: a read:write ratio of 100:1 (caching the redirect), custom aliases, expiry, how to generate IDs across many servers, why updating a counter on every click is slow and how to batch it.