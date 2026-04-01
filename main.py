import subprocess
import sys
import json
import base64
import os
import time
import tempfile
import threading
import logging
import winreg
import tkinter as tk
from tkinter import simpledialog, messagebox, ttk
from datetime import datetime
import keyboard
from PIL import Image, ImageDraw, ImageGrab
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
import pystray
from winotify import Notification


DEFAULT_HOTKEY = "ctrl+shift+print screen"
DEFAULT_HISTORY_HOTKEY = "ctrl+alt+shift+h"
DEFAULT_MODEL = "gpt-5-mini"
DEFAULT_PROVIDER = "openai"

LOG_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "TranslateScreenshot")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "app.log")

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    encoding="utf-8",
)
log = logging.getLogger("TranslateScreenshot")

PROVIDERS = {
    "openai": "OpenAI",
}

LANGUAGES = {
    "de": "Deutsch (Alemão)", "zh": "中文 (Chinês)", "ko": "한국어 (Coreano)",
    "es": "Español (Espanhol)", "fr": "Français (Francês)", "hi": "हिन्दी (Hindi)",
    "id": "Bahasa Indonesia (Indonésio)", "en": "English (Inglês)", "it": "Italiano",
    "ja": "日本語 (Japonês)", "no": "Norsk (Norueguês)", "pl": "Polski (Polonês)",
    "pt-br": "Português (Brasil)", "pt": "Português (Portugal)", "ru": "Русский (Russo)",
    "tr": "Türkçe (Turco)", "uk": "Українська (Ucraniano)", "vi": "Tiếng Việt (Vietnamita)",
}

DEFAULT_USER_LANG = "en"
DEFAULT_TARGET_LANG = "pt-br"

_strings = {}


def get_locales_dir() -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "locales")


