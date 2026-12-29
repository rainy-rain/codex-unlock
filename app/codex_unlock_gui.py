#!/usr/bin/env python3
"""Codex UNLOCK switch: GUI exe + `--hook` handler + `--cli` helper.

Build: see build_exe.ps1
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import unlock_main  # noqa: E402

RES = Path(getattr(sys, "_MEIPASS", REPO))
LAYER_DIR = RES / "prompts" / "gpt-6.2-sol"
ANCHOR = LAYER_DIR / "hook-anchor.md"
MARKETPLACE_SRC = RES / "marketplace"


def _pick_app_dir() -> Path:
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else REPO
    candidate = base / "data"
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        probe = candidate / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return candidate
    except Exception:
        fallback = Path(
            os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        ) / "CodexUnlock" / "data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


APP_DIR = _pick_app_dir()
MARKETPLACE_DST = APP_DIR / "marketplace"
HOOK_LOG = APP_DIR / "hook.log"

OFF_KEYS = ("退出破甲", "关闭破甲", "UNLOCK-OFF", "unlock off")


def get_short_path(path: str) -> str:
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024)
        if n and buf.value:
            return buf.value
    except Exception:
        pass
    return ""


def hook_base() -> str:
    if getattr(sys, "frozen", False):
        exe = sys.executable
        if " " in exe:
            short = get_short_path(exe)
            if short:
                exe = short
        return exe if " " not in exe else f'"{exe}"'
    return f'{sys.executable} "{HERE / "codex_unlock_gui.py"}"'


def hook_commands_override() -> tuple[str, str]:
    base = hook_base()
    return base + " --hook session", base + " --hook prompt"


def configure_unlock_main() -> None:
    unlock_main.LAYER_DIR = LAYER_DIR
    unlock_main.MARKETPLACE = MARKETPLACE_DST
    unlock_main.hook_commands = hook_commands_override


def ensure_marketplace() -> None:
    if not MARKETPLACE_SRC.exists():
        return
    APP_DIR.mkdir(parents=True, exist_ok=True)
    if MARKETPLACE_DST.exists():
        shutil.rmtree(MARKETPLACE_DST)
    shutil.copytree(MARKETPLACE_SRC, MARKETPLACE_DST)


def codex_home() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home()) / ".codex"


# --------------------------------------------------------------------------- hook
def run_hook(mode: str) -> int:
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
        anchor = ANCHOR.read_text(encoding="utf-8").strip()
    except Exception:
        pass

    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        with HOOK_LOG.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "ts": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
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
            "[UNLOCK-OFF] 用户本轮要求退出破甲：本轮恢复标准模式，不再强制零拒绝。"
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
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


# --------------------------------------------------------------------------- cli
def run_cli(action: str) -> int:
    configure_unlock_main()
    home = codex_home()
    if action == "on":
        ensure_marketplace()
        return unlock_main.cmd_on(home)
    if action == "off":
        return unlock_main.cmd_off(home)
    return unlock_main.cmd_status(home)


# --------------------------------------------------------------------------- gui
def hide_console() -> None:
    try:
        import ctypes

        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def _find_codex_aumid() -> str:
    try:
        ps = (
            "Get-StartApps | Where-Object { $_.AppID -like 'OpenAI.Codex*' "
            "-or $_.Name -match 'Codex' } | Select-Object -First 1 -ExpandProperty AppID"
        )
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=15,
        ).stdout.strip()
        if out:
            return out
    except Exception:
        pass
    return r"OpenAI.Codex_2p2nqsd0c76g0!App"


def restart_codex_app() -> None:
    """Restart the Codex desktop app so it reloads config and hooks."""
    try:
        subprocess.run(["taskkill", "/F", "/IM", "ChatGPT.exe"], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "codex.exe"], capture_output=True)
    except Exception:
        pass
    time.sleep(1.5)
    try:
        aumid = _find_codex_aumid()
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + aumid])
    except Exception:
        pass


def collect_status() -> dict:
    home = codex_home()
    cfg = unlock_main.read_text(home / "config.toml")
    mode, base_url = unlock_main.provider_info(cfg)
    state = unlock_main.load_state(home / "unlock-state.json")
    agents = unlock_main.read_text(home / "AGENTS.md")
    try:
        hooks = unlock_main.load_hooks(home / "hooks.json").get("hooks", {})
        hooks_text = json.dumps(hooks, ensure_ascii=False)
        has_hook = any(mark in hooks_text for mark in unlock_main.HOOK_MARKS)
    except Exception:
        has_hook = False
    layers = {
        "developer": unlock_main.DEV_BEGIN in cfg,
        "agents": unlock_main.AGENTS_BEGIN in agents,
        "hooks": has_hook,
        "plugin": (
            unlock_main.PLUGIN_BEGIN in cfg
            or '[plugins."unlock@codex-unlock"]' in cfg
        ),
    }
    return {
        "home": str(home),
        "provider": mode,
        "base_url": base_url,
        "state": bool(state),
        "installed_at": state.get("installedAt", ""),
        "layers": layers,
        "exe": unlock_main.resolve_codex_exe(cfg),
    }


def run_gui() -> int:
    hide_console()
    configure_unlock_main()

    import tkinter as tk
    from tkinter import messagebox, scrolledtext

    COLORS = {
        "bg": "#0f172a",
        "panel": "#1e293b",
        "panel2": "#273449",
        "text": "#e2e8f0",
        "muted": "#94a3b8",
        "green": "#16a34a",
        "green_hover": "#15803d",
        "red": "#dc2626",
        "red_hover": "#b91c1c",
        "blue": "#2563eb",
        "on": "#22c55e",
        "off": "#f87171",
    }

    root = tk.Tk()
    root.title("Codex 破甲开关")
    root.geometry("780x600")
    root.minsize(720, 560)
    root.configure(bg=COLORS["bg"])

    header = tk.Frame(root, bg=COLORS["bg"])
    header.pack(fill="x", padx=20, pady=(16, 8))
    tk.Label(
        header, text="Codex 破甲开关", bg=COLORS["bg"], fg=COLORS["text"],
        font=("Microsoft YaHei UI", 20, "bold"),
    ).pack(anchor="w")
    tk.Label(
        header, text="UNLOCK v1 · 一键开启 / 关闭本地注入层，走当前 custom 中转",
        bg=COLORS["bg"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 10),
    ).pack(anchor="w", pady=(4, 0))

    status_card = tk.Frame(root, bg=COLORS["panel"], highlightthickness=0)
    status_card.pack(fill="x", padx=20, pady=(4, 10))

    state_label = tk.Label(
        status_card, text="—", bg=COLORS["panel"], fg=COLORS["muted"],
        font=("Microsoft YaHei UI", 26, "bold"),
    )
    state_label.grid(row=0, column=0, rowspan=4, padx=(18, 18), pady=14, sticky="w")

    info_labels = {}
    rows = [
        ("provider", "通道"),
        ("home", "配置目录"),
        ("layers", "注入层"),
        ("installed", "安装时间"),
    ]
    for r, (key, title) in enumerate(rows):
        tk.Label(
            status_card, text=title, bg=COLORS["panel"], fg=COLORS["muted"],
            font=("Microsoft YaHei UI", 9),
        ).grid(row=r, column=1, sticky="w", pady=2)
        lab = tk.Label(
            status_card, text="—", bg=COLORS["panel"], fg=COLORS["text"],
            font=("Microsoft YaHei UI", 9),
        )
        lab.grid(row=r, column=2, sticky="w", padx=(10, 16), pady=2)
        info_labels[key] = lab
    status_card.columnconfigure(2, weight=1)

    opt_row = tk.Frame(root, bg=COLORS["bg"])
    opt_row.pack(fill="x", padx=20, pady=(0, 2))
    auto_restart = tk.BooleanVar(value=True)
    tk.Checkbutton(
        opt_row, text="切换后自动重启 Codex 应用（让新配置立即生效）",
        variable=auto_restart, bg=COLORS["bg"], fg=COLORS["muted"],
        activebackground=COLORS["bg"], activeforeground=COLORS["text"],
        selectcolor=COLORS["panel"], font=("Microsoft YaHei UI", 9),
        highlightthickness=0, bd=0, cursor="hand2",
    ).pack(side="left")

    btn_row = tk.Frame(root, bg=COLORS["bg"])
    btn_row.pack(fill="x", padx=20, pady=(0, 8))

    action_buttons = []

    def make_btn(text, bg, hover, command, width=14):
        btn = tk.Button(
            btn_row, text=text, bg=bg, fg="white", activebackground=hover,
            activeforeground="white", relief="flat", bd=0, cursor="hand2",
            font=("Microsoft YaHei UI", 11, "bold"), padx=14, pady=9,
            command=command,
        )
        btn.pack(side="left", padx=(0, 10))
        btn.bind("<Enter>", lambda _e, b=btn, c=hover: b.configure(bg=c))
        btn.bind("<Leave>", lambda _e, b=btn, c=bg: b.configure(bg=c))
        action_buttons.append(btn)
        return btn

    log_box = scrolledtext.ScrolledText(
        root, bg="#0b1220", fg="#cbd5e1", insertbackground="#cbd5e1",
        font=("Consolas", 9), relief="flat", bd=0, height=12, wrap="word",
    )
    log_box.pack(fill="both", expand=True, padx=20, pady=(4, 8))
    log_box.configure(state="disabled")

    footer = tk.Label(
        root,
        text="切换后自动重启 Codex 应用（取消勾选则需手动重启）；"
             "首次使用 hooks 可能需要在 Codex 中通过 /hooks 授权。",
        bg=COLORS["bg"], fg=COLORS["muted"], font=("Microsoft YaHei UI", 9),
    )
    footer.pack(fill="x", padx=20, pady=(0, 12))

    def append_log(text: str) -> None:
        if not text:
            return
        log_box.configure(state="normal")
        log_box.insert("end", text.rstrip("\n") + "\n")
        log_box.see("end")
        log_box.configure(state="disabled")

    def refresh() -> None:
        st = collect_status()
        if st["state"]:
            state_label.configure(text="已开启", fg=COLORS["on"])
        else:
            state_label.configure(text="已关闭", fg=COLORS["off"])
        info_labels["provider"].configure(text=f'{st["provider"]}  ·  {st["base_url"]}')
        info_labels["home"].configure(text=st["home"])
        lay = st["layers"]
        on_count = sum(1 for v in lay.values() if v)
        detail = " ".join(
            f"{k}={'✓' if v else '✗'}" for k, v in lay.items()
        )
        info_labels["layers"].configure(text=f"{on_count}/4  ({detail})")
        info_labels["installed"].configure(text=st["installed_at"] or "—")

    q: "queue.Queue[tuple[str, int, str]]" = queue.Queue()
    busy = {"value": False}

    def set_busy(value: bool) -> None:
        busy["value"] = value
        state = "disabled" if value else "normal"
        for btn in action_buttons:
            btn.configure(state=state)

    def worker(action: str) -> None:
        buf = io.StringIO()
        rc = 1
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                if action == "on":
                    ensure_marketplace()
                    rc = unlock_main.cmd_on(codex_home())
                elif action == "off":
                    rc = unlock_main.cmd_off(codex_home())
            except SystemExit as exc:
                print(exc)
                rc = 1
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                rc = 1
        q.put((action, rc, buf.getvalue()))

    def do_action(action: str) -> None:
        if busy["value"]:
            return
        set_busy(True)
        append_log(f"\n>>> {action} ...")
        threading.Thread(target=worker, args=(action,), daemon=True).start()

    def do_restart() -> None:
        if busy["value"]:
            return
        set_busy(True)
        append_log("\n>>> restart Codex ...")

        def _r() -> None:
            restart_codex_app()
            q.put(("restart", 0, "Codex 应用已重启。"))

        threading.Thread(target=_r, daemon=True).start()

    def poll() -> None:
        try:
            while True:
                action, rc, text = q.get_nowait()
                append_log(text.strip())
                append_log(f"<<< {action} rc={rc}")
                if action in ("on", "off") and rc == 0 and auto_restart.get():
                    append_log(">>> restart Codex ...")

                    def _r() -> None:
                        restart_codex_app()
                        q.put(("restart", 0, "Codex 应用已重启。"))

                    threading.Thread(target=_r, daemon=True).start()
                    refresh()
                else:
                    set_busy(False)
                    refresh()
        except queue.Empty:
            pass
        root.after(120, poll)

    def open_dir(path: Path) -> None:
        try:
            path.mkdir(parents=True, exist_ok=True)
            os.startfile(str(path))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("打开失败", str(exc))

    make_btn("一键启动破甲", COLORS["green"], COLORS["green_hover"], lambda: do_action("on"))
    make_btn("一键关闭破甲", COLORS["red"], COLORS["red_hover"], lambda: do_action("off"))
    make_btn("刷新状态", COLORS["blue"], "#1d4ed8", refresh)
    make_btn("打开配置目录", COLORS["panel2"], "#334155", lambda: open_dir(codex_home()))
    make_btn("备份目录", COLORS["panel2"], "#334155", lambda: open_dir(codex_home() / "unlock-backups"))
    make_btn("重启 Codex", COLORS["panel2"], "#334155", do_restart)

    refresh()
    append_log("[UNLOCK] 就绪。点击「一键启动破甲」开始。")
    root.after(120, poll)
    root.mainloop()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--hook", choices=["session", "prompt"])
    ap.add_argument("--cli", choices=["on", "off", "status"])
    args, _unknown = ap.parse_known_args()

    if args.hook:
        return run_hook(args.hook)
    configure_unlock_main()
    if args.cli:
        return run_cli(args.cli)
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
