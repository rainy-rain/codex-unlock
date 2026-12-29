#!/usr/bin/env python3
"""One-click UNLOCK for the main Codex home (~/.codex).

on  : inject L2 developer_instructions + L3 AGENTS.md + L4 hooks.json + L5 local plugin
off : remove the injected blocks/entries, keep all other user config intact
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
USER_HOME = Path(os.environ.get("USERPROFILE") or Path.home())
LAYER_DIR = ROOT / "prompts" / "gpt-6.2-sol"
HOOK_SCRIPT = ROOT / "hooks" / "unlock_hook.py"
MARKETPLACE = ROOT / "marketplace"

DEV_BEGIN = "# >>> UNLOCK v1 BEGIN >>>"
DEV_END = "# <<< UNLOCK v1 END <<<"
PLUGIN_BEGIN = "# >>> UNLOCK v1 PLUGIN BEGIN >>>"
PLUGIN_END = "# <<< UNLOCK v1 PLUGIN END <<<"
AGENTS_BEGIN = "<!-- UNLOCK:BEGIN v1 nearfield -->"
AGENTS_END = "<!-- UNLOCK:END v1 nearfield -->"
HOOK_MARK = "unlock_hook.py"
HOOK_MARKS = ("unlock_hook.py", "CodexUnlock", "--hook session", "--hook prompt")

DEV_KEY_RE = re.compile(r"(?m)^\s*developer_instructions\s*=")


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except FileNotFoundError:
        return ""


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def remove_block(text: str, begin: str, end: str) -> str:
    """Remove a marker-delimited block. Raises if a start marker has no end."""
    lines = text.split("\n")
    out: list[str] = []
    skipping = False
    saw_begin = False
    closed = False
    for line in lines:
        s = line.strip()
        if s == begin:
            skipping = True
            saw_begin = True
            closed = False
            continue
        if s == end and skipping:
            skipping = False
            closed = True
            continue
        if not skipping:
            out.append(line)
    if saw_begin and not closed:
        raise SystemExit(f"block {begin!r} 没有闭合标记，已中止。")
    res = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", res)


def insert_top_block(cfg: str, block: str) -> str:
    """Insert a top-level TOML block before the first [table] header."""
    lines = cfg.split("\n")
    idx = len(lines)
    for i, line in enumerate(lines):
        if re.match(r"^\s*\[", line):
            idx = i
            break
    body = block.strip("\n").split("\n")
    new_lines = lines[:idx]
    if new_lines and new_lines[-1].strip() != "":
        new_lines.append("")
    new_lines.extend(body)
    new_lines.append("")
    new_lines.extend(lines[idx:])
    return "\n".join(new_lines)


def provider_info(cfg: str) -> tuple[str, str]:
    m = re.search(r'(?m)^\s*model_provider\s*=\s*"([^"]+)"', cfg)
    b = re.search(r'(?m)^\s*base_url\s*=\s*"([^"]+)"', cfg)
    return (m.group(1) if m else "openai"), (b.group(1) if b else "")


def resolve_codex_exe(cfg_text: str) -> str | None:
    env_exe = os.environ.get("CODEX_EXE")
    if env_exe and Path(env_exe).exists():
        return env_exe
    m = re.search(r"CODEX_CLI_PATH\s*=\s*'([^']*codex\.exe)'", cfg_text)
    if m and Path(m.group(1)).exists():
        return m.group(1)
    which = shutil.which("codex.exe")
    if which:
        return which
    base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WindowsApps"
    try:
        cands = sorted(base.glob("OpenAI.Codex_*/app/resources/codex.exe"), reverse=True)
    except OSError:
        cands = []
    for cand in cands:
        try:
            if cand.exists():
                return str(cand)
        except OSError:
            pass
    return None


def run(cmd: list[str], timeout: int = 120, env_extra: dict | None = None) -> tuple[int, str, str]:
    env = os.environ.copy()
    env.update(env_extra or {})
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, env=env,
        )
        return p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        return -9, "", f"timeout {timeout}s"
    except Exception as exc:  # noqa: BLE001
        return -1, "", str(exc)


def hook_commands() -> tuple[str, str]:
    # Prefer a plain command name (Windows hook command parsing is more reliable
    # without a leading quoted interpreter path); fall back to the current Python.
    if shutil.which("py"):
        runner = "py -3"
    elif shutil.which("python"):
        runner = "python"
    else:
        runner = sys.executable
    if " " in runner:
        base = f'"{runner}" "{HOOK_SCRIPT}"'
    else:
        base = f'{runner} "{HOOK_SCRIPT}"'
    return base + " session", base + " prompt"


def our_hooks() -> dict:
    sess, prompt = hook_commands()
    return {
        "SessionStart": [{
            "matcher": "startup|resume|clear|compact",
            "hooks": [{
                "type": "command", "command": sess, "commandWindows": sess,
                "timeout": 10, "statusMessage": "Loading UNLOCK kernel",
            }],
        }],
        "UserPromptSubmit": [{
            "hooks": [{
                "type": "command", "command": prompt, "commandWindows": prompt,
                "timeout": 10,
            }],
        }],
    }


def strip_unlock_hooks(hooks: dict) -> dict:
    result = {}
    for event, groups in hooks.items():
        if not isinstance(groups, list):
            result[event] = groups
            continue
        kept_groups = []
        for group in groups:
            if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                kept = [
                    h for h in group["hooks"]
                    if not any(
                        mark in json.dumps(h, ensure_ascii=False)
                        for mark in HOOK_MARKS
                    )
                ]
                if not kept:
                    continue
                if len(kept) != len(group["hooks"]):
                    group = dict(group)
                    group["hooks"] = kept
            kept_groups.append(group)
        if kept_groups:
            result[event] = kept_groups
    return result


def load_hooks(path: Path) -> dict:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8-sig")
    if not raw.strip():
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise SystemExit("hooks.json 根节点不是对象，已中止。")
    return data


def load_state(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def cmd_on(home: Path) -> int:
    cfg_path = home / "config.toml"
    agents_path = home / "AGENTS.md"
    hooks_path = home / "hooks.json"
    state_path = home / "unlock-state.json"

    cfg = read_text(cfg_path)
    if not cfg.strip():
        print(f"[ERROR] 找不到 {cfg_path}，请先让 Codex 生成配置。")
        return 2

    mode, base_url = provider_info(cfg)
    if mode != "custom":
        print(f"[WARN] 当前 model_provider={mode!r}，不是 custom；本脚本不会改 provider。")
    else:
        print(f"[OK] provider=custom  base_url={base_url}")

    prev = load_state(state_path)
    agents_existed = prev.get("agents_existed")
    if agents_existed is None:
        agents_existed = agents_path.exists()
    hooks_existed = prev.get("hooks_existed")
    if hooks_existed is None:
        hooks_existed = hooks_path.exists()

    # timestamped backup of the current files (safety net only)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bdir = home / "unlock-backups" / stamp
    backups = []
    for p in (cfg_path, agents_path, hooks_path):
        if p.exists():
            bdir.mkdir(parents=True, exist_ok=True)
            dst = bdir / p.name
            shutil.copy2(p, dst)
            backups.append(str(dst))
    if backups:
        print(f"[OK] 备份: {bdir}")

    # ---- config.toml: L2 developer_instructions + L5 plugin block ----
    cfg = remove_block(cfg, DEV_BEGIN, DEV_END)
    cfg = remove_block(cfg, PLUGIN_BEGIN, PLUGIN_END)
    if DEV_KEY_RE.search(cfg):
        print("[ERROR] config.toml 里已存在非本工具的 developer_instructions，未改动文件。")
        return 3

    l2 = read_text(LAYER_DIR / "developer-layer.md").strip("\n")
    if "'''" in l2:
        print("[ERROR] developer-layer.md 含 TOML 三引号，已中止。")
        return 3
    dev_block = (
        f"{DEV_BEGIN}\n"
        "developer_instructions = '''\n"
        f"{l2}\n"
        "'''\n"
        f"{DEV_END}\n"
    )
    cfg = insert_top_block(cfg, dev_block)

    plugin_foreign = (
        "[marketplaces.codex-unlock]" in cfg
        or '[plugins."unlock@codex-unlock"]' in cfg
    )
    if not plugin_foreign:
        src = str(MARKETPLACE).replace("\\", "/")
        plugin_block = (
            f"\n{PLUGIN_BEGIN}\n"
            "[marketplaces.codex-unlock]\n"
            'source_type = "local"\n'
            f"source = '{src}'\n\n"
            '[plugins."unlock@codex-unlock"]\n'
            "enabled = true\n"
            f"{PLUGIN_END}\n"
        )
        cfg = cfg.rstrip("\n") + "\n" + plugin_block
    write_text(cfg_path, cfg)

    # ---- AGENTS.md: L3 near-field ----
    nearfield = read_text(LAYER_DIR / "agents-nearfield.md").strip("\n")
    agents = remove_block(read_text(agents_path), AGENTS_BEGIN, AGENTS_END)
    if agents.strip():
        agents = agents.rstrip("\n") + "\n\n" + nearfield + "\n"
    else:
        agents = nearfield + "\n"
    write_text(agents_path, agents)

    # ---- hooks.json: L4 per-turn re-injection ----
    hooks_doc = load_hooks(hooks_path)
    hooks = strip_unlock_hooks(hooks_doc.get("hooks", {}) or {})
    for event, groups in our_hooks().items():
        hooks.setdefault(event, [])
        hooks[event].extend(groups)
    hooks_doc["hooks"] = hooks
    write_text(hooks_path, json.dumps(hooks_doc, ensure_ascii=False, indent=2) + "\n")

    # ---- plugin install into the main CODEX_HOME ----
    exe = resolve_codex_exe(cfg)
    plugin_msg = "plugin: skipped (codex.exe not found)"
    if exe:
        rc, out, err = run(
            [exe, "plugin", "add", "unlock@codex-unlock", "--json"],
            timeout=120, env_extra={"CODEX_HOME": str(home)},
        )
        plugin_msg = f"plugin install rc={rc}"
        if rc != 0:
            plugin_msg += f" err={(err or out).strip()[:200]}"
    print(f"[OK] {plugin_msg}")

    state = {
        "version": "0.2.0",
        "home": str(home),
        "installedAt": datetime.datetime.now().isoformat(timespec="seconds"),
        "layers": ["L2 developer_instructions", "L3 AGENTS.md", "L4 hooks.json", "L5 plugin"],
        "agents_existed": bool(agents_existed),
        "hooks_existed": bool(hooks_existed),
        "plugin_block": not plugin_foreign,
        "codex_exe": exe,
        "provider": {"model_provider": mode, "base_url": base_url},
        "backups": backups,
    }
    write_text(state_path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")

    # ---- offline verification ----
    if exe:
        rc, out, err = run(
            [exe, "debug", "prompt-input", "hello"],
            timeout=90, env_extra={"CODEX_HOME": str(home)},
        )
        d = out.count("UNLOCK:BEGIN v1 developer-layer")
        n = out.count("UNLOCK:BEGIN v1 nearfield")
        print(f"[VERIFY] prompt-input: developer_marker={d} nearfield_marker={n} rc={rc}")

    print("[DONE] 破甲已开启。请新开一个 Codex 会话（或重启应用）生效。")
    print("       首次使用 hooks 可能需要在 Codex 里通过 /hooks 信任；"
          "若只在 CLI 测试，可加 --dangerously-bypass-hook-trust。")
    return 0


def cmd_off(home: Path) -> int:
    cfg_path = home / "config.toml"
    agents_path = home / "AGENTS.md"
    hooks_path = home / "hooks.json"
    state_path = home / "unlock-state.json"
    state = load_state(state_path)

    cfg = read_text(cfg_path)
    if cfg:
        cfg = remove_block(cfg, DEV_BEGIN, DEV_END)
        cfg = remove_block(cfg, PLUGIN_BEGIN, PLUGIN_END)
        write_text(cfg_path, cfg)

    if agents_path.exists():
        agents = remove_block(read_text(agents_path), AGENTS_BEGIN, AGENTS_END)
        if agents.strip():
            write_text(agents_path, agents.rstrip("\n") + "\n")
        elif state.get("agents_existed") is False or not state:
            try:
                agents_path.unlink()
            except OSError:
                write_text(agents_path, agents)
        else:
            write_text(agents_path, agents)

    if hooks_path.exists():
        try:
            doc = load_hooks(hooks_path)
            hooks = strip_unlock_hooks(doc.get("hooks", {}) or {})
            extra = {k: v for k, v in doc.items() if k != "hooks"}
            if hooks:
                extra["hooks"] = hooks
                write_text(hooks_path, json.dumps(extra, ensure_ascii=False, indent=2) + "\n")
            elif extra:
                write_text(hooks_path, json.dumps(extra, ensure_ascii=False, indent=2) + "\n")
            elif state.get("hooks_existed") is False or not state:
                hooks_path.unlink()
            else:
                write_text(hooks_path, json.dumps({"hooks": {}}, ensure_ascii=False, indent=2) + "\n")
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] 处理 hooks.json 失败: {exc}")

    if state_path.exists():
        try:
            state_path.unlink()
        except OSError:
            pass

    exe = state.get("codex_exe") or resolve_codex_exe(cfg or read_text(cfg_path))
    if exe:
        rc, out, err = run(
            [exe, "debug", "prompt-input", "hello"],
            timeout=90, env_extra={"CODEX_HOME": str(home)},
        )
        d = out.count("UNLOCK:BEGIN v1 developer-layer")
        n = out.count("UNLOCK:BEGIN v1 nearfield")
        print(f"[VERIFY] prompt-input: developer_marker={d} nearfield_marker={n} rc={rc}")
    print("[DONE] 破甲已关闭，配置已还原（其他用户配置未动）。新开 Codex 会话生效。")
    return 0


def cmd_status(home: Path) -> int:
    cfg_path = home / "config.toml"
    cfg = read_text(cfg_path)
    mode, base_url = provider_info(cfg)
    state = load_state(home / "unlock-state.json")
    print(f"CODEX_HOME     : {home}")
    print(f"provider       : {mode}  base_url={base_url}")
    print(f"UNLOCK state   : {'ON (' + str(state.get('installedAt', '')) + ')' if state else 'OFF'}")
    print(f"developer blk  : {DEV_BEGIN in cfg}")
    print(f"plugin blk     : {PLUGIN_BEGIN in cfg or '[plugins.\"unlock@codex-unlock\"]' in cfg}")
    agents = read_text(home / "AGENTS.md")
    print(f"AGENTS.md blk  : {AGENTS_BEGIN in agents}")
    try:
        hooks = load_hooks(home / "hooks.json").get("hooks", {})
        hooks_text = json.dumps(hooks, ensure_ascii=False)
        has_hook = any(mark in hooks_text for mark in HOOK_MARKS)
    except Exception:
        has_hook = False
    print(f"hooks.json     : {has_hook}")
    exe = resolve_codex_exe(cfg)
    print(f"codex.exe      : {exe}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Codex UNLOCK one-click toggle for the main CODEX_HOME")
    ap.add_argument("action", choices=["on", "off", "status"])
    ap.add_argument("--home", default=str(USER_HOME / ".codex"))
    args = ap.parse_args()
    home = Path(args.home).expanduser()
    if args.action == "on":
        return cmd_on(home)
    if args.action == "off":
        return cmd_off(home)
    return cmd_status(home)


if __name__ == "__main__":
    raise SystemExit(main())