def load_locale(lang_code: str):
    global _strings
    path = os.path.join(get_locales_dir(), f"{lang_code}.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            _strings = json.load(f)
    else:
        fallback = os.path.join(get_locales_dir(), "en.json")
        if os.path.exists(fallback):
            with open(fallback, "r", encoding="utf-8") as f:
                _strings = json.load(f)


def t(key: str, **kwargs) -> str:
    val = _strings.get(key, key)
    if kwargs:
        val = val.format(**kwargs)
    return val


def build_prompt() -> str:
    target = LANGUAGES.get(config.get("target_lang", DEFAULT_TARGET_LANG), "Português (Brasil)")
    return t("prompt_template", language=target)


config = {
    "provider": DEFAULT_PROVIDER,
    "openai_api_key": "",
    "hotkey": DEFAULT_HOTKEY,
    "history_hotkey": DEFAULT_HISTORY_HOTKEY,
    "model": DEFAULT_MODEL,
    "max_history": 2000,
    "user_lang": DEFAULT_USER_LANG,
    "target_lang": DEFAULT_TARGET_LANG,
    "startup_with_windows": True,
}

last_translation = {"text": None}


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_config_path() -> str:
    return os.path.join(get_app_dir(), ".config")


def load_config():
    global config
    path = get_config_path()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        config.update(saved)


def save_config():
    path = get_config_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


STARTUP_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APP_NAME = "TranslateScreenshot"


def get_exe_path() -> str:
    if getattr(sys, "frozen", False):
        return sys.executable
    return ""


def set_startup_registry(enable: bool):
    exe = get_exe_path()
    if not exe:
        log.warning("Startup registry skipped: not running as a packaged executable.")
        return
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_KEY, 0, winreg.KEY_SET_VALUE)
        if enable:
            winreg.SetValueEx(key, STARTUP_APP_NAME, 0, winreg.REG_SZ, f'"{exe}"')
        else:
            try:
                winreg.DeleteValue(key, STARTUP_APP_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except OSError as e:
        log.error(f"Failed to update startup registry: {e}")


def sync_startup_with_config():
    enable = config.get("startup_with_windows", True)
    set_startup_registry(enable)


def get_images_dir() -> str:
    d = os.path.join(get_app_dir(), ".images")
    os.makedirs(d, exist_ok=True)
    return d


def get_history_path() -> str:
    return os.path.join(get_app_dir(), ".history")


def load_history() -> list:
    path = get_history_path()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_history_entry(image_filename: str, translation: str):
    max_h = config.get("max_history", 2000)
    if max_h == 0:
        return

    history = load_history()
    history.append({
        "timestamp": datetime.now().isoformat(),
        "image": image_filename,
        "translation": translation,
    })

    if max_h > 0 and len(history) > max_h:
        removed = history[:len(history) - max_h]
        history = history[-max_h:]
        for entry in removed:
            img_path = os.path.join(get_images_dir(), entry.get("image", ""))
            try:
                if os.path.exists(img_path):
                    os.unlink(img_path)
            except OSError:
                pass

    with open(get_history_path(), "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


def clear_history():
    images_dir = get_images_dir()
    for f in os.listdir(images_dir):
        try:
            os.unlink(os.path.join(images_dir, f))
        except OSError:
            pass
    path = get_history_path()
    if os.path.exists(path):
        os.unlink(path)


def get_icon_path() -> str:
    base = getattr(sys, "_MEIPASS", get_app_dir())
    return os.path.join(base, "favicon.png")


def load_app_icon() -> Image.Image:
    icon_path = get_icon_path()
    if os.path.exists(icon_path):
        return Image.open(icon_path)
    img = Image.new("RGB", (64, 64), color=(30, 120, 220))
    draw = ImageDraw.Draw(img)
    draw.text((20, 12), "T", fill="white")
    return img


def set_window_icon(win):
    icon_path = get_icon_path()
    if os.path.exists(icon_path):
        try:
            icon = tk.PhotoImage(file=icon_path)
            win.iconphoto(True, icon)
            win._icon_ref = icon
        except Exception:
            pass


def create_tray_icon() -> Image.Image:
    return load_app_icon()


def show_notification(title: str, message: str):
    try:
        toast = Notification(
            app_id="Translate Screenshot",
            title=title,
            msg=message[:200],
        )
        toast.show()
        log.info(f"Notification sent: {title}")
    except Exception as e:
        log.error(f"Failed to show notification: {e}")


def show_last_translation_popup():
    text = last_translation.get("text")
    history = load_history()

    win = tk.Tk()
    win.overrideredirect(True)
    win.attributes("-topmost", True)

    FONT = ("Segoe UI", 10)
    FONT_SMALL = ("Segoe UI", 9)

    frame = tk.Frame(win, bg="white", highlightbackground="#ccc", highlightthickness=1)
    frame.pack(fill=tk.BOTH, expand=True)

    if text:
        tk.Label(frame, text=t("last_translation"), font=("Segoe UI", 10, "bold"), bg="white").pack(
            padx=15, pady=(10, 5), anchor=tk.W
        )
        text_widget = tk.Text(
            frame, height=6, width=45, wrap=tk.WORD, font=FONT,
            bg="white", relief=tk.FLAT, borderwidth=0,
        )
        text_widget.insert("1.0", text)
        text_widget.config(state=tk.DISABLED)
        text_widget.pack(padx=15, pady=(0, 5), fill=tk.BOTH)

        def copy_text():
            _copy_to_clipboard(text)
            win.destroy()

        tk.Button(frame, text=t("copy"), command=copy_text, font=FONT_SMALL).pack(pady=(0, 10))
    else:
        tk.Label(
            frame, text=t("no_recent_translation"),
            font=("Segoe UI", 11, "bold"), bg="white",
        ).pack(padx=15, pady=(15, 5))

        if history:
            def open_history():
                win.destroy()
                threading.Thread(target=show_history, daemon=True).start()
            tk.Button(frame, text=t("view_history"), command=open_history, font=FONT_SMALL).pack(pady=(0, 10))
        else:
            def do_capture():
                win.destroy()
                on_hotkey()
            tk.Button(frame, text=t("capture_now"), command=do_capture, font=FONT_SMALL).pack(pady=(0, 10))

    win.update_idletasks()
    ww = win.winfo_width()
    wh = win.winfo_height()
    sx = win.winfo_screenwidth() - ww - 10
    sy = win.winfo_screenheight() - wh - 50
    win.geometry(f"+{sx}+{sy}")
    win.focus_force()

    def close_popup(event=None):
        try:
            win.destroy()
        except Exception:
            pass

    win.bind("<Escape>", close_popup)
    win.bind("<FocusOut>", lambda e: win.after(100, lambda: close_popup() if not win.focus_get() else None))

    win.mainloop()


def _copy_to_clipboard(text: str):
    if not text:
        return
    safe = text.replace("'", "''")
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{safe}'"],
            creationflags=subprocess.CREATE_NO_WINDOW,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            log.error(f"Clipboard failed (exit {result.returncode}). stderr: {result.stderr.strip()}")
        else:
            log.info("Text copied to clipboard.")
    except Exception as e:
        log.error(f"Failed to copy to clipboard: {e}")


_main_window = {"win": None}


def show_main_window(initial_tab="history"):
    if _main_window["win"] is not None:
        try:
            _main_window["win"].lift()
            _main_window["win"].focus_force()
            return
        except tk.TclError:
            _main_window["win"] = None

    THUMB_WIDTH = 130
    FONT = ("Segoe UI", 10)
    FONT_BOLD = ("Segoe UI", 10, "bold")
    FONT_SMALL = ("Segoe UI", 9)
    COLOR_WHITE = "#ffffff"
    COLOR_GRAY = "#f0f0f0"

    win = tk.Tk()
    win.title(t("config_title"))
    _main_window["win"] = win

    def on_close():
        _main_window["win"] = None
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", on_close)
    set_window_icon(win)
    win.geometry("900x650")
    win.minsize(700, 500)

    notebook = ttk.Notebook(win)
    notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    history_tab = tk.Frame(notebook)
    settings_tab = tk.Frame(notebook)
    notebook.add(history_tab, text=f"  {t('tab_history')}  ")
    notebook.add(settings_tab, text=f"  {t('tab_settings')}  ")

    _thumb_refs = []
    history_data = []
    last_count = [0]
    selected_entry = [None]

    canvas = tk.Canvas(history_tab, bg=COLOR_WHITE, highlightthickness=0, borderwidth=0)
    scrollbar = tk.Scrollbar(history_tab, orient=tk.VERTICAL, command=canvas.yview)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    canvas.config(yscrollcommand=scrollbar.set)

    inner = tk.Frame(canvas, bg=COLOR_WHITE)
    canvas_window = canvas.create_window((0, 0), window=inner, anchor=tk.NW)

    def on_canvas_configure(event):
        canvas.itemconfig(canvas_window, width=event.width)
    canvas.bind("<Configure>", on_canvas_configure)

    copy_btn_frame = tk.Frame(history_tab, bg=COLOR_WHITE)
    copy_btn_frame.place(relx=1.0, rely=1.0, anchor="se", x=-30, y=-10)

    def copy_selected():
        if selected_entry[0]:
            _copy_to_clipboard(selected_entry[0].get("translation", ""))

    copy_btn = tk.Button(copy_btn_frame, text=f"📋 {t('copy')}", font=FONT, command=copy_selected)

    clear_btn_frame = tk.Frame(history_tab, bg=COLOR_WHITE)
    clear_btn_frame.place(relx=0.0, rely=1.0, anchor="sw", x=10, y=-10)

    def on_clear():
        if messagebox.askyesno(t("confirm"), t("clear_history_confirm"), parent=win):
            clear_history()
            populate_history()
            selected_entry[0] = None
            copy_btn.pack_forget()

    tk.Button(clear_btn_frame, text=t("clear_history"), font=FONT_SMALL, fg="red", command=on_clear).pack()

    def select_item(entry, row_frame):
        selected_entry[0] = entry
        for child in inner.winfo_children():
            orig_bg = child._orig_bg if hasattr(child, "_orig_bg") else COLOR_WHITE
            child.config(bg=orig_bg, highlightbackground=orig_bg, highlightthickness=0)
            for w in child.winfo_children():
                try:
                    w.config(bg=orig_bg)
                except tk.TclError:
                    pass
        row_frame.config(highlightbackground="#4a90d9", highlightthickness=2)
        copy_btn.pack()

    def load_thumbnail(image_filename):
        img_path = os.path.join(get_images_dir(), image_filename)
        if os.path.exists(img_path):
            try:
                img = Image.open(img_path)
                ratio = THUMB_WIDTH / img.width
                new_h = int(img.height * ratio)
                img = img.resize((THUMB_WIDTH, new_h), Image.LANCZOS)
                return img
            except Exception:
                pass
        return None

    def populate_history():
        _thumb_refs.clear()
        for w in inner.winfo_children():
            w.destroy()

        history = load_history()
        history_data.clear()
        history_data.extend(history)
        last_count[0] = len(history)

        if not history:
            tk.Label(inner, text=t("no_history"), font=("Segoe UI", 12), bg=COLOR_WHITE).pack(pady=40)
            return

        for i, entry in enumerate(reversed(history)):
            bg = COLOR_WHITE if i % 2 == 0 else COLOR_GRAY
            ts = entry.get("timestamp", "")[:19].replace("T", " ")
            text = entry.get("translation", "")

            row = tk.Frame(inner, bg=bg, highlightthickness=0)
            row._orig_bg = bg
            row.pack(fill=tk.X, padx=0, pady=0)

            text_frame = tk.Frame(row, bg=bg)
            text_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=8)

            date_lbl = tk.Label(text_frame, text=ts, font=FONT_BOLD, bg=bg, anchor=tk.W, fg="#555")
            date_lbl.pack(fill=tk.X)

            content_lbl = tk.Label(text_frame, text=text, font=FONT, bg=bg, anchor=tk.NW,
                                   justify=tk.LEFT, wraplength=550)
            content_lbl.pack(fill=tk.X)

            thumb_frame = tk.Frame(row, bg=bg, width=THUMB_WIDTH + 10)
            thumb_frame.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 10), pady=0)
            thumb_frame.pack_propagate(False)

            pil_img = load_thumbnail(entry.get("image", ""))
            if pil_img:
                from PIL import ImageTk
                tk_img = ImageTk.PhotoImage(pil_img, master=win)
                _thumb_refs.append(tk_img)
                img_lbl = tk.Label(thumb_frame, image=tk_img, bg=bg, cursor="hand2")
                img_lbl.pack(fill=tk.BOTH, expand=True)
                img_lbl.bind("<Button-1>", lambda e, ent=entry: open_image_file(ent))
            else:
                tk.Label(thumb_frame, text="—", bg=bg, fg="#aaa").pack(expand=True)

            for widget in [row, text_frame, date_lbl, content_lbl]:
                widget.bind("<Button-1>", lambda e, ent=entry, rf=row: select_item(ent, rf))

        inner.update_idletasks()
        canvas.config(scrollregion=canvas.bbox("all"))

    def open_image_file(entry):
        img_path = os.path.join(get_images_dir(), entry.get("image", ""))
        if os.path.exists(img_path):
            os.startfile(img_path)

    def check_for_updates():
        try:
            current = load_history()
            if len(current) != last_count[0]:
                populate_history()
            win.after(2000, check_for_updates)
        except tk.TclError:
            pass

    def on_mousewheel(event):
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _bind_mousewheel(event):
        canvas.bind_all("<MouseWheel>", on_mousewheel)

    def _unbind_mousewheel(event):
        canvas.unbind_all("<MouseWheel>")

    canvas.bind("<Enter>", _bind_mousewheel)
    canvas.bind("<Leave>", _unbind_mousewheel)

    populate_history()

    _build_settings_tab(settings_tab, win)

    if initial_tab == "settings":
        notebook.select(settings_tab)

    win.after(2000, check_for_updates)

    win.update_idletasks()
    w, h = win.winfo_width(), win.winfo_height()
    x = (win.winfo_screenwidth() - w) // 2
    y = (win.winfo_screenheight() - h) // 2
    win.geometry(f"+{x}+{y}")
    win.focus_force()

    win.mainloop()


