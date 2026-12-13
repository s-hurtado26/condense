"""Check for updates, show what is new, update with one click and restart."""
import webbrowser

from condense import __version__, updates
import os
import queue
import subprocess
import sys
import time
from typing import Dict, List, Optional
import tkinter as tk
from tkinter import ttk
from condense.gui.theme import THEME
from condense.platform import PLATFORM
from condense.settings import SettingsStore


class UpdatesMixin:
    def _init_updates(self):
        self.var_update_auto = tk.BooleanVar(value=bool(self.settings.get("update_auto_check")))
        self._update_q: "queue.Queue" = queue.Queue()
        self._update_busy = False
        self._update_info: Optional[Dict] = None
        if updates.due(self.settings):
            self.after(4000, lambda: self._check_updates(manual=False))

    def _toggle_update_auto(self):
        self.settings["update_auto_check"] = bool(self.var_update_auto.get())
        SettingsStore.save(self.settings)

    # ----- checking -----
    def _check_updates(self, manual: bool = True):
        if self._update_busy:
            return
        self._update_busy = True
        if manual:
            self.lbl_status.config(text="Checking for updates…")

        def work():
            try:
                self._update_q.put(("checked", updates.latest_release(), manual))
            except Exception as exc:
                self._update_q.put(("check_failed", str(exc), manual))

        self._background(work, what="Checking for updates")
        self.after(200, self._poll_updates)

    def _poll_updates(self):
        while True:
            try:
                msg = self._update_q.get_nowait()
            except queue.Empty:
                break
            self._handle_update_msg(msg)
        if self._update_busy:
            self.after(200, self._poll_updates)

    def _handle_update_msg(self, msg):
        kind = msg[0]
        if kind == "checked":
            _, info, manual = msg
            self._update_busy = False
            self.settings["update_last_check"] = time.time()
            SettingsStore.save(self.settings)
            if not updates.is_newer(info["version"]):
                if manual:
                    self.lbl_status.config(text=f"Condense {__version__} is the latest version.")
                    self._inform("No update", f"You have the latest version of Condense ({__version__}).", parent=self)
                return
            self._update_info = info
            self._append_log(f"Condense {info['version']} is available (you have {__version__}) — Help ▸ Check for Updates.", "INFO")
            self.lbl_status.config(text=f"Update available: Condense {info['version']}.")
            if manual or self.settings.get("update_skip_version") != info["version"]:
                self._show_update_dialog(info)
        elif kind == "check_failed":
            _, error, manual = msg
            self._update_busy = False
            if manual:
                self.lbl_status.config(text="Could not check for updates.")
                self._warn("Could not check for updates",
                                       f"GitHub could not be reached ({error}).\n\nAre you offline? You can also look at {updates.RELEASES_PAGE}",
                                       parent=self)
            else:
                self._append_log(f"Update check skipped: {error}", "INFO")
        elif kind == "versions":
            self._update_busy = False
            self._fill_versions(msg[1])
        elif kind == "versions_failed":
            self._update_busy = False
            win = self.__dict__.get("_versions_win")
            if win is not None:
                win["status"].config(text=f"GitHub could not be reached ({msg[1]}). Are you offline? "
                                          f"The releases are also at {updates.RELEASES_PAGE}")
        elif kind == "line":
            self._append_log(f"  {msg[1]}", "CMD")
        elif kind == "updated":
            code = msg[1]
            self._update_busy = False
            target = self.__dict__.pop("_update_target", None)
            if code == 0:
                what = f"Condense {target.lstrip('v')} installed" if target else "Update installed"
                self._append_log(f"{what}.", "SUCCESS")
                self.lbl_status.config(text=f"{what} — restart Condense to use it.")
                if self._confirm(what, f"{what}. Restart Condense now?", parent=self):
                    self._restart_app()
            else:
                self._append_log(f"The update failed (exit code {code}); details above. Condense was not changed or is still usable.", "ERROR")
                how = (f"powershell -ExecutionPolicy Bypass -File \"{updates.updater_path()}\" -Update" if PLATFORM == "windows"
                       else f"{updates.updater_path()} --update")
                self._report_error("Update failed", "The update did not finish. The Console tab shows what happened.\n\n"
                                     f"You can also run it in a terminal:  {how}", parent=self)

    # ----- the dialog -----
    def _show_update_dialog(self, info: Dict):
        T = THEME
        win = self._dialog("Update available", pad=(0, 0))
        win.minsize(460, 300)
        self._label(win, f"Condense {info['version']} is available", font="title", bg=T["bg_panel"]).pack(anchor="w", padx=16, pady=(14, 2))
        self._label(win, f"You have {__version__}. Your settings, tasks and transcripts are kept.", font="small",
                    fg=T["fg_secondary"], bg=T["bg_panel"]).pack(anchor="w", padx=16)
        notes = tk.Text(win, height=14, width=70, wrap=tk.WORD, bg=T["bg_input"], fg=T["fg_primary"], font=self.f["small"],
                        relief=tk.FLAT, padx=10, pady=8, highlightthickness=0)
        notes.insert("1.0", info.get("notes") or "No release notes.")
        notes.configure(state=tk.DISABLED)
        notes.pack(fill=tk.BOTH, expand=True, padx=16, pady=10)
        bar = tk.Frame(win, bg=T["bg_panel"])
        bar.pack(fill=tk.X, padx=16, pady=(0, 14))
        if updates.update_command() is not None:
            self._tool(bar, "Update now", lambda: (win.destroy(), self._start_update()), primary=True).pack(side=tk.RIGHT)
        else:
            self._label(bar, "This copy was not installed with the installer: update it with git pull and the install script.",
                        font="small", fg=T["warn"], bg=T["bg_panel"]).pack(side=tk.TOP, anchor="w", pady=(0, 6))
        self._tool(bar, "Later", win.destroy).pack(side=tk.RIGHT, padx=(0, 6))
        self._tool(bar, "Skip this version", lambda: (self._skip_version(info["version"]), win.destroy())).pack(side=tk.RIGHT, padx=(0, 6))
        self._tool(bar, "Release page", lambda: webbrowser.open(info.get("url") or updates.RELEASES_PAGE)).pack(side=tk.LEFT)
        return win

    def _skip_version(self, version: str):
        self.settings["update_skip_version"] = version
        SettingsStore.save(self.settings)

    # ----- another version (back to an earlier one, if an update gives trouble) -----
    def _show_versions(self):
        """Help ▸ Install Another Version…: the published releases, newest first, with their notes; the chosen one is
        installed as an update is (your transcripts, projects and settings are kept, and open in either)."""
        T = THEME
        old = self.__dict__.get("_versions_win")
        if old is not None:
            try:
                old["win"].lift()
                return old["win"]
            except tk.TclError:
                pass
        win = self._dialog("Install another version", pad=(0, 0))
        win.minsize(560, 420)
        self._label(win, "Install another version", font="title", bg=T["bg_panel"]).pack(anchor="w", padx=16, pady=(14, 2))
        self._label(win, f"You have {__version__}. To go back to an earlier version if an update gives you trouble — "
                         "or forward again. Your transcripts, projects and settings are kept, and open in either.",
                    font="small", fg=T["fg_secondary"], bg=T["bg_panel"], wraplength=520, justify=tk.LEFT).pack(anchor="w", padx=16)
        body = tk.Frame(win, bg=T["bg_panel"])
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=10)
        tree = ttk.Treeview(body, columns=("version", "date", "note"), show="headings", style="Queue.Treeview", height=8,
                            selectmode="browse")
        for c, w, title in (("version", 90, "Version"), ("date", 100, "Released"), ("note", 200, "")):
            tree.heading(c, text=title, anchor="w")
            tree.column(c, width=w, anchor="w", stretch=c == "note")
        tree.pack(fill=tk.X)
        notes = tk.Text(body, height=9, width=70, wrap=tk.WORD, bg=T["bg_input"], fg=T["fg_primary"], font=self.f["small"],
                        relief=tk.FLAT, padx=10, pady=8, highlightthickness=0)
        notes.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        status = self._label(win, "Looking up the releases…", font="small", fg=T["fg_dim"], bg=T["bg_panel"],
                             wraplength=520, justify=tk.LEFT)
        status.pack(anchor="w", padx=16)
        bar = tk.Frame(win, bg=T["bg_panel"])
        bar.pack(fill=tk.X, padx=16, pady=(6, 14))
        install = self._tool(bar, "Install", lambda: self._install_chosen(), primary=True)
        install.pack(side=tk.RIGHT)
        self._tool(bar, "Close", lambda: self._close_versions()).pack(side=tk.RIGHT, padx=(0, 6))
        self._tool(bar, "Release page", lambda: webbrowser.open(self._chosen_release().get("url") or updates.RELEASES_PAGE)
                   ).pack(side=tk.LEFT)
        self._versions_win = {"win": win, "tree": tree, "notes": notes, "status": status, "install": install, "list": []}
        tree.bind("<<TreeviewSelect>>", lambda e: self._version_clicked())
        win.bind("<Destroy>", lambda e: self.__dict__.pop("_versions_win", None) if e.widget is win else None, add="+")
        if updates.update_command() is None:
            install.state(["disabled"])
        if not self._update_busy:
            self._update_busy = True

            def work():
                try:
                    self._update_q.put(("versions", updates.releases()))
                except Exception as exc:  # noqa: BLE001  (offline, rate-limited, …: said in the window)
                    self._update_q.put(("versions_failed", str(exc)))

            self._background(work, what="Looking up Condense's releases")
            self.after(200, self._poll_updates)
        return win

    def _close_versions(self):
        w = self.__dict__.pop("_versions_win", None)
        if w is not None:
            try:
                w["win"].destroy()
            except tk.TclError:
                pass

    def _fill_versions(self, rels: List[Dict]):
        w = self.__dict__.get("_versions_win")
        if w is None:
            return
        w["list"] = rels
        tree = w["tree"]
        tree.delete(*tree.get_children())
        for n, r in enumerate(rels):
            tree.insert("", tk.END, iid=str(n), values=(r["version"], r["date"], updates.relation(r["version"])))
        if not rels:
            w["status"].config(text="No published releases were found.")
            return
        earlier = next((str(n) for n, r in enumerate(rels) if updates.relation(r["version"]) == "earlier"), "0")
        w["chosen"] = int(earlier)  # the one before yours, usually the one to go back to
        tree.selection_set(earlier)
        tree.see(earlier)
        self._version_chosen()

    def _chosen_release(self) -> Dict:
        w = self.__dict__.get("_versions_win") or {}
        try:
            return w["list"][w["chosen"]]
        except (KeyError, IndexError, TypeError):
            return {}

    def _version_clicked(self):
        w = self.__dict__.get("_versions_win")
        try:
            sel = w["tree"].selection()
            if sel:
                w["chosen"] = int(sel[0])
        except (TypeError, ValueError, IndexError, tk.TclError):
            return
        self._version_chosen()

    def _version_chosen(self):
        w = self.__dict__.get("_versions_win")
        r = self._chosen_release()
        if w is None or not r:
            return
        notes = w["notes"]
        notes.configure(state=tk.NORMAL)
        notes.delete("1.0", tk.END)
        notes.insert("1.0", r.get("notes") or "No release notes.")
        notes.configure(state=tk.DISABLED)
        how = updates.relation(r["version"])
        w["install"].configure(text=f"Install {r['version']} again" if how == "installed" else f"Install {r['version']}")
        if updates.update_command() is None:
            w["status"].config(text="This copy was not installed with the installer: use git to change versions.")
        else:
            w["status"].config(text=("An earlier version: what was added since isn't in it. " if how == "earlier"
                                     else "") + "Restart Condense after installing.")

    def _install_chosen(self):
        r = self._chosen_release()
        if not r or updates.update_command() is None:
            return
        back = updates.relation(r["version"]) == "earlier"
        if back and not self._confirm(
                f"Go back to Condense {r['version']}?",
                f"You have {__version__}. Condense {r['version']} doesn't have what was added since, but your transcripts, "
                "projects and settings are kept and open in it.\n\nWhen you're ready for the newer version again, Help ▸ "
                "Check for Updates (or this window) brings it back.", parent=self._versions_win["win"]):
            return
        self._close_versions()
        self._start_update(version=r["tag"])

    # ----- updating -----
    def _start_update(self, version: Optional[str] = None):
        if self.queue.worker is not None and self.queue.worker.is_alive():
            self._inform("Busy", "The task queue is running. Update when it has finished.", parent=self)
            return
        if self._update_busy:
            return
        if not self.editor.save_before("updating"):  # nothing typed is lost
            return
        self._update_busy = True
        self._update_target = version
        self.notebook.select(self.tab_console)
        self._append_log(f"=== Installing Condense {version.lstrip('v')} (this can take a few minutes) ===" if version
                         else "=== Updating Condense (this can take a few minutes) ===", "STAGE")

        def work():
            try:
                code = updates.run_update(lambda line: self._update_q.put(("line", line)), version=version)
            except Exception as exc:
                self._update_q.put(("line", f"Error: {exc}"))
                code = 1
            self._update_q.put(("updated", code))

        self._background(work, what="Updating Condense")
        self.after(200, self._poll_updates)

    def _restart_app(self):
        """Close normally (saves everything), then start the freshly installed version in this process's place."""
        self._on_close()
        try:
            if self.winfo_exists():  # closing was cancelled (a task is running and you chose to keep it)
                return
        except tk.TclError:
            pass  # the window is gone: closed normally
        if os.name == "nt":  # exec does not replace a GUI process on Windows: start the new one, this one ends
            subprocess.Popen([sys.executable, "-m", "condense"], close_fds=True)
            return
        os.execv(sys.executable, [sys.executable, "-m", "condense"])

    def _open_url(self, url: str):
        webbrowser.open(url)
