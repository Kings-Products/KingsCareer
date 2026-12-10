"""One Notion API call through the `ntn` CLI, with a timeout, a pause between calls and retries on rate limits
and server errors — inside Notion's limit of about 3 requests per second."""
import json, subprocess, time

PAUSE = 0.4


def api(path, method="GET", body=None):
    for attempt in range(5):
        cmd = ["perl", "-e", "alarm 120; exec @ARGV", "ntn", "api", path]
        if method != "GET":
            # An empty body makes ntn skip the call without an error: a DELETE goes with none.
            cmd += ["-X", method] + (["-d", "@-"] if body is not None else [])
        run = subprocess.run(cmd, input=json.dumps(body) if body is not None else None,
                             stdin=None if body is not None else subprocess.DEVNULL, capture_output=True, text=True)
        time.sleep(PAUSE)
        try:
            data = json.loads(run.stdout or "{}")
        except json.JSONDecodeError:
            data = {"object": "error", "message": (run.stdout + run.stderr)[:300]}
        if data.get("object") != "error":
            return data
        if data.get("status") in (429, 500, 502, 503, 504) or "rate" in str(data.get("message", "")).lower():
            time.sleep(2 ** attempt)
            continue
        raise RuntimeError(f"{method} {path}: {data.get('message')}")
    raise RuntimeError(f"{method} {path}: gave up after retries")