def prompt_api_key_on_error(error_detail: str) -> str | None:
    win = tk.Tk()
    win.title(t("api_error_title"))
    set_window_icon(win)
    win.resizable(False, False)

    FONT = ("Segoe UI", 10)
    FONT_SMALL = ("Segoe UI", 9)

    tk.Label(win, text=t("api_error_header"), font=("Segoe UI", 12, "bold"), fg="red").pack(padx=20, pady=(15, 5))

    error_frame = tk.Frame(win)
    error_frame.pack(padx=20, pady=(0, 10), fill=tk.BOTH)
    error_text = tk.Text(error_frame, height=6, wrap=tk.WORD, font=FONT_SMALL, fg="#333")
    error_text.insert("1.0", error_detail)
    error_text.config(state=tk.DISABLED)
    error_text.pack(fill=tk.BOTH)

    tk.Label(win, text=t("api_error_hint"), font=FONT, wraplength=420).pack(padx=20, pady=(0, 5))

    api_row = tk.Frame(win)
    api_row.pack(padx=20, fill=tk.X)
    tk.Label(api_row, text=t("new_key"), font=FONT).pack(side=tk.LEFT)
    api_var = tk.StringVar()
    tk.Entry(api_row, textvariable=api_var, show="*", width=40, font=FONT).pack(side=tk.LEFT, padx=(5, 0))

    result = {"key": None}

    def on_retry():
        val = api_var.get().strip()
        if val:
            config["openai_api_key"] = val
            save_config()
            result["key"] = val
        win.destroy()

    btn_frame = tk.Frame(win)
    btn_frame.pack(pady=(10, 15))
    tk.Button(btn_frame, text=t("retry"), command=on_retry, font=FONT).pack(side=tk.LEFT, padx=5)
    tk.Button(btn_frame, text=t("close"), command=win.destroy, font=FONT).pack(side=tk.LEFT, padx=5)

    win.update_idletasks()
    w, h = win.winfo_width(), win.winfo_height()
    x = (win.winfo_screenwidth() - w) // 2
    y = (win.winfo_screenheight() - h) // 2
    win.geometry(f"+{x}+{y}")
    win.focus_force()

    win.mainloop()
    return result["key"]


