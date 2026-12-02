"""移除程式：LocalChat.exe --uninstall（Windows「應用程式」清單的「解除安裝」會執行這個）。

可以選擇要不要一併刪除下載的模型與個人資料。程式本身的檔案正在使用中，
所以交給一個背景 PowerShell 等本程式結束後再刪。
"""
import csv
import io
import os
import shutil
import subprocess

from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from . import installinfo as info
from .paths import DATA, MODELS, ROOT


def _size(path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0


def _others_running() -> bool:
    """除了這個移除程式本身，還有沒有別的 LocalChat.exe 在執行。"""
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {info.EXE}", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, creationflags=info.NO_WINDOW).stdout
    pids = [int(row[1]) for row in csv.reader(io.StringIO(out)) if len(row) > 1 and row[1].isdigit()]
    return any(pid != os.getpid() for pid in pids)


class UninstallDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"移除{info.APP_NAME}")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(QLabel(f"要從這台電腦移除{info.APP_NAME}嗎？\n位置：{ROOT}"))
        gb = _size(MODELS) / 1e9
        self.models = QCheckBox(f"一併刪除下載的模型（{gb:.1f} GB，之後重新安裝要再下載）")
        self.models.setChecked(True)
        self.data = QCheckBox("一併刪除個人資料（設定、記憶、使用者與聲紋）")
        self.data.setChecked(True)
        lay.addWidget(self.models)
        lay.addWidget(self.data)
        row = QHBoxLayout()
        row.addStretch(1)
        go = QPushButton("移除")
        go.clicked.connect(self.accept)
        cancel = QPushButton("取消")
        cancel.setDefault(True)
        cancel.clicked.connect(self.reject)
        row.addWidget(go)
        row.addWidget(cancel)
        lay.addLayout(row)


def remove(delete_models: bool, delete_data: bool) -> list[str]:
    """移除捷徑、登記與檔案。回傳沒刪掉的項目（通常是被別的程式開著）。"""
    failed = []
    exe = ROOT / info.EXE
    for link in info.shortcut_paths().values():
        if link.exists():                   # 只刪指向這一份的捷徑
            info.powershell(f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({info._quote(link)});"
                            f"if ($s.TargetPath -eq {info._quote(exe)}) {{ Remove-Item -LiteralPath {info._quote(link)} }}")
    info.unregister(ROOT)
    for folder, wanted in ((MODELS, delete_models), (DATA, delete_data)):
        if wanted:
            shutil.rmtree(folder, ignore_errors=True)
            if folder.exists():
                failed.append(folder.name)
    # 程式檔案（含正在執行的 LocalChat.exe）等本程式結束後再刪
    items = info.read_manifest(ROOT).get("items") or [info.EXE, "_internal", "engine", "skills", "web", "certs", "README.md"]
    targets = [ROOT / name for name in items + [info.MANIFEST] if name not in info.KEEP]
    removal = "; ".join(f"Remove-Item -LiteralPath {info._quote(t)} -Recurse -Force -ErrorAction SilentlyContinue"
                        for t in targets)
    info.powershell(
        f"Wait-Process -Id {os.getpid()} -Timeout 30 -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 500;"
        f"{removal};"
        # 資料夾空了（模型與資料也刪了）就連資料夾一起刪
        f"if (-not (Get-ChildItem -LiteralPath {info._quote(ROOT)} -Force -ErrorAction SilentlyContinue)) "
        f"{{ Remove-Item -LiteralPath {info._quote(ROOT)} -Force -ErrorAction SilentlyContinue }}",
        wait=False)
    return failed


def run() -> int:
    if _others_running():
        QMessageBox.warning(None, f"移除{info.APP_NAME}", f"{info.APP_NAME}正在執行，請先關閉它再移除。")
        return 1
    dialog = UninstallDialog()
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return 0
    failed = remove(dialog.models.isChecked(), dialog.data.isChecked())
    kept = [n for n, box in (("模型", dialog.models), ("個人資料", dialog.data)) if not box.isChecked()]
    text = f"{info.APP_NAME}已移除。"
    if kept:
        text += f"\n保留了{'與'.join(kept)}，在 {ROOT}。"
    if failed:
        text += f"\n有些檔案正在使用中沒有刪掉：{'、'.join(failed)}。"
    QMessageBox.information(None, f"移除{info.APP_NAME}", text)
    return 0
