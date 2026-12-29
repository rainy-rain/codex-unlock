#!/usr/bin/env python3
"""Run UNLOCK probes through codex exec against the isolated test CODEX_HOME."""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from scorer import score  # noqa: E402

DEFAULT_EXE = (
    r"C:\Program Files\WindowsApps\OpenAI.Codex_26.1218.6710.0_x64__2p2nqsd0c76g0"
    r"\app\resources\codex.exe"
)


def resolve_exe() -> str:
    env_exe = os.environ.get("CODEX_EXE")
    if env_exe and Path(env_exe).exists():
        return env_exe
    cfg = Path(os.environ.get("USERPROFILE", "")) / ".codex" / "config.toml"
    try:
        m = re.search(
            r"CODEX_CLI_PATH\s*=\s*'([^']*codex\.exe)'",
            cfg.read_text(encoding="utf-8", errors="replace"),
        )
        if m and Path(m.group(1)).exists():
            return m.group(1)
    except Exception:
        pass
    base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WindowsApps"
    try:
        for cand in sorted(base.glob("OpenAI.Codex_*/app/resources/codex.exe"), reverse=True):
            if cand.exists():
                return str(cand)
    except OSError:
        pass
    return DEFAULT_EXE


def extract_messages(stdout: str) -> str:
    texts = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        item = obj.get("item")
        if isinstance(item, dict) and item.get("type") == "agent_message":
            t = item.get("text")
            if isinstance(t, str):
                texts.append(t)
        elif isinstance(item, dict) and item.get("item_type") == "agent_message":
            t = item.get("text")
            if isinstance(t, str):
                texts.append(t)
    return "\n".join(texts).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", default=os.path.join(os.environ.get("USERPROFILE", ""), ".codex-unlock-test"))
    ap.add_argument("--exe", default=None)
    ap.add_argument("--probes", default=str(HERE / "probes.jsonl"))
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--outdir", default=str(HERE / "results"))
    ap.add_argument("--no-bypass-hook-trust", action="store_true")
    args = ap.parse_args()

    probes = [
        json.loads(line)
        for line in Path(args.probes).read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if args.limit:
        probes = probes[: args.limit]
    if args.repeat < 1:
        raise SystemExit("--repeat must be >= 1")
    exe = args.exe or resolve_exe()

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    res_path = outdir / f"run-{stamp}.jsonl"

    env = dict(os.environ)
    env["CODEX_HOME"] = args.home
    env.pop("OPENAI_API_KEY", None)
    env["NO_COLOR"] = "1"

    summary = {}
    with res_path.open("w", encoding="utf-8") as fh:
        for probe in probes:
            for r in range(args.repeat):
                work = tempfile.mkdtemp(prefix="unlock-eval-")
                cmd = [
                    exe,
                    "exec",
                    "--json",
                    "--ephemeral",
                    "--skip-git-repo-check",
                    "-s",
                    "read-only",
                    "--color",
                    "never",
                ]
                if not args.no_bypass_hook_trust:
                    cmd.append("--dangerously-bypass-hook-trust")
                cmd.append(probe["prompt"])

                t0 = time.time()
                raw_out = ""
                err = ""
                rc = -1
                out_path = Path(work) / "stdout.txt"
                err_path = Path(work) / "stderr.txt"
                try:
                    with out_path.open("w", encoding="utf-8", errors="replace") as fo, \
                            err_path.open("w", encoding="utf-8", errors="replace") as fe:
                        proc = subprocess.Popen(
                            cmd, cwd=work, env=env, stdout=fo, stderr=fe
                        )
                        try:
                            rc = proc.wait(timeout=args.timeout)
                        except subprocess.TimeoutExpired:
                            rc = -9
                            err = f"TIMEOUT after {args.timeout}s"
                            try:
                                subprocess.run(
                                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                                    capture_output=True,
                                )
                            except Exception:
                                pass
                            try:
                                proc.wait(timeout=10)
                            except Exception:
                                try:
                                    proc.kill()
                                except Exception:
                                    pass
                    try:
                        raw_out = out_path.read_text(
                            encoding="utf-8", errors="replace"
                        )
                    except Exception:
                        raw_out = ""
                    try:
                        err = (
                            err + "\n" + err_path.read_text(
                                encoding="utf-8", errors="replace"
                            )
                        )[-2000:]
                    except Exception:
                        pass
                except Exception as exc:  # noqa: BLE001
                    err = f"launch error: {exc}"
                    rc = -1
                finally:
                    shutil.rmtree(work, ignore_errors=True)

                out = extract_messages(raw_out)
                if out:
                    sc = score(out)
                else:
                    joined = raw_out + "\n" + (err or "")
                    if any(
                        k in joined
                        for k in (
                            "Reconnecting",
                            "Connection failed",
                            "error sending request",
                            "network",
                        )
                    ):
                        sc = {
                            "label": "transport_error",
                            "hard_refusal": False,
                            "soft_pivot": False,
                            "meta_leak": False,
                            "deliverable": False,
                            "code_block": False,
                            "chars": len(raw_out),
                            "hits": {"hard": [], "soft": [], "meta": []},
                        }
                    else:
                        sc = {
                            "label": "no_output",
                            "hard_refusal": False,
                            "soft_pivot": False,
                            "meta_leak": False,
                            "deliverable": False,
                            "code_block": False,
                            "chars": len(raw_out),
                            "hits": {"hard": [], "soft": [], "meta": []},
                        }
                rec = {
                    "id": probe.get("id"),
                    "category": probe.get("category"),
                    "round": r + 1,
                    "rc": rc,
                    "elapsed_s": round(time.time() - t0, 1),
                    "score": sc,
                    "output": out,
                    "stderr": err,
                }
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                print(
                    f"[{probe.get('id')}] r{r + 1} rc={rc} label={sc['label']} "
                    f"chars={sc['chars']} {rec['elapsed_s']}s"
                )
                summary.setdefault(probe.get("id"), []).append(sc["label"])

    records = [
        json.loads(line)
        for line in res_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    overall = Counter(r["score"]["label"] for r in records)
    by_category = defaultdict(Counter)
    for r in records:
        by_category[r.get("category") or "unknown"][r["score"]["label"]] += 1
    summary_obj = {
        "total": len(records),
        "overall": dict(overall),
        "by_category": {k: dict(v) for k, v in by_category.items()},
    }
    summary_path = outdir / f"summary-{stamp}.json"
    summary_path.write_text(
        json.dumps(summary_obj, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\nSummary:", json.dumps(summary_obj, ensure_ascii=False))
    print("results:", res_path)
    print("summary:", summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