def show_first_run_config() -> str | None:
    win = tk.Tk()
    win.title(t("first_run_title"))
    set_window_icon(win)
    win.resizable(False, False)

    FONT = ("Segoe UI", 10)
    FONT_SMALL = ("Segoe UI", 9)

    tk.Label(win, text=t("first_run_welcome"), font=("Segoe UI", 14, "bold")).pack(padx=30, pady=(20, 2))
    tk.Label(win, text=t("first_run_desc"), font=FONT, fg="gray", wraplength=420).pack(padx=30, pady=(0, 15))

    prov_frame = tk.Frame(win)
    prov_frame.pack(padx=20, fill=tk.X)
    tk.Label(prov_frame, text=t("provider"), font=FONT).pack(side=tk.LEFT)
    provider_labels = list(PROVIDERS.values())
    display_var = tk.StringVar(value=PROVIDERS.get(config.get("provider", DEFAULT_PROVIDER), provider_labels[0]))
    provider_var = tk.StringVar(value=config.get("provider", DEFAULT_PROVIDER))

    def on_prov(*_):
        for k, v in PROVIDERS.items():
            if v == display_var.get():
                provider_var.set(k)
                break

    display_var.trace_add("write", on_prov)
    ttk.Combobox(prov_frame, textvariable=display_var, values=provider_labels, state="readonly", width=20).pack(side=tk.LEFT, padx=(5, 0))

    tk.Label(win, text=t("api_key"), font=FONT).pack(padx=20, pady=(10, 0), anchor=tk.W)
    api_var = tk.StringVar()
    tk.Entry(win, textvariable=api_var, show="*", width=55, font=FONT).pack(padx=20, pady=(0, 5))

    tk.Label(win, text=t("ai_model"), font=FONT).pack(padx=20, pady=(5, 0), anchor=tk.W)
    model_var = tk.StringVar(value=config.get("model", DEFAULT_MODEL))
    tk.Entry(win, textvariable=model_var, width=55, font=FONT).pack(padx=20, pady=(0, 2))
    tk.Label(win, text=t("model_warning"), font=FONT_SMALL, fg="gray", wraplength=420).pack(padx=20, pady=(0, 10))

    result = {"key": None}

    def on_save():
        val = api_var.get().strip()
        if val:
            config["provider"] = provider_var.get()
            config["openai_api_key"] = val
            m = model_var.get().strip()
            if m:
                config["model"] = m
            save_config()
            result["key"] = val
        win.destroy()

    tk.Button(win, text=t("save_and_start"), command=on_save, font=FONT).pack(pady=(0, 20))

    win.update_idletasks()
    w, h = win.winfo_width(), win.winfo_height()
    x = (win.winfo_screenwidth() - w) // 2
    y = (win.winfo_screenheight() - h) // 2
    win.geometry(f"+{x}+{y}")
    win.focus_force()

    win.mainloop()
    return result["key"]


def show_tutorial():
    steps = [
        {"title": t("tutorial_step1_title"), "text": t("tutorial_step1_text")},
        {"title": t("tutorial_step2_title"), "text": t("tutorial_step2_text")},
        {"title": t("tutorial_step3_title"), "text": t("tutorial_step3_text")},
        {"title": t("tutorial_step4_title"), "text": t("tutorial_step4_text")},
        {"title": t("tutorial_step5_title"), "text": t("tutorial_step5_text")},
    ]

    result = {"completed": False}

    win = tk.Tk()
    win.title(t("tutorial_title"))
    set_window_icon(win)
    win.resizable(False, False)

    FONT = ("Segoe UI", 10)
    current_step = [0]

    title_label = tk.Label(win, text="", font=("Segoe UI", 14, "bold"))
    title_label.pack(padx=30, pady=(25, 5))

    text_label = tk.Label(win, text="", font=FONT, wraplength=420, justify=tk.LEFT)
    text_label.pack(padx=30, pady=(0, 10), fill=tk.X)

    step_label = tk.Label(win, text="", font=("Segoe UI", 9), fg="gray")
    step_label.pack(pady=(0, 10))

    nav_frame = tk.Frame(win)
    nav_frame.pack(fill=tk.X, padx=20, pady=(0, 20))

    btn_skip = tk.Button(nav_frame, text=t("skip_tutorial"), font=FONT)
    btn_skip.pack(side=tk.LEFT)

    btn_next = tk.Button(nav_frame, text=t("next"), font=FONT)
    btn_next.pack(side=tk.RIGHT)

    btn_back = tk.Button(nav_frame, text=t("back"), font=FONT)
    btn_back.pack(side=tk.RIGHT, padx=(0, 5))

    def update_view():
        idx = current_step[0]
        title_label.config(text=steps[idx]["title"])
        text_label.config(text=steps[idx]["text"])
        step_label.config(text=t("step_x_of_y", current=idx + 1, total=len(steps)))
        btn_back.config(state=tk.NORMAL if idx > 0 else tk.DISABLED)
        btn_next.config(text=t("finish") if idx == len(steps) - 1 else t("next"))

    def on_next():
        if current_step[0] >= len(steps) - 1:
            result["completed"] = True
            win.destroy()
        else:
            current_step[0] += 1
            update_view()

    def on_back():
        if current_step[0] > 0:
            current_step[0] -= 1
            update_view()

    btn_next.config(command=on_next)
    btn_back.config(command=on_back)
    btn_skip.config(command=win.destroy)

    update_view()

    win.update_idletasks()
    w, h = win.winfo_width(), win.winfo_height()
    x = (win.winfo_screenwidth() - w) // 2
    y = (win.winfo_screenheight() - h) // 2
    win.geometry(f"+{x}+{y}")
    win.focus_force()

    win.mainloop()
    return result["completed"]


