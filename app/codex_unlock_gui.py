#!/usr/bin/env python3
"""Codex UNLOCK switch: liquid-glass GUI + `--hook` handler + `--cli` helper.

Build: see build_exe.ps1
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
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

try:  # Pillow is required for the GUI only.
    from PIL import Image, ImageTk  # noqa: F401
    import liquid_glass as lg  # noqa: F401

    _PIL_AVAILABLE = True
except Exception:  # pragma: no cover
    Image = None  # type: ignore[assignment]
    ImageTk = None  # type: ignore[assignment]
    lg = None  # type: ignore[assignment]
    _PIL_AVAILABLE = False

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
SETTINGS_PATH = APP_DIR / "settings.json"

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


def load_settings() -> dict:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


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


class GlassButton:
    """Canvas image button with animated hover + pressed state."""

    def __init__(self, root, canvas, x, y, w, h, text, style, command, font_size=15):
        self.root = root
        self.canvas = canvas
        self.command = command
        self.x = x - 12
        self.y = y - 12
        self.frames = [
            ImageTk.PhotoImage(
                lg.render_button(text, w, h, style, level=i / 6, font_size=font_size)
            )
            for i in range(7)
        ]
        self.press_img = ImageTk.PhotoImage(
            lg.render_button(text, w, h, style, level=1.0, pressed=True, font_size=font_size)
        )
        self.idx = 0
        self.state = "normal"
        self.enabled = True
        self.inside = False
        self.job = None
        self.item = canvas.create_image(self.x, self.y, anchor="nw", image=self.frames[0])
        canvas.tag_bind(self.item, "<Enter>", self._enter)
        canvas.tag_bind(self.item, "<Leave>", self._leave)
        canvas.tag_bind(self.item, "<ButtonPress-1>", self._press)
        canvas.tag_bind(self.item, "<ButtonRelease-1>", self._release)

    def _cancel(self):
        if self.job:
            try:
                self.root.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def _animate_to(self, target):
        self._cancel()

        def step():
            if self.idx == target:
                self.job = None
                return
            self.idx += 1 if target > self.idx else -1
            self.canvas.itemconfigure(self.item, image=self.frames[self.idx])
            self.job = self.root.after(16, step)

        step()

    def _enter(self, _event=None):
        if not self.enabled:
            return
        self.inside = True
        self.canvas.configure(cursor="hand2")
        if self.state != "pressed":
            self._animate_to(len(self.frames) - 1)

    def _leave(self, _event=None):
        self.inside = False
        self.canvas.configure(cursor="")
        if self.state != "pressed":
            self._animate_to(0)

    def _press(self, _event=None):
        if not self.enabled:
            return
        self._cancel()
        self.state = "pressed"
        self.canvas.itemconfigure(self.item, image=self.press_img)
        self.canvas.coords(self.item, self.x, self.y + 2)

    def _release(self, _event=None):
        if self.state != "pressed":
            return
        self.canvas.coords(self.item, self.x, self.y)
        self.state = "normal"
        if self.enabled and self.inside:
            self.idx = len(self.frames) - 1
            self.canvas.itemconfigure(self.item, image=self.frames[self.idx])
            self.root.after(20, self.command)
        else:
            self.idx = 0
            self.canvas.itemconfigure(self.item, image=self.frames[0])

    def set_enabled(self, enabled: bool):
        self.enabled = enabled
        if not enabled:
            self._cancel()
            self.state = "normal"
            self.idx = 0
            self.canvas.itemconfigure(self.item, image=self.frames[0])
            self.canvas.coords(self.item, self.x, self.y)
            self.canvas.configure(cursor="")


class GlassSwitch:
    """Animated pill switch for the auto-restart option."""

    def __init__(self, root, canvas, x, y, value, on_change):
        self.root = root
        self.canvas = canvas
        self.on_change = on_change
        self.w, self.h = 54, 30
        self.x = x - 8
        self.y = y - 8
        self.value = bool(value)
        self.frames = [
            ImageTk.PhotoImage(lg.render_switch(i / 6, self.w, self.h)) for i in range(7)
        ]
        self.idx = 6 if value else 0
        self.job = None
        self.item = canvas.create_image(self.x, self.y, anchor="nw", image=self.frames[self.idx])
        canvas.tag_bind(self.item, "<Enter>", lambda _e: canvas.configure(cursor="hand2"))
        canvas.tag_bind(self.item, "<Leave>", lambda _e: canvas.configure(cursor=""))
        canvas.tag_bind(self.item, "<ButtonPress-1>", self._click)

    def _click(self, _event=None):
        new = not self.value
        self.set(new)
        try:
            self.on_change(new)
        except Exception:
            pass

    def set(self, value):
        self.value = bool(value)
        target = 6 if self.value else 0
        if self.job:
            try:
                self.root.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

        def step():
            if self.idx == target:
                self.job = None
                return
            self.idx += 1 if target > self.idx else -1
            self.canvas.itemconfigure(self.item, image=self.frames[self.idx])
            self.job = self.root.after(16, step)

        step()


def run_gui() -> int:
    hide_console()
    configure_unlock_main()

    import tkinter as tk
    from tkinter import messagebox

    if not _PIL_AVAILABLE or lg is None:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "缺少依赖",
            "GUI 需要 Pillow。请运行：python -m pip install pillow",
        )
        return 1

    W, H = lg.W, lg.H
    root = tk.Tk()
    root.title("Codex UNLOCK")
    root.geometry(f"{W}x{H}")
    root.resizable(False, False)
    root.configure(bg="#050914")

    try:
        icon = ImageTk.PhotoImage(lg.make_icon(64))
        root.iconphoto(True, icon)
        root._icon_ref = icon  # type: ignore[attr-defined]
    except Exception:
        pass

    canvas = tk.Canvas(
        root, width=W, height=H, highlightthickness=0, bd=0, bg="#050914"
    )
    canvas.pack(fill="both", expand=True)

    def _dark_titlebar():
        try:
            import ctypes

            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            value = ctypes.c_int(1)
            for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
                )
        except Exception:
            pass

    root.after(80, _dark_titlebar)

    def _center():
        try:
            root.update_idletasks()
            x = max(0, (root.winfo_screenwidth() - W) // 2)
            y = max(0, (root.winfo_screenheight() - H) // 2 - 20)
            root.geometry(f"{W}x{H}+{x}+{y}")
        except Exception:
            pass

    root.after(10, _center)

    backdrop = lg.make_backdrop()
    screen_img = lg.render_screen(backdrop, collect_status())
    screen_photo = ImageTk.PhotoImage(screen_img)
    bg_item = canvas.create_image(0, 0, anchor="nw", image=screen_photo)

    sheen_photo = ImageTk.PhotoImage(lg.make_sheen(420))
    sheen_item = canvas.create_image(-320, 80, anchor="nw", image=sheen_photo)

    settings = load_settings()
    auto_restart = {"value": bool(settings.get("auto_restart", True))}

    import tkinter.font as tkfont

    inner_x, inner_y, inner_w, inner_h = (
        lg.LOG_INNER_X, lg.LOG_INNER_Y, lg.LOG_INNER_W, lg.LOG_INNER_H
    )
    log_font = tkfont.Font(family="Consolas", size=9)
    log_line_h = log_font.metrics("linespace") + 2
    log_max_lines = max(1, inner_h // log_line_h)
    log_lines: list[str] = []
    log_scroll = {"offset": 0}
    log_item = None

    def _wrap_log(s: str) -> list[str]:
        maxw = inner_w - 16
        if log_font.measure(s) <= maxw:
            return [s]
        out: list[str] = []
        cur = ""
        for ch in s:
            if log_font.measure(cur + ch) > maxw:
                out.append(cur)
                cur = ch
            else:
                cur += ch
        if cur or not out:
            out.append(cur)
        return out

    def _render_log() -> None:
        nonlocal log_item
        if log_item is not None:
            canvas.delete(log_item)
            log_item = None
        max_off = max(0, len(log_lines) - log_max_lines)
        if log_scroll["offset"] > max_off:
            log_scroll["offset"] = max_off
        end = len(log_lines) - log_scroll["offset"]
        start = max(0, end - log_max_lines)
        visible = log_lines[start:end]
        if visible:
            log_item = canvas.create_text(
                inner_x + 4, inner_y + 4, anchor="nw",
                text="\n".join(visible),
                font=("Consolas", 9), fill="#d7e4ff",
                width=inner_w - 8, justify="left",
            )

    def append_log(text: str) -> None:
        if not text:
            return
        for raw in text.rstrip("\n").split("\n"):
            log_lines.extend(_wrap_log(raw))
        if len(log_lines) > 800:
            del log_lines[: len(log_lines) - 800]
        log_scroll["offset"] = 0
        _render_log()

    def _on_log_wheel(event):
        if not (inner_x <= event.x <= inner_x + inner_w
                and inner_y <= event.y <= inner_y + inner_h):
            return
        step = 3 if event.delta > 0 else -3
        max_off = max(0, len(log_lines) - log_max_lines)
        log_scroll["offset"] = max(0, min(max_off, log_scroll["offset"] + step))
        _render_log()

    canvas.bind("<MouseWheel>", _on_log_wheel)

    q: "queue.Queue[tuple[str, int, str]]" = queue.Queue()
    busy = {"value": False}
    buttons: list[GlassButton] = []

    def set_busy(value: bool) -> None:
        busy["value"] = value
        for btn in buttons:
            btn.set_enabled(not value)

    def refresh() -> None:
        nonlocal screen_img, screen_photo
        status = collect_status()
        screen_img = lg.render_screen(backdrop, status)
        screen_photo = ImageTk.PhotoImage(screen_img)
        canvas.itemconfigure(bg_item, image=screen_photo)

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
                if action in ("on", "off") and rc == 0 and auto_restart["value"]:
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

    def on_toggle(value: bool) -> None:
        auto_restart["value"] = bool(value)
        settings["auto_restart"] = bool(value)
        save_settings(settings)
        append_log(f"[设置] 自动重启 Codex：{'开' if value else '关'}")

    def add_button(x, y, w, h, text, style, command, font_size=16):
        btn = GlassButton(root, canvas, x, y, w, h, text, style, command, font_size)
        buttons.append(btn)
        return btn

    # main action row: y=322, h=58
    add_button(37, 322, 250, 58, "一键启动破甲", "mint", lambda: do_action("on"))
    add_button(299, 322, 250, 58, "一键关闭破甲", "rose", lambda: do_action("off"))
    add_button(561, 322, 170, 58, "重启 Codex", "violet", do_restart)
    add_button(743, 322, 140, 58, "刷新状态", "indigo", refresh)

    # ghost row: y=392, h=34
    add_button(37, 392, 164, 34, "打开配置目录", "ghost", lambda: open_dir(codex_home()), 11)
    add_button(213, 392, 164, 34, "打开备份目录", "ghost", lambda: open_dir(codex_home() / "unlock-backups"), 11)

    GlassSwitch(
        root, canvas, 30, 276, auto_restart["value"],
        lambda v: on_toggle(v),
    )

    t0 = time.time()

    def animate_sheen():
        t = (time.time() - t0) * 0.055
        phase = t % 1.0
        x = -320 + phase * (W + 640)
        y = 130 + 95 * math.sin(t * 2 * math.pi * 0.7)
        canvas.coords(sheen_item, x, y)
        root.after(33, animate_sheen)

    refresh()
    append_log("[UNLOCK] 就绪。点击「一键启动破甲」开始。")
    append_log("提示：首次使用 hooks 若提示未信任，在 Codex 会话中执行 /hooks 授权。")
    root.after(120, poll)
    root.after(33, animate_sheen)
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
