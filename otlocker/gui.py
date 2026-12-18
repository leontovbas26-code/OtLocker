"""Tkinter GUI for inventory and narrowly allowlisted value deletion."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .categories import CATEGORIES, CATEGORY_DESCRIPTIONS
from .deletion import (
    DeletionResult,
    default_journal_path,
    delete_entry,
    get_deletion_target,
)
from .exporters import export_report
from .models import Entry, ScanReport
from .scanner import scan


class OtLockerApp(tk.Tk):
    def __init__(self, scan_function=scan, delete_function=delete_entry) -> None:
        super().__init__()
        self.title("OtLocker — автозагрузка Windows")
        self.geometry("1440x900")
        self.minsize(980, 650)
        self.scan_function = scan_function
        self.delete_function = delete_function
        self.report: ScanReport | None = None
        self.visible_entries: list[Entry] = []
        self.category_ids: list[str] = []
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.scanning = False
        self.deleting = False
        self.search_var = tk.StringVar()
        self.status_var = tk.StringVar(
            value="Готово. Удаление доступно только для HKCU Run/RunOnce."
        )
        self.description_var = tk.StringVar()

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.search_var.trace_add("write", lambda *_: self._refresh_table())
        self.after(150, self._poll_events)
        self.after(250, self.refresh)

    def _build_ui(self) -> None:
        toolbar = ttk.Frame(self, padding=(8, 8, 8, 4))
        toolbar.pack(fill="x")
        self.refresh_button = ttk.Button(toolbar, text="Обновить", command=self.refresh)
        self.refresh_button.pack(side="left")
        self.delete_button = ttk.Button(
            toolbar,
            text="Удалить значение…",
            command=self._delete_selected,
            state="disabled",
        )
        self.delete_button.pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Экспорт JSON", command=lambda: self._export("json")).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(toolbar, text="Экспорт CSV", command=lambda: self._export("csv")).pack(
            side="left", padx=(8, 0)
        )
        ttk.Label(toolbar, text="Поиск:").pack(side="left", padx=(20, 4))
        ttk.Entry(toolbar, textvariable=self.search_var, width=34).pack(side="left")
        ttk.Label(
            toolbar,
            text="Удаление с backup: только HKCU Run / RunOnce",
            foreground="#8a5a00",
        ).pack(side="right")

        self.outer = ttk.Notebook(self)
        self.outer.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        self.autostart_tab = ttk.Frame(self.outer)
        self.outer.add(self.autostart_tab, text="Автозагрузка")
        self.info_tab = ttk.Frame(self.outer)
        self.outer.add(self.info_tab, text="Ошибки и ограничения")

        pane = ttk.Panedwindow(self.autostart_tab, orient="horizontal")
        pane.pack(fill="both", expand=True, padx=4, pady=4)
        left = ttk.Frame(pane, width=260)
        right = ttk.Frame(pane)
        pane.add(left, weight=0)
        pane.add(right, weight=1)

        ttk.Label(left, text="Категории", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=4, pady=(4, 4)
        )
        self.category_list = tk.Listbox(left, exportselection=False, width=34)
        self.category_list.pack(fill="both", expand=True, padx=4)
        self.category_list.bind("<<ListboxSelect>>", self._category_selected)

        ttk.Label(
            right,
            textvariable=self.description_var,
            wraplength=1000,
            foreground="#444444",
        ).pack(anchor="w", padx=4, pady=(4, 4))
        table_frame = ttk.Frame(right)
        table_frame.pack(fill="both", expand=True, padx=4)
        columns = ("name", "command", "location", "status", "details")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        headings = {
            "name": "Имя",
            "command": "Команда / объект",
            "location": "Расположение",
            "status": "Состояние",
            "details": "Подробности",
        }
        widths = {"name": 220, "command": 420, "location": 420, "status": 150, "details": 360}
        for column in columns:
            self.tree.heading(column, text=headings[column])
            self.tree.column(column, width=widths[column], minwidth=70, stretch=True)
        vertical = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._entry_selected)

        ttk.Label(right, text="Полная запись (текст, не команда к выполнению):").pack(
            anchor="w", padx=4, pady=(6, 0)
        )
        self.detail_text = tk.Text(right, height=9, wrap="word", state="disabled")
        self.detail_text.pack(fill="x", padx=4, pady=(2, 4))

        self.info_text = tk.Text(self.info_tab, wrap="word", state="disabled")
        self.info_text.pack(fill="both", expand=True, padx=8, pady=8)
        ttk.Label(self, textvariable=self.status_var, relief="sunken", anchor="w").pack(
            fill="x", side="bottom"
        )

    def refresh(self) -> None:
        if self.scanning or self.deleting:
            return
        self.scanning = True
        self.refresh_button.configure(state="disabled")
        self._update_delete_button()
        self.status_var.set("Сканирование… изменения системы не выполняются")
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self) -> None:
        try:
            report = self.scan_function()
        except Exception as exc:
            self.events.put(("error", exc))
        else:
            self.events.put(("report", report))

    def _delete_worker(self, entry: Entry, backup_path: str) -> None:
        try:
            result = self.delete_function(entry, backup_path)
        except Exception as exc:
            self.events.put(("delete_error", exc))
        else:
            self.events.put(("deleted", result))

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "report":
                    self.scanning = False
                    self.refresh_button.configure(state="normal")
                    self._apply_report(payload)  # type: ignore[arg-type]
                elif kind == "error":
                    self.scanning = False
                    self.refresh_button.configure(state="normal")
                    self._update_delete_button()
                    self.status_var.set("Ошибка сканирования")
                    messagebox.showerror("OtLocker", str(payload))
                elif kind == "deleted":
                    self._deletion_finished(payload)  # type: ignore[arg-type]
                elif kind == "delete_error":
                    self._deletion_finished(None, payload)  # type: ignore[arg-type]
        except queue.Empty:
            pass
        self.after(200, self._poll_events)

    def _apply_report(self, report: ScanReport) -> None:
        self.report = report
        counts = {category.id: 0 for category in CATEGORIES}
        for entry in report.entries:
            counts[entry.category] = counts.get(entry.category, 0) + 1
        self.category_ids = [category.id for category in CATEGORIES]
        self.category_list.delete(0, "end")
        for category in CATEGORIES:
            self.category_list.insert(
                "end", f"{category.title} ({counts.get(category.id, 0)})"
            )
        self.category_list.selection_set(0)
        self._category_selected()
        self._set_info_text(report)
        self.status_var.set(
            f"Записей: {len(report.entries)}; ошибок/предупреждений: {len(report.issues)}; "
            "сканирование: только чтение"
        )

    def _selected_category(self) -> str:
        selection = self.category_list.curselection()
        if not selection:
            return self.category_ids[0] if self.category_ids else "run"
        index = selection[0]
        return self.category_ids[index] if index < len(self.category_ids) else "run"

    def _category_selected(self, _event=None) -> None:
        category = self._selected_category()
        self.description_var.set(CATEGORY_DESCRIPTIONS.get(category, ""))
        self._refresh_table()

    def _refresh_table(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.visible_entries = []
        self._update_delete_button()
        if self.report is None:
            return
        category = self._selected_category()
        needle = self.search_var.get().casefold().strip()
        for entry in self.report.entries:
            if entry.category != category:
                continue
            haystack = " ".join(
                (entry.name, entry.command, entry.location, entry.status, entry.details)
            ).casefold()
            if needle and needle not in haystack:
                continue
            self.visible_entries.append(entry)
            self.tree.insert(
                "",
                "end",
                values=(entry.name, entry.command, entry.location, entry.status, entry.details),
            )
        self._set_detail_text("")
        self._update_delete_button()

    def _selected_entry(self) -> Entry | None:
        selection = self.tree.selection()
        if not selection:
            return None
        index = int(self.tree.index(selection[0]))
        if index >= len(self.visible_entries):
            return None
        return self.visible_entries[index]

    def _entry_selected(self, _event=None) -> None:
        entry = self._selected_entry()
        if entry is None:
            self._set_detail_text("")
        else:
            self._set_detail_text(
                json.dumps(entry.to_dict(), ensure_ascii=False, indent=2)
            )
        self._update_delete_button()

    def _update_delete_button(self) -> None:
        entry = self._selected_entry()
        allowed = entry is not None and get_deletion_target(entry) is not None
        state = (
            "normal"
            if allowed and not self.scanning and not self.deleting
            else "disabled"
        )
        self.delete_button.configure(state=state)

    def _set_detail_text(self, text: str) -> None:
        self.detail_text.configure(state="normal")
        self.detail_text.delete("1.0", "end")
        self.detail_text.insert("1.0", text)
        self.detail_text.configure(state="disabled")

    def _set_info_text(self, report: ScanReport) -> None:
        lines = ["ОШИБКИ И ПРЕДУПРЕЖДЕНИЯ", ""]
        if report.issues:
            lines.extend(
                f"[{issue.severity}] [{issue.category}] {issue.message}"
                for issue in report.issues
            )
        else:
            lines.append("Ошибок доступа не зарегистрировано.")
        lines.extend(("", "ОГРАНИЧЕНИЯ СКАНИРОВАНИЯ", ""))
        lines.extend(f"• {item}" for item in report.limitations)
        lines.extend(
            (
                "",
                "OtLocker не определяет вредоносность по одному факту наличия записи. "
                "Не удаляйте системные элементы только потому, что они здесь показаны.",
                "",
                "УДАЛЕНИЕ В GUI",
                "Разрешены только отдельные значения в HKCU\\Software\\Microsoft\\Windows\\"
                "CurrentVersion\\Run и ...\\RunOnce. RunEx, RunServices, RunOnceEx, HKLM, "
                "Winlogon, BootExecute и все остальные источники остаются read-only.",
                "Перед удалением нужны новый JSON backup и подтверждение. Операция записывается "
                "в JSONL-журнал. CLI не имеет функции удаления.",
            )
        )
        self.info_text.configure(state="normal")
        self.info_text.delete("1.0", "end")
        self.info_text.insert("1.0", "\n".join(lines))
        self.info_text.configure(state="disabled")

    def _delete_selected(self) -> None:
        if self.scanning or self.deleting:
            return
        entry = self._selected_entry()
        target = get_deletion_target(entry) if entry is not None else None
        if entry is None or target is None:
            messagebox.showinfo(
                "OtLocker — удаление",
                "Выберите значение в HKCU\\...\\CurrentVersion\\Run или "
                "HKCU\\...\\CurrentVersion\\RunOnce. Для остальных записей "
                "удаление недоступно.",
            )
            return

        journal = default_journal_path()
        filename = filedialog.asksaveasfilename(
            title="Сохранить резервную копию перед удалением",
            defaultextension=".json",
            filetypes=[("JSON backup", "*.json")],
            initialfile=datetime.now().strftime("otlocker-backup-%Y%m%d-%H%M%S.json"),
        )
        if not filename:
            return
        if Path(filename).exists():
            messagebox.showerror(
                "OtLocker — удаление",
                "Файл резервной копии уже существует. Выберите новое имя; "
                "существующие backup перезаписываться не будут.",
            )
            return

        command = entry.command
        if len(command) > 1200:
            command = command[:1200] + "…"
        confirmed = messagebox.askyesno(
            "Подтвердите удаление значения",
            "Будет удалено значение реестра, а не только строка из таблицы:\n\n"
            f"Раздел: {target.location}\n"
            f"Имя значения: {target.display_name}\n"
            f"Данные: {command}\n\n"
            f"Сначала будет создан новый backup:\n{filename}\n\n"
            f"Журнал операции:\n{journal}\n\n"
            "Если значение изменилось после сканирования, удаление будет отменено. "
            "Продолжить?",
            icon="warning",
        )
        if not confirmed:
            return

        self.deleting = True
        self.refresh_button.configure(state="disabled")
        self._update_delete_button()
        self.status_var.set("Создание backup, проверка значения и удаление…")
        threading.Thread(
            target=self._delete_worker,
            args=(entry, filename),
            daemon=True,
        ).start()

    def _deletion_finished(
        self, result: DeletionResult | None, error: object | None = None
    ) -> None:
        self.deleting = False
        self.refresh_button.configure(state="normal")
        self._update_delete_button()
        if error is not None:
            self.status_var.set("Операция удаления завершилась ошибкой")
            messagebox.showerror("OtLocker — удаление", str(error))
            self.refresh()
            return
        if result is None:
            return

        self.status_var.set(f"Удалено значение: {result.value_name}")
        message = (
            f"Значение «{result.value_name}» удалено из:\n{result.location}\n\n"
            f"Резервная копия:\n{result.backup_path}\n\n"
            f"Журнал:\n{result.journal_path}"
        )
        if result.journal_error:
            messagebox.showwarning(
                "OtLocker — удаление", message + "\n\n" + result.journal_error
            )
        else:
            messagebox.showinfo("OtLocker — удаление", message)
        self.refresh()

    def _close(self) -> None:
        if self.deleting:
            messagebox.showinfo(
                "OtLocker", "Дождитесь завершения операции удаления перед закрытием."
            )
            return
        self.destroy()

    def _export(self, fmt: str) -> None:
        if self.report is None:
            messagebox.showinfo("OtLocker", "Сначала дождитесь завершения сканирования.")
            return
        filename = filedialog.asksaveasfilename(
            title="Сохранить отчёт OtLocker",
            defaultextension="." + fmt,
            filetypes=[(fmt.upper(), "*." + fmt)],
            initialfile="otlocker-report." + fmt,
        )
        if not filename:
            return
        try:
            path = export_report(self.report, filename, fmt)
        except (OSError, ValueError) as exc:
            messagebox.showerror("OtLocker", f"Не удалось сохранить отчёт: {exc}")
            return
        self.status_var.set(f"Отчёт сохранён: {path}")


def run_gui() -> None:
    app = OtLockerApp()
    app.mainloop()