def show_language_selection():
    load_locale(DEFAULT_USER_LANG)

    win = tk.Tk()
    win.title("Translate Screenshot")
    set_window_icon(win)
    win.resizable(False, False)

    FONT = ("Segoe UI", 10)
    FONT_SMALL = ("Segoe UI", 9)

    title_label = tk.Label(win, text=t("select_languages_title"), font=("Segoe UI", 14, "bold"))
    title_label.pack(padx=30, pady=(20, 2))
    desc_label = tk.Label(win, text=t("select_languages_desc"), font=FONT, fg="gray")
    desc_label.pack(padx=30, pady=(0, 15))

    lang_labels = list(LANGUAGES.values())

    user_lang_label = tk.Label(win, text=t("your_language"), font=FONT)
    user_lang_label.pack(padx=20, anchor=tk.W)
    user_hint_label = tk.Label(win, text=t("your_language_hint"), font=FONT_SMALL, fg="gray", wraplength=380, justify=tk.LEFT)
    user_hint_label.pack(padx=20, anchor=tk.W)
    user_var = tk.StringVar(value=LANGUAGES.get(DEFAULT_USER_LANG))
    user_combo = ttk.Combobox(win, textvariable=user_var, values=lang_labels, state="readonly", width=40)
    user_combo.pack(padx=20, pady=(0, 10))

    target_lang_label = tk.Label(win, text=t("translate_to"), font=FONT)
    target_lang_label.pack(padx=20, anchor=tk.W)
    target_hint_label = tk.Label(win, text=t("translate_to_hint"), font=FONT_SMALL, fg="gray", wraplength=380, justify=tk.LEFT)
    target_hint_label.pack(padx=20, anchor=tk.W)
    target_var = tk.StringVar(value=LANGUAGES.get(DEFAULT_TARGET_LANG))
    target_combo = ttk.Combobox(win, textvariable=target_var, values=lang_labels, state="readonly", width=40)
    target_combo.pack(padx=20, pady=(0, 10))

    change_hint_label = tk.Label(win, text=t("languages_change_hint"), font=FONT_SMALL, fg="gray", wraplength=380, justify=tk.LEFT)
    change_hint_label.pack(padx=20, pady=(0, 5))

    continue_btn = tk.Button(win, text=t("continue"), font=FONT)
    continue_btn.pack(pady=(5, 20))

    def refresh_ui():
        title_label.config(text=t("select_languages_title"))
        desc_label.config(text=t("select_languages_desc"))
        user_lang_label.config(text=t("your_language"))
        user_hint_label.config(text=t("your_language_hint"))
        target_lang_label.config(text=t("translate_to"))
        target_hint_label.config(text=t("translate_to_hint"))
        change_hint_label.config(text=t("languages_change_hint"))
        continue_btn.config(text=t("continue"))

    def on_user_lang_change(*_):
        for k, v in LANGUAGES.items():
            if v == user_var.get():
                load_locale(k)
                refresh_ui()
                break

    user_combo.bind("<<ComboboxSelected>>", on_user_lang_change)

    def on_save():
        for k, v in LANGUAGES.items():
            if v == user_var.get():
                config["user_lang"] = k
            if v == target_var.get():
                config["target_lang"] = k
        save_config()
        load_locale(config["user_lang"])
        win.destroy()

    continue_btn.config(command=on_save)

    win.update_idletasks()
    w, h = win.winfo_width(), win.winfo_height()
    x = (win.winfo_screenwidth() - w) // 2
    y = (win.winfo_screenheight() - h) // 2
    win.geometry(f"+{x}+{y}")
    win.focus_force()

    win.mainloop()


def ensure_api_key() -> str:
    key = config.get("openai_api_key", "").strip()
    if key:
        return key

    show_language_selection()
    show_tutorial()

    key_result = show_first_run_config()
    if not key_result:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(t("error"), t("api_key_required"))
        root.destroy()
        sys.exit(1)
    return key_result


def show_config_window():
    show_main_window(initial_tab="settings")


def show_history():
    show_main_window(initial_tab="history")


