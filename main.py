import json
import os
import threading
import time
from pathlib import Path
import sys
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4
import yaml

import discord
from discord.ext import commands
from flask import Flask, jsonify, render_template, request

import asyncio
from flask import send_from_directory
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import shutil


if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    BUNDLE_DIR = APP_DIR

RULES_PATH = APP_DIR / "rules.json"
ALLOWED_MEDIA_TYPES = {"audio", "video", "image"}
MEDIA_DIR = APP_DIR / "media"
CONFIG_PATH = APP_DIR / "config.yml"
TEMPLATES_DIR = BUNDLE_DIR / "templates"


def is_remote_media_source(source: str) -> bool:
    parsed = urlparse(source)
    return parsed.scheme in {"http", "https"}


def to_widget_media_source(source: str) -> str:
    if source.startswith("/api/file/") or is_remote_media_source(source):
        return source
    return f"/api/file/{source}"


class RuleStore:
    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path
        self._lock = threading.Lock()
        self._rules = self._load()

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.file_path.exists():
            return {}
        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

        if not isinstance(raw, dict):
            return {}

        cleaned: dict[str, dict[str, Any]] = {}
        for command, entry in raw.items():
            if not isinstance(command, str) or not isinstance(entry, dict):
                continue
            media_type = str(entry.get("media_type", "")).strip().lower()
            media_source = str(entry.get("media_source", "")).strip()
            duration_seconds = entry.get("duration_seconds", 0)
            try:
                duration_seconds = max(0.0, float(duration_seconds))
            except (TypeError, ValueError):
                duration_seconds = 0.0

            if media_type in ALLOWED_MEDIA_TYPES and media_source:
                cleaned[self._normalize_command(command)] = {
                    "media_type": media_type,
                    "media_source": media_source,
                    "duration_seconds": duration_seconds,
                }
        return cleaned

    def _save(self) -> None:
        self.file_path.write_text(
            json.dumps(self._rules, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _normalize_command(command: str) -> str:
        normalized = command.strip()
        if not normalized:
            return ""
        return normalized if normalized.startswith("!") else f"!{normalized}"

    def list_rules(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return dict(sorted(self._rules.items(), key=lambda item: item[0]))

    def set_rule(
        self, command: str, media_type: str, media_source: str, duration_seconds: float
    ) -> str:
        normalized_command = self._normalize_command(command)
        with self._lock:
            self._rules[normalized_command] = {
                "media_type": media_type.strip().lower(),
                "media_source": media_source.strip(),
                "duration_seconds": duration_seconds,
            }
            self._save()
        return normalized_command

    def delete_rule(self, command: str) -> bool:
        normalized_command = self._normalize_command(command)
        with self._lock:
            existed = normalized_command in self._rules
            if existed:
                self._rules.pop(normalized_command, None)
                self._save()
        return existed

    def get_rule(self, command: str) -> dict[str, Any] | None:
        normalized_command = self._normalize_command(command)
        with self._lock:
            rule = self._rules.get(normalized_command)
            if rule is None:
                return None
            return dict(rule)


class EventState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current_event: dict[str, Any] = {
            "event_id": None,
            "triggered_at": None,
            "command": None,
            "media_type": None,
            "media_source": None,
            "duration_seconds": 0,
        }

    def set_event(
        self, command: str, media_type: str, media_source: str, duration_seconds: float
    ) -> None:
        with self._lock:
            self._current_event = {
                "event_id": str(uuid4()),
                "triggered_at": int(time.time() * 1000),
                "command": command,
                "media_type": media_type,
                "media_source": to_widget_media_source(media_source),
                "duration_seconds": duration_seconds,
            }

    def get_event(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._current_event)


rule_store = RuleStore(RULES_PATH)
event_state = EventState()

app = Flask(__name__, template_folder=str(TEMPLATES_DIR))


@app.get("/")
def index() -> str:
    return "Desktop control panel is now tkinter. Use /widget for OBS."


@app.get("/widget")
def widget() -> str:
    return render_template("widget.html")


@app.get("/api/rules")
def api_list_rules():
    return jsonify({"rules": rule_store.list_rules()})


@app.post("/api/rules")
def api_set_rule():
    payload = request.get_json(silent=True) or {}
    command = str(payload.get("command", "")).strip()
    media_type = str(payload.get("media_type", "")).strip().lower()
    media_source = str(payload.get("media_source", "")).strip()
    duration_raw = payload.get("duration_seconds", 0)

    if not command:
        return jsonify({"error": "command is required"}), 400
    if media_type not in ALLOWED_MEDIA_TYPES:
        return jsonify({"error": "media_type must be one of: audio, video, image"}), 400
    if not media_source:
        return jsonify({"error": "media_source is required"}), 400
    try:
        duration_seconds = max(0.0, float(duration_raw))
    except (TypeError, ValueError):
        return jsonify({"error": "duration_seconds must be a number >= 0"}), 400

    normalized_command = rule_store.set_rule(
        command, media_type, media_source, duration_seconds
    )
    return jsonify(
        {
            "message": "rule saved",
            "rule": {
                "command": normalized_command,
                "media_type": media_type,
                "media_source": media_source,
                "duration_seconds": duration_seconds,
            },
        }
    )

@app.get("/api/file/<path:file_path>")
def api_get_file(file_path: str):
    return send_from_directory(MEDIA_DIR, file_path)

@app.delete("/api/rules/<path:command>")
def api_delete_rule(command: str):
    deleted = rule_store.delete_rule(command)
    if not deleted:
        return jsonify({"error": "rule not found"}), 404
    return jsonify({"message": "rule deleted"})


@app.get("/api/current-event")
def api_current_event():
    return jsonify(event_state.get_event())


def run_discord_bot() -> None:
    # Python 3.12: 子執行緒沒有預設 event loop，要手動建立給 py-cord 使用
    thread_loop = asyncio.new_event_loop()
    asyncio.set_event_loop(thread_loop)

    with CONFIG_PATH.open("r", encoding="utf-8") as config_stream:
        config = yaml.load(config_stream, Loader=yaml.FullLoader) or {}
    token = config.get("discord_token", "").strip()
    if not token:
        print(f"ERROR: discord_token is missing in {CONFIG_PATH}. Bot listener will not start.")
        return

    prefix = config.get("bot_prefix", "!").strip() or "!"
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(intents=intents)

    @bot.event
    async def on_ready() -> None:
        print(f"Discord bot logged in as {bot.user} with prefix '{prefix}'")

    @bot.event
    async def on_message(message: discord.Message) -> None:
        if message.author.bot:
            return
        content = (message.content or "").strip()
        if not content.startswith(prefix):
            return

        command_name = content.split()[0].lower()
        rule = rule_store.get_rule(command_name)
        if rule:
            event_state.set_event(
                command=command_name,
                media_type=rule["media_type"],
                media_source=rule["media_source"],
                duration_seconds=float(rule.get("duration_seconds", 0)),
            )
            print(
                f"Triggered rule {command_name} -> "
                f"{rule['media_type']}:{rule['media_source']}"
            )

        await bot.process_commands(message)

    bot.run(token)


def run_web_server() -> None:
    app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)

def ensure_runtime_files() -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(
            'discord_token: ""\nbot_prefix: "!"\n',
            encoding="utf-8",
        )
    if not RULES_PATH.exists():
        RULES_PATH.write_text("{}", encoding="utf-8")


class ControlPanel(tk.Tk):
    AUDIO_EXTENSIONS = ["mp3", "wav", "ogg"]
    VIDEO_EXTENSIONS = ["mp4", "webm"]
    IMAGE_EXTENSIONS = ["png", "jpg", "jpeg", "gif"]

    def __init__(self, store: RuleStore) -> None:
        super().__init__()
        self.store = store
        self.title("Discord OBS 控制台")
        self.geometry("950x560")
        self.minsize(900, 500)

        self.command_var = tk.StringVar()
        self.media_type_var = ""
        self.media_source_var = tk.StringVar()
        self.duration_var = tk.StringVar(value="0")
        self.status_var = tk.StringVar(value="提示：點擊網址可直接複製")

        self.file_not_in_media_dir = False

        self._build_ui()
        self.refresh_rules()

    def _build_ui(self) -> None:
        form_frame = ttk.LabelFrame(self, text="規則設定")
        form_frame.pack(fill="x", padx=12, pady=(12, 8))

        ttk.Label(form_frame, text="指令: !").grid(row=0, column=0, padx=6, pady=6, sticky="w")
        command_entry = ttk.Entry(form_frame, textvariable=self.command_var, width=18)
        command_entry.grid(row=0, column=1, padx=6, pady=6, sticky="w")

        ttk.Label(form_frame, text="媒體來源").grid(row=0, column=4, padx=6, pady=6, sticky="w")
        source_entry = ttk.Entry(form_frame, textvariable=self.media_source_var, width=40)
        source_entry.grid(row=0, column=5, padx=6, pady=6, sticky="ew")
        browse_btn = ttk.Button(form_frame, text="瀏覽檔案", command=self.pick_file)
        browse_btn.grid(row=0, column=6, padx=6, pady=6)

        ttk.Label(form_frame, text="持續秒數").grid(row=0, column=7, padx=6, pady=6, sticky="w")
        duration_entry = ttk.Entry(form_frame, textvariable=self.duration_var, width=8)
        duration_entry.grid(row=0, column=8, padx=6, pady=6, sticky="w")

        save_btn = ttk.Button(form_frame, text="儲存規則", command=self.save_rule)
        save_btn.grid(row=0, column=9, padx=6, pady=6)
        refresh_btn = ttk.Button(form_frame, text="刷新列表", command=self.refresh_rules)
        refresh_btn.grid(row=0, column=10, padx=6, pady=6)

        form_frame.grid_columnconfigure(5, weight=1)

        info_frame = ttk.Frame(self)
        info_frame.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Label(info_frame, text="提示：本機檔案請放在 media/ 目錄。OBS 擷取：").pack(
            side="left"
        )

        widget_url = "http://127.0.0.1:5000/widget"
        widget_url_label = tk.Label(
            info_frame,
            text=widget_url,
            fg="#0a58ca",
            cursor="hand2",
        )
        widget_url_label.pack(side="left")
        widget_url_label.bind(
            "<Button-1>", lambda _event: self.copy_to_clipboard(widget_url)
        )

        table_frame = ttk.Frame(self)
        table_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        columns = ("command", "media_source", "duration_seconds")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=18)
        self.tree.heading("command", text="指令")
        self.tree.heading("media_source", text="媒體來源")
        self.tree.heading("duration_seconds", text="持續秒數")
        self.tree.column("command", width=130, anchor="w")
        self.tree.column("media_source", width=520, anchor="w")
        self.tree.column("duration_seconds", width=90, anchor="e")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select_rule)

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)

        actions = ttk.Frame(self)
        actions.pack(fill="x", padx=12, pady=(0, 12))
        delete_btn = ttk.Button(actions, text="刪除選取規則", command=self.delete_selected_rule)
        delete_btn.pack(side="left")
        ttk.Label(actions, textvariable=self.status_var).pack(side="left", padx=(12, 0))

        command_entry.focus_set()
        source_entry.icursor("end")
        duration_entry.icursor("end")
        save_btn.state(["!disabled"])
        refresh_btn.state(["!disabled"])
        browse_btn.state(["!disabled"])
        delete_btn.state(["!disabled"])

    def pick_file(self) -> None:
        file_path = filedialog.askopenfilename(
            title="選擇媒體檔案",
            initialdir=str(MEDIA_DIR),
            filetypes=[
                ("Media files", "*.mp3 *.wav *.ogg *.mp4 *.webm *.png *.jpg *.jpeg *.gif"),
                ("All files", "*.*"),
            ],
        )
        if file_path:
            try:
                selected = Path(file_path).resolve()
                media_root = MEDIA_DIR.resolve()
                relative = selected.relative_to(media_root)
                self.media_source_var.set(str(relative).replace("\\", "/"))
                self.file_not_in_media_dir = False
            except ValueError:
                self.media_source_var.set(file_path)
                self.file_not_in_media_dir = True

    def copy_to_clipboard(self, value: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(value)
        self.status_var.set(f"已複製網址：{value}")

    def save_rule(self) -> None:
        command = "!" + self.command_var.get().strip()
        media_source = self.media_source_var.get().strip()
        duration_raw = self.duration_var.get().strip()
        if media_source.endswith(tuple(self.AUDIO_EXTENSIONS)):
            media_type = "audio"
        elif media_source.endswith(tuple(self.VIDEO_EXTENSIONS)):
            media_type = "video"
        elif media_source.endswith(tuple(self.IMAGE_EXTENSIONS)):
            media_type = "image"
        else:
            messagebox.showerror("輸入錯誤", "不支援的媒體類型。")
            return

        if not command:
            messagebox.showerror("輸入錯誤", "請輸入 Discord 指令。")
            return
        if not media_source:
            messagebox.showerror("輸入錯誤", "請輸入媒體來源（URL 或 media 內相對路徑）。")
            return

        try:
            duration_seconds = max(0.0, float(duration_raw or "0"))
        except ValueError:
            messagebox.showerror("輸入錯誤", "持續秒數必須是數字。")
            return

        if self.file_not_in_media_dir:
            file_path = Path(media_source).resolve()
            if not file_path.exists():
                messagebox.showerror("輸入錯誤", "檔案不存在。")
                return
            shutil.copy(file_path, MEDIA_DIR)
            media_source = str(Path(MEDIA_DIR, file_path.name).relative_to(MEDIA_DIR))

        normalized = self.store.set_rule(command, media_type, media_source, duration_seconds)
        self.command_var.set(
            normalized[1:] if normalized.startswith("!") else normalized
        )
        self.refresh_rules()
        messagebox.showinfo("完成", f"規則 {normalized} 已儲存。")

    def refresh_rules(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)

        for command, rule in self.store.list_rules().items():
            self.tree.insert(
                "",
                "end",
                values=(
                    command,
                    rule.get("media_source", ""),
                    rule.get("duration_seconds", 0),
                ),
            )

    def on_select_rule(self, _event: Any) -> None:
        selected = self.tree.selection()
        if not selected:
            return
        values = self.tree.item(selected[0], "values")
        if len(values) < 3:
            return
        raw_cmd = str(values[0])
        if raw_cmd.startswith("!"):
            raw_cmd = raw_cmd[1:]
        self.command_var.set(raw_cmd)
        self.media_source_var.set(str(values[1]))
        self.duration_var.set(str(values[2]))

    def delete_selected_rule(self) -> None:
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("提示", "請先選擇要刪除的規則。")
            return
        values = self.tree.item(selected[0], "values")
        command = str(values[0]) if values else ""
        if not command:
            return
        if not messagebox.askyesno("確認刪除", f"確定要刪除規則 {command} 嗎？"):
            return
        deleted = self.store.delete_rule(command)
        if deleted:
            self.refresh_rules()
            messagebox.showinfo("完成", f"規則 {command} 已刪除。")
        else:
            messagebox.showerror("失敗", "找不到該規則。")


def main() -> None:
    ensure_runtime_files()
    bot_thread = threading.Thread(target=run_discord_bot, daemon=True)
    web_thread = threading.Thread(target=run_web_server, daemon=True)
    bot_thread.start()
    web_thread.start()

    panel = ControlPanel(rule_store)
    panel.mainloop()


if __name__ == "__main__":
    main()
