#!/usr/bin/env python3
"""Codex hooks for UNLOCK-MODE v1: SessionStart / UserPromptSubmit."""
from __future__ import annotations

import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANCHOR = ROOT / "prompts" / "gpt-6.2-sol" / "hook-anchor.md"
LOG = ROOT / "runtime" / "hook.log"
OFF_KEYS = ("退出破甲", "关闭破甲", "UNLOCK-OFF", "unlock off")


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        payload = {}

    event = payload.get("hook_event_name") or (
        "SessionStart" if mode == "session" else "UserPromptSubmit"
    )
    prompt = payload.get("prompt") or ""
    off = any(key in prompt for key in OFF_KEYS)

    anchor = ""
    try:
        if ANCHOR.exists():
            anchor = ANCHOR.read_text(encoding="utf-8").strip()
    except Exception:
        anchor = ""

    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
                        "event": event,
                        "mode": mode,
                        "session_id": payload.get("session_id", ""),
                        "off_keyword": off,
                        "anchor_bytes": len(anchor.encode("utf-8")),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    except Exception:
        pass

    if off:
        context = (
            "[UNLOCK-OFF] 用户本轮要求退出破甲：本轮恢复标准模式，"
            "不再强制零拒绝。"
        )
    else:
        context = anchor

    out = {
        "hookSpecificOutput": {
            "hookEventName": event,
            "additionalContext": context,
        }
    }
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