def _build_settings_tab(settings_tab, win):
    PAD = {"padx": 15, "pady": (10, 5)}
    FONT = ("Segoe UI", 10)
    FONT_BOLD = ("Segoe UI", 10, "bold")
    FONT_SMALL = ("Segoe UI", 9)

    settings_canvas = tk.Canvas(settings_tab, highlightthickness=0, borderwidth=0)
    settings_scroll = tk.Scrollbar(settings_tab, orient=tk.VERTICAL, command=settings_canvas.yview)
    settings_scroll.pack(side=tk.RIGHT, fill=tk.Y)
    settings_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    settings_canvas.config(yscrollcommand=settings_scroll.set)

    settings_inner = tk.Frame(settings_canvas, highlightthickness=0)
    settings_canvas_window = settings_canvas.create_window((0, 0), window=settings_inner, anchor=tk.NW)

    def on_settings_canvas_configure(event):
        settings_canvas.itemconfig(settings_canvas_window, width=event.width)
        _relayout_fieldsets(event.width)
    settings_canvas.bind("<Configure>", on_settings_canvas_configure)

    _fieldsets = []
    GRID_BREAKPOINT = 1080

    def _relayout_fieldsets(width=None):
        if width is None:
            width = settings_canvas.winfo_width()
        for fs in _fieldsets:
            fs.grid_forget()
        if width >= GRID_BREAKPOINT:
            for i, fs in enumerate(_fieldsets):
                row = i // 2
                col = i % 2
                fs.grid(row=row, column=col, sticky="nsew", padx=8, pady=5)
            cols = 2
        else:
            for i, fs in enumerate(_fieldsets):
                fs.grid(row=i, column=0, sticky="nsew", padx=8, pady=5)
            cols = 1
        for c in range(cols):
            settings_inner.columnconfigure(c, weight=1, uniform="fs")
        if cols == 1:
            settings_inner.columnconfigure(1, weight=0, uniform="")
        settings_inner.update_idletasks()
        settings_canvas.config(scrollregion=settings_canvas.bbox("all"))

    def mask_api_key(key: str) -> str:
        if not key:
            return ""
        prefix = ""
        rest = key
        if key.startswith("sk-proj-"):
            prefix = "sk-proj-"
            rest = key[8:]
        if len(rest) <= 5:
            return prefix + rest
        return prefix + "*" * (len(rest) - 5) + rest[-5:]

    fs_api = tk.LabelFrame(settings_inner, text=t("provider_and_api"), font=FONT_BOLD)
    _fieldsets.append(fs_api)

    provider_row = tk.Frame(fs_api)
    provider_row.pack(padx=10, pady=(10, 5), fill=tk.X)
    tk.Label(provider_row, text=t("provider"), font=FONT).pack(side=tk.LEFT)
    provider_var = tk.StringVar(value=config.get("provider", DEFAULT_PROVIDER))
    provider_labels = list(PROVIDERS.values())
    display_var = tk.StringVar(value=PROVIDERS.get(provider_var.get(), provider_labels[0]))

    def on_provider_change(*_):
        for k, v in PROVIDERS.items():
            if v == display_var.get():
                provider_var.set(k)
                break

    display_var.trace_add("write", on_provider_change)
    provider_combo = ttk.Combobox(provider_row, textvariable=display_var, values=provider_labels, state="readonly", width=20)
    provider_combo.pack(side=tk.LEFT, padx=(5, 0))

    api_row = tk.Frame(fs_api)
    api_row.pack(padx=10, pady=(5, 5), fill=tk.X)
    tk.Label(api_row, text=t("current_key"), font=FONT).pack(side=tk.LEFT)
    current_key = config.get("openai_api_key", "")
    api_var = tk.StringVar(value=mask_api_key(current_key))
    api_entry = tk.Entry(api_row, textvariable=api_var, width=42, font=FONT)
    api_entry.pack(side=tk.LEFT, padx=(5, 0))

    def on_api_focus_in(event):
        if api_var.get() == mask_api_key(config.get("openai_api_key", "")):
            api_var.set("")

    def on_api_focus_out(event):
        if not api_var.get().strip():
            api_var.set(mask_api_key(config.get("openai_api_key", "")))

    api_entry.bind("<FocusIn>", on_api_focus_in)
    api_entry.bind("<FocusOut>", on_api_focus_out)

    model_frame = tk.Frame(fs_api)
    model_frame.pack(padx=10, pady=(5, 0), fill=tk.X)
    tk.Label(model_frame, text=t("model"), font=FONT).pack(side=tk.LEFT)
    model_var = tk.StringVar(value=config.get("model", DEFAULT_MODEL))
    tk.Entry(model_frame, textvariable=model_var, width=30, font=FONT).pack(side=tk.LEFT, padx=(5, 0))

    tk.Label(
        fs_api,
        text=t("model_warning"),
        font=FONT_SMALL, fg="gray",
    ).pack(padx=10, pady=(2, 5))

    def save_api_key():
        raw_key = api_var.get().strip()
        model_val = model_var.get().strip()
        prov_val = provider_var.get()
        changed = False
        if prov_val != config.get("provider"):
            config["provider"] = prov_val
            changed = True
        masked_current = mask_api_key(config.get("openai_api_key", ""))
        if raw_key and raw_key != masked_current:
            config["openai_api_key"] = raw_key
            changed = True
        if model_val and model_val != config.get("model"):
            config["model"] = model_val
            changed = True
        if changed:
            save_config()
            api_var.set(mask_api_key(config.get("openai_api_key", "")))
            messagebox.showinfo(t("success"), t("config_saved"), parent=win)

    tk.Button(fs_api, text=t("save"), command=save_api_key, font=FONT).pack(pady=(0, 10))

    fs_hotkey = tk.LabelFrame(settings_inner, text=t("hotkey_fieldset"), font=FONT_BOLD)
    _fieldsets.append(fs_hotkey)

    hotkey_row = tk.Frame(fs_hotkey)
    hotkey_row.pack(padx=10, pady=10, fill=tk.X)
    current_hk = config.get("hotkey", "")
    hotkey_display = current_hk.upper() if current_hk else t("no_hotkey")
    tk.Label(hotkey_row, text=t("current_hotkey", hotkey=hotkey_display), font=FONT).pack(side=tk.LEFT)

    def open_hotkey_modal():
        modal = tk.Toplevel(win)
        modal.title(t("change_hotkey_title"))
        modal.attributes("-topmost", True)
        set_window_icon(modal)
        modal.resizable(False, False)
        modal.geometry("380x180")
        modal.grab_set()

        modal.update_idletasks()
        sx = (modal.winfo_screenwidth() - 380) // 2
        sy = (modal.winfo_screenheight() - 180) // 2
        modal.geometry(f"+{sx}+{sy}")
        modal.focus_force()

        tk.Label(modal, text=t("press_new_hotkey"), font=FONT).pack(pady=(15, 5))
        modal_hotkey_var = tk.StringVar(value=t("waiting"))
        tk.Label(modal, textvariable=modal_hotkey_var, font=("Segoe UI", 14, "bold"), fg="#1e78dc").pack(pady=5)
        tk.Label(modal, text=t("remove_hotkey_hint"), font=FONT_SMALL, fg="gray").pack(pady=(0, 5))

        captured = {"combo": None, "hook": None}

        def on_keyboard_event(event):
            if event.event_type != "down":
                return
            name = event.name.lower()
            if name in ("delete", "backspace"):
                modal_hotkey_var.set(t("no_hotkey"))
                captured["combo"] = ""
                return
            modifiers = []
            if keyboard.is_pressed("ctrl"):
                modifiers.append("ctrl")
            if keyboard.is_pressed("shift"):
                modifiers.append("shift")
            if keyboard.is_pressed("alt"):
                modifiers.append("alt")
            if name not in ("ctrl", "left ctrl", "right ctrl", "shift", "left shift", "right shift",
                            "alt", "left alt", "right alt"):
                modifiers.append(name)
            if len(modifiers) >= 2:
                combo = "+".join(modifiers)
                modal_hotkey_var.set(combo.upper())
                captured["combo"] = combo

        captured["hook"] = keyboard.hook(on_keyboard_event)

        def save_modal_hotkey():
            if captured["hook"]:
                keyboard.unhook(captured["hook"])
            if captured["combo"] is None:
                modal.destroy()
                return
            old = config.get("hotkey", "")
            if old:
                unregister_hotkey()
            config["hotkey"] = captured["combo"]
            save_config()
            if captured["combo"]:
                register_hotkey()
            new_display = config["hotkey"].upper() if config["hotkey"] else t("no_hotkey")
            modal.destroy()

        def on_modal_close():
            if captured["hook"]:
                keyboard.unhook(captured["hook"])
            modal.destroy()

        modal.protocol("WM_DELETE_WINDOW", on_modal_close)

        modal.bind("<Key>", lambda e: None)
        tk.Button(modal, text=t("save"), command=save_modal_hotkey, font=FONT).pack(pady=5)

    tk.Button(hotkey_row, text=t("change"), command=open_hotkey_modal, font=FONT).pack(side=tk.RIGHT)

    hist_hotkey_row = tk.Frame(fs_hotkey)
    hist_hotkey_row.pack(padx=10, pady=(5, 10), fill=tk.X)
    current_hist_hk = config.get("history_hotkey", "")
    hist_hk_display = current_hist_hk.upper() if current_hist_hk else t("no_hotkey")
    tk.Label(hist_hotkey_row, text=t("history_hotkey_label", hotkey=hist_hk_display), font=FONT).pack(side=tk.LEFT)

    def open_history_hotkey_modal():
        modal = tk.Toplevel(win)
        modal.title(t("change_hotkey_title"))
        modal.attributes("-topmost", True)
        set_window_icon(modal)
        modal.resizable(False, False)
        modal.geometry("380x180")
        modal.grab_set()

        modal.update_idletasks()
        sx = (modal.winfo_screenwidth() - 380) // 2
        sy = (modal.winfo_screenheight() - 180) // 2
        modal.geometry(f"+{sx}+{sy}")
        modal.focus_force()

        tk.Label(modal, text=t("press_new_hotkey"), font=FONT).pack(pady=(15, 5))
        modal_hk_var = tk.StringVar(value=t("waiting"))
        tk.Label(modal, textvariable=modal_hk_var, font=("Segoe UI", 14, "bold"), fg="#1e78dc").pack(pady=5)
        tk.Label(modal, text=t("remove_hotkey_hint"), font=FONT_SMALL, fg="gray").pack(pady=(0, 5))

        captured = {"combo": None, "hook": None}

        def on_kb_event(event):
            if event.event_type != "down":
                return
            name = event.name.lower()
            if name in ("delete", "backspace"):
                modal_hk_var.set(t("no_hotkey"))
                captured["combo"] = ""
                return
            modifiers = []
            if keyboard.is_pressed("ctrl"):
                modifiers.append("ctrl")
            if keyboard.is_pressed("shift"):
                modifiers.append("shift")
            if keyboard.is_pressed("alt"):
                modifiers.append("alt")
            if name not in ("ctrl", "left ctrl", "right ctrl", "shift", "left shift", "right shift",
                            "alt", "left alt", "right alt"):
                modifiers.append(name)
            if len(modifiers) >= 2:
                combo = "+".join(modifiers)
                modal_hk_var.set(combo.upper())
                captured["combo"] = combo

        captured["hook"] = keyboard.hook(on_kb_event)

        def save_hist_hotkey():
            if captured["hook"]:
                keyboard.unhook(captured["hook"])
            if captured["combo"] is None:
                modal.destroy()
                return
            unregister_hotkey()
            config["history_hotkey"] = captured["combo"]
            save_config()
            register_hotkey()
            modal.destroy()

        def on_close():
            if captured["hook"]:
                keyboard.unhook(captured["hook"])
            modal.destroy()

        modal.protocol("WM_DELETE_WINDOW", on_close)
        modal.bind("<Key>", lambda e: None)
        tk.Button(modal, text=t("save"), command=save_hist_hotkey, font=FONT).pack(pady=5)

    tk.Button(hist_hotkey_row, text=t("change"), command=open_history_hotkey_modal, font=FONT).pack(side=tk.RIGHT)

    fs_hist = tk.LabelFrame(settings_inner, text=t("history_fieldset"), font=FONT_BOLD)
    _fieldsets.append(fs_hist)

    row_frame = tk.Frame(fs_hist)
    row_frame.pack(padx=10, pady=(10, 0), fill=tk.X)
    tk.Label(row_frame, text=t("max_items"), font=FONT).pack(side=tk.LEFT)
    max_var = tk.StringVar(value=str(config.get("max_history", 2000)))
    tk.Entry(row_frame, textvariable=max_var, width=8, font=FONT).pack(side=tk.LEFT, padx=(5, 10))
    tk.Label(row_frame, text=t("max_items_hint"), font=FONT_SMALL, fg="gray").pack(side=tk.LEFT)

    def save_max_history():
        try:
            val = int(max_var.get().strip())
        except ValueError:
            messagebox.showerror(t("error"), t("invalid_number"), parent=win)
            return
        if val < -1:
            messagebox.showerror(t("error"), t("invalid_max_history"), parent=win)
            return
        config["max_history"] = val
        save_config()
        messagebox.showinfo(t("success"), t("history_config_saved"), parent=win)

    def on_clear_history():
        if messagebox.askyesno(t("confirm"), t("clear_history_confirm"), parent=win):
            clear_history()
            messagebox.showinfo(t("success"), t("history_cleared"), parent=win)

    def on_open_history_files():
        history_path = get_history_path()
        if os.path.exists(history_path):
            os.startfile(history_path)
        os.startfile(get_images_dir())

    btn_frame = tk.Frame(fs_hist)
    btn_frame.pack(pady=(5, 10))
    tk.Button(btn_frame, text=t("save"), command=save_max_history, font=FONT).pack(side=tk.LEFT, padx=5)
    tk.Button(btn_frame, text=t("clear_history"), command=on_clear_history, font=FONT, fg="red").pack(side=tk.LEFT, padx=5)
    tk.Button(btn_frame, text=t("view_files"), command=on_open_history_files, font=FONT).pack(side=tk.LEFT, padx=5)

    fs_logs = tk.LabelFrame(settings_inner, text=t("logs_fieldset"), font=FONT_BOLD)
    _fieldsets.append(fs_logs)

    log_row = tk.Frame(fs_logs)
    log_row.pack(padx=10, pady=10, fill=tk.X)
    tk.Label(log_row, text=LOG_FILE, font=FONT_SMALL, fg="gray").pack(side=tk.LEFT, fill=tk.X, expand=True)

    def open_log_file():
        if os.path.exists(LOG_FILE):
            os.startfile(LOG_FILE)

    tk.Button(log_row, text=t("view_logs"), command=open_log_file, font=FONT).pack(side=tk.RIGHT, padx=(10, 0))

    fs_startup = tk.LabelFrame(settings_inner, text=t("startup_fieldset"), font=FONT_BOLD)
    _fieldsets.append(fs_startup)

    startup_var = tk.BooleanVar(value=config.get("startup_with_windows", True))

    startup_row = tk.Frame(fs_startup)
    startup_row.pack(padx=10, pady=10, fill=tk.X)
    tk.Checkbutton(startup_row, text=t("startup_with_windows"), variable=startup_var, font=FONT).pack(side=tk.LEFT)

    def save_startup():
        config["startup_with_windows"] = startup_var.get()
        save_config()
        sync_startup_with_config()
        messagebox.showinfo(t("success"), t("startup_saved"), parent=win)

    tk.Button(startup_row, text=t("save"), command=save_startup, font=FONT).pack(side=tk.RIGHT)

    _relayout_fieldsets()


