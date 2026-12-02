"""小賈維斯 一鍵安裝程式。build.ps1 用 PyInstaller 打包成單一 exe，程式檔案放在內附的 payload.zip。

  LocalChat-Setup-x.y.z.exe                 顯示安裝視窗，按「安裝」即可
  LocalChat-Setup-x.y.z.exe --silent [--dir 路徑] [--no-desktop] [--no-launch]
                                            不顯示視窗直接安裝（結束代碼 0 代表成功）

安裝到使用者自己的資料夾（預設 %LOCALAPPDATA%\\Programs\\LocalChat），不需要系統管理員權限。
已經裝過時會更新程式，保留下載的模型（models）與個人資料（data）。
"""
import json
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

if getattr(sys, "frozen", False):
    BUNDLE = Path(sys._MEIPASS)
else:                                       # 開發時直接跑：用 build 產生的 payload
    BUNDLE = Path(__file__).resolve().parent.parent / "build" / "installer"
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import installinfo as info  # noqa: E402

META = json.loads((BUNDLE / "meta.json").read_text("utf-8"))
PAYLOAD = BUNDLE / "payload.zip"
MODELS_GB = META.get("models_gb", 4.2)


class Failed(Exception):
    pass


def install(target: Path, desktop: bool, progress=lambda done, total, text: None):
    """解壓縮、建捷徑、登記。target 是安裝資料夾。"""
    if info.in_use(target):
        raise Failed(f"{info.APP_NAME}正在執行，請先關閉它再安裝。")
    with zipfile.ZipFile(PAYLOAD) as z:
        members = [m for m in z.infolist() if not m.is_dir()]
        total = sum(m.file_size for m in members)
        top = sorted({Path(m.filename).parts[1] for m in members})        # payload 裡是 LocalChat/...
        free = shutil.disk_usage(target.anchor if target.anchor else ".").free
        need = total + (0 if (target / "models").exists() else int(MODELS_GB * 1e9))
        if free < need:
            raise Failed(f"磁碟空間不足：需要約 {need / 1e9:.1f} GB（含第一次啟動要下載的模型），"
                         f"目前只剩 {free / 1e9:.1f} GB。")
        target.mkdir(parents=True, exist_ok=True)
        progress(0, total, "移除舊版程式……")
        old_items = info.read_manifest(target).get("items") or []
        for name in sorted(set(top) | set(old_items)):  # 舊版的程式檔案先刪掉，免得留下用不到的舊檔
            if name in info.KEEP:
                continue
            old = target / name
            if name == "skills" and old.is_dir():       # 使用者自己加的技能保留，只換掉內附的
                payload_skills = {Path(m.filename).parts[2] for m in members
                                  if len(Path(m.filename).parts) > 3 and Path(m.filename).parts[1] == "skills"}
                for sub in payload_skills:
                    shutil.rmtree(old / sub, ignore_errors=True)
            elif old.is_dir():
                shutil.rmtree(old)
            elif old.exists():
                old.unlink()
        done = 0
        for m in members:
            rel = Path(*Path(m.filename).parts[1:])
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
            done += m.file_size
            progress(done, total, f"安裝中……{rel}")
    info.write_manifest(target, {"version": META["version"], "items": top})
    progress(total, total, "建立捷徑……")
    exe = target / info.EXE
    links = info.shortcut_paths()
    info.make_shortcut(links["start"], exe, f"{info.APP_NAME} 本機 AI 語音助理")
    if desktop:
        info.make_shortcut(links["desktop"], exe, f"{info.APP_NAME} 本機 AI 語音助理")
    info.register(target, META["version"], total)


def launch(target: Path):
    subprocess.Popen([str(target / info.EXE)], cwd=str(target), close_fds=True,
                     creationflags=0x00000008 | 0x00000200)     # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def silent(argv: list[str]) -> int:
    target = Path(argv[argv.index("--dir") + 1]) if "--dir" in argv else (info.registered_dir() or info.default_dir())
    try:
        install(target, desktop="--no-desktop" not in argv)
    except Failed as e:
        print(e, file=sys.stderr)
        return 2
    if "--no-launch" not in argv:
        launch(target)
    return 0


def gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(f"安裝 {info.APP_NAME} {META['version']}")
    root.resizable(False, False)
    font = ("Microsoft JhengHei UI", 10)
    root.option_add("*Font", font)
    pad = {"padx": 18}
    existing = info.registered_dir()
    target = tk.StringVar(value=str(existing or info.default_dir()))
    desktop = tk.BooleanVar(value=True)
    start_after = tk.BooleanVar(value=True)

    tk.Label(root, text=f"{info.APP_NAME}　本機 AI 語音助理", font=("Microsoft JhengHei UI", 15, "bold")).pack(
        anchor="w", pady=(16, 4), **pad)
    note = (f"安裝後第一次啟動會選擇並下載開源模型（最多約 {MODELS_GB:.1f} GB；沒有顯示卡建議選較小的 2B），"
            "之後對話都在這台電腦上執行。")
    if existing:
        note += "\n已經安裝過：這次會更新程式，下載的模型與你的資料（設定、記憶、使用者與聲紋）都會保留。"
    tk.Label(root, text=note, justify="left", wraplength=520).pack(anchor="w", pady=(0, 10), **pad)

    row = tk.Frame(root)
    row.pack(fill="x", **pad)
    tk.Label(row, text="安裝位置").pack(side="left")
    entry = tk.Entry(row, textvariable=target, width=48)
    entry.pack(side="left", padx=8, fill="x", expand=True)

    def browse():
        picked = filedialog.askdirectory(initialdir=target.get(), title="選擇安裝位置")
        if picked:
            path = Path(picked)
            target.set(str(path if path.name.lower() == "localchat" else path / "LocalChat"))

    change = tk.Button(row, text="變更…", command=browse)
    change.pack(side="left")
    tk.Checkbutton(root, text="在桌面建立捷徑", variable=desktop).pack(anchor="w", pady=(8, 0), **pad)
    tk.Checkbutton(root, text="安裝完成後啟動", variable=start_after).pack(anchor="w", **pad)
    bar = ttk.Progressbar(root, length=520, maximum=1000)
    bar.pack(fill="x", pady=(12, 4), **pad)
    status = tk.Label(root, text=f"需要空間：程式約 {META['size'] / 1e6:.0f} MB＋模型約 {MODELS_GB:.1f} GB",
                      fg="#666666", anchor="w")
    status.pack(fill="x", **pad)
    buttons = tk.Frame(root)
    buttons.pack(fill="x", pady=(10, 16), **pad)
    go = tk.Button(buttons, text="安裝", width=12, default="active")
    cancel = tk.Button(buttons, text="取消", width=10, command=root.destroy)
    cancel.pack(side="right")
    go.pack(side="right", padx=8)

    def report(done, total, text):
        root.after(0, lambda: (bar.configure(value=1000 * done / max(total, 1)), status.configure(text=text[:70])))

    def finished(error):
        if error:
            messagebox.showerror(f"安裝 {info.APP_NAME}", error)
            for w in (go, cancel, entry, change):
                w.configure(state="normal")
            status.configure(text="安裝沒有完成，可以再按一次「安裝」。")
            return
        folder = Path(target.get())
        if start_after.get():
            launch(folder)
            root.destroy()
            return
        status.configure(text=f"安裝完成：{folder}")
        go.configure(text="完成", state="normal", command=root.destroy)
        cancel.pack_forget()

    def work(folder: Path, make_desktop: bool):
        error = None
        try:
            install(folder, make_desktop, report)
        except Failed as e:
            error = str(e)
        except Exception as e:              # 權限不足、檔案被占用等
            error = f"安裝失敗：{e}"
        root.after(0, lambda: finished(error))

    def start():
        folder = Path(target.get().strip())
        if not folder.is_absolute():
            messagebox.showerror(f"安裝 {info.APP_NAME}", "請輸入完整的安裝位置，例如 D:\\LocalChat")
            return
        for w in (go, cancel, entry, change):
            w.configure(state="disabled")
        threading.Thread(target=work, args=(folder, desktop.get()), daemon=True).start()

    go.configure(command=start)
    root.bind("<Return>", lambda _e: start() if str(go["state"]) == "normal" and go["text"] == "安裝" else None)
    root.update_idletasks()
    x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
    y = (root.winfo_screenheight() - root.winfo_reqheight()) // 3
    root.geometry(f"+{x}+{y}")
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(silent(sys.argv) if "--silent" in sys.argv else gui())