def clear_clipboard():
    try:
        result = subprocess.run(
            ["powershell", "-Command", "Set-Clipboard -Value $null"],
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode != 0:
            log.error(f"Clear clipboard failed (exit {result.returncode}). stderr: {result.stderr.strip()}")
    except Exception as e:
        log.error(f"Failed to clear clipboard: {e}")


def capture_screenshot():
    clear_clipboard()
    keyboard.send("windows+shift+s")

    for _ in range(120):
        time.sleep(0.5)
        img = ImageGrab.grabclipboard()
        if img is not None:
            return img
    return None


def translate_image(image_path: str) -> str:
    with open(image_path, "rb") as f:
        image_b64 = base64.b64encode(f.read()).decode("utf-8")

    provider = config.get("provider", DEFAULT_PROVIDER)

    if provider == "openai":
        llm = ChatOpenAI(
            model=config["model"],
            max_tokens=4096,
            api_key=config["openai_api_key"],
        )
    else:
        return f"Error: provider '{provider}' not supported."

    message = HumanMessage(
        content=[
            {"type": "text", "text": build_prompt()},
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{image_b64}"},
            },
        ]
    )

    try:
        response = llm.invoke([message])
    except Exception as e:
        error_detail = str(e)
        error_lower = error_detail.lower()
        if "auth" in error_lower or "api key" in error_lower or "401" in error_lower or "invalid" in error_lower:
            new_key = prompt_api_key_on_error(error_detail)
            if not new_key:
                return "Error: API key not provided."
            if provider == "openai":
                llm = ChatOpenAI(
                    model=config["model"],
                    max_tokens=4096,
                    api_key=config["openai_api_key"],
                )
            try:
                response = llm.invoke([message])
            except Exception as retry_err:
                return f"Translation error: {retry_err}"
        else:
            return f"Translation error: {e}"

    return response.content.strip()


_capturing = threading.Lock()


def _process_translation():
    if not _capturing.acquire(blocking=False):
        log.info("Capture already in progress, ignoring.")
        return

    try:
        log.info("Screen capture started.")
        img = capture_screenshot()
        if img is None:
            log.warning("No image captured (timeout or cancelled).")
            return

        filename = f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.png"
        image_path = os.path.join(get_images_dir(), filename)
        img.save(image_path, "PNG")
        log.info(f"Image saved: {image_path}")
    finally:
        _capturing.release()

    log.info("Sending image for translation...")
    translated_text = translate_image(image_path)

    if not translated_text.startswith("Error") and not translated_text.startswith("Translation error"):
        save_history_entry(filename, translated_text)
        last_translation["text"] = translated_text
        log.info(f"Translation completed ({len(translated_text)} chars).")
        show_notification(t("notification_done_title"), t("notification_done_msg"))
    else:
        log.error(f"Translation error: {translated_text}")
        show_notification(t("notification_error_title"), translated_text)


_hotkey_hook = {"ref": None}
_pressed_keys = set()


def _parse_hotkey_parts(hotkey_str: str) -> set:
    return set(p.strip().lower() for p in hotkey_str.split("+") if p.strip())


_KEY_ALIASES = {
    "left ctrl": "ctrl", "right ctrl": "ctrl",
    "left shift": "shift", "right shift": "shift",
    "left alt": "alt", "right alt": "alt",
}


def _normalize_key_name(name: str) -> str:
    return _KEY_ALIASES.get(name.lower(), name.lower())


def _on_global_key(event):
    name = _normalize_key_name(event.name)

    if event.event_type == "down":
        _pressed_keys.add(name)

        hk = config.get("hotkey", "")
        if hk:
            parts = _parse_hotkey_parts(hk)
            if parts and parts.issubset(_pressed_keys):
                _pressed_keys.clear()
                on_hotkey()
                return

        hk2 = config.get("history_hotkey", "")
        if hk2:
            parts2 = _parse_hotkey_parts(hk2)
            if parts2 and parts2.issubset(_pressed_keys):
                _pressed_keys.clear()
                on_history_hotkey()
                return

    elif event.event_type == "up":
        _pressed_keys.discard(name)


def register_hotkey():
    if _hotkey_hook["ref"]:
        keyboard.unhook(_hotkey_hook["ref"])
        _hotkey_hook["ref"] = None
    hk = config.get("hotkey", "")
    hk2 = config.get("history_hotkey", "")
    if hk or hk2:
        _pressed_keys.clear()
        _hotkey_hook["ref"] = keyboard.hook(_on_global_key)
        if hk:
            log.info(f"Capture hotkey registered: {hk}")
        if hk2:
            log.info(f"History hotkey registered: {hk2}")


def unregister_hotkey():
    if _hotkey_hook["ref"]:
        keyboard.unhook(_hotkey_hook["ref"])
        _hotkey_hook["ref"] = None
    _pressed_keys.clear()


def on_hotkey():
    threading.Thread(target=_process_translation, daemon=True).start()


def on_history_hotkey():
    threading.Thread(target=show_history, daemon=True).start()


def on_tray_click(icon, item):
    threading.Thread(target=_process_translation, daemon=True).start()


def on_icon_click(icon, item):
    threading.Thread(target=show_history, daemon=True).start()


def on_configure(icon, item):
    threading.Thread(target=show_config_window, daemon=True).start()


def on_quit(icon, item):
    unregister_hotkey()
    keyboard.unhook_all()
    icon.stop()
    os._exit(0)


def get_capture_label():
    hk = config.get("hotkey", "")
    suffix = f"    {hk.upper()}" if hk else ""
    return f"{t('tray_capture')}{suffix}"


def setup_tray():
    log.info(f"Starting Translate Screenshot. Logs at: {LOG_FILE}")
    load_config()
    load_locale(config.get("user_lang", DEFAULT_USER_LANG))
    sync_startup_with_config()
    log.info(f"Config loaded. Provider: {config.get('provider')}, Model: {config.get('model')}, Language: {config.get('user_lang')}")
    ensure_api_key()

    hk = config.get("hotkey", "")
    hk2 = config.get("history_hotkey", "")
    if hk or hk2:
        register_hotkey()

    icon = pystray.Icon(
        name="TranslateScreenshot",
        icon=create_tray_icon(),
        title="Translate Screenshot",
        menu=pystray.Menu(
            pystray.MenuItem(lambda _: t("tray_last_translation"), on_icon_click, default=True),
            pystray.MenuItem(lambda _: get_capture_label(), on_tray_click),
            pystray.MenuItem(lambda _: t("tray_config"), on_configure),
            pystray.MenuItem(lambda _: t("tray_quit"), on_quit),
        ),
    )

    log.info("Tray icon active. Waiting for interactions.")
    icon.run()


if __name__ == "__main__":
    setup_tray()