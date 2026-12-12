"""Task queue: adding, merging, details panel, running (QueuePanel, held by the app as app.queue)."""
import json
import os
import re
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from condense.core.transcript import TranscriptDocument
from condense.core.util import is_system_junk, now_iso
from condense.gui.popup import PopupMenu
from condense.gui.theme import MEDIA_FILETYPES, THEME, VIDEO_EXTS
from condense.gui.widgets import IS_MAC, kbd
from condense.pipeline.worker import PipelineWorker
from condense.platform import APP_SUPPORT_DIR
from condense.gui.task_cards import TaskCards
from condense.gui.trim_dialog import describe_trim
from condense.media import ff


class QueuePanel:
    """The task queue: the tasks (jobs), adding and merging them, their details, running them. A part of the main
    window of its own: the app holds it as app.queue, and the panel reaches the rest of the app through self.app."""

    def __init__(self, app):
        self.app = app
        self.jobs: List[Dict] = []
        self.job_counter = 0
        self.stop_event = threading.Event()
        self.worker: Optional[PipelineWorker] = None

    # ------------------------------------------------------------------ task queue
    def build(self, panel):
        T = THEME
        top = tk.Frame(panel, bg=T["bg_panel"])
        top.pack(fill=tk.X)
        self.app._heading(top, "Tasks", bg=T["bg_panel"]).pack(side=tk.LEFT)
        self.lbl_queue_counts = self.app._label(top, "empty", font="small", fg=T["fg_secondary"], bg=T["bg_panel"])
        self.lbl_queue_counts.pack(side=tk.RIGHT)

        bar = self.app._flow(panel, padx=4, pady=4, bg=T["bg_panel"], one_line=True, extra_menu=lambda: self.ctx_menu)  # ⋯: task actions
        bar.pack(fill=tk.X, pady=(6, 2))
        bar.add(self.app._tool(bar, "+ Videos", self.add_videos, primary=True))
        bar.add(self.app._tool(bar, "+ Merge Task", self.add_merge_task))
        bar.add(self.app._tool(bar, "+ Folder", self.add_folder))
        bar.add(self.app._separator(bar))
        bar.add(self.app._tool(bar, "↑", self.move_up))
        bar.add(self.app._tool(bar, "↓", self.move_down))
        bar.add(self.app._tool(bar, "Remove", self.remove_selected))
        # the tasks as cards: a bar per step that fills as it runs; the selected task's details open under its card
        # (the details are a child of the cards' canvas: drawn, and scrolled, with them)
        self.queue_tree = TaskCards(panel, self)
        self._build_task_details(self.queue_tree.cv)
        self.queue_tree.set_details(self.task_details_card)
        self.queue_tree.pack(fill=tk.BOTH, expand=True)
        self.app._tip(self.queue_tree.cv, self._task_tip)
        self.queue_tree.bind("<<TreeviewSelect>>", self.on_job_selected)
        self.queue_tree.bind("<Double-Button-1>", self._on_task_double_click)
        for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if IS_MAC else ()):
            self.queue_tree.bind(seq, self._show_queue_context_menu)

        self.ctx_menu = PopupMenu(self)
        self.ctx_menu.add_command(label="Open Transcript", command=self._open_selected_transcript)
        self.ctx_menu.add_command(label="Show in Finder" if IS_MAC else "Show in Folder", command=self.open_selected_folder)
        self.ctx_menu.add_command(label="Mark Transcript Checked (100 %)", command=lambda: self._mark_selected_tasks_checked(True))
        self.ctx_menu.add_command(label="Mark Transcript Not Checked", command=lambda: self._mark_selected_tasks_checked(False))
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Combine Selected into One Merge Task", command=self.combine_selected)
        self.ctx_menu.add_command(label="Split Merge Task into Single Tasks", command=self.split_merge_task)
        self.ctx_menu.add_command(label="Use Current Settings", command=self.use_current_settings)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Reset to Pending", command=self.reset_selected)
        self.ctx_menu.add_command(label="Remove", command=self.remove_selected)
        self.ctx_menu.add_command(label="Clear Completed", command=self.clear_completed)

    def _build_task_details(self, panel):
        """Shows (and, while Pending, edits) exactly what the selected task will do."""
        T = THEME
        card = tk.Frame(panel, bg=T["bg_card"], padx=10, pady=8)  # (shown under the selected task's card)
        self.task_details_card = card
        self.lbl_task_title = self.app._heading(card, "Task details — select a task")
        self.lbl_task_title.pack(anchor="w", pady=(0, 4))
        form = tk.Frame(card, bg=T["bg_card"])
        form.pack(fill=tk.X)
        form.columnconfigure(1, weight=1)
        self._loading_details = False
        lab = lambda r, t: self.app._label(form, t, font="small", fg=T["fg_secondary"]).grid(row=r, column=0, sticky="nw", padx=(0, 8), pady=2)

        lab(0, "Name")
        self.var_task_name = tk.StringVar(value="")
        self.ent_task_name = self.app._entry(form, self.var_task_name, font="small")
        # read-only (a single video, or a task that ran): plain text, not a greyed-out box
        self.ent_task_name.configure(disabledbackground=T["bg_card"], disabledforeground=T["fg_primary"])
        self.ent_task_name.grid(row=0, column=1, sticky="ew", pady=2)
        self.var_task_name.trace_add("write", lambda *a: self.on_task_name())

        lab(1, "Videos")
        vids = tk.Frame(form, bg=T["bg_card"])
        vids.grid(row=1, column=1, sticky="ew", pady=2)
        vids.columnconfigure(0, weight=1)
        self.lst_inputs = tk.Listbox(vids, height=3, bg=T["bg_input"], fg=T["fg_primary"], selectbackground=T["accent"], selectforeground="#ffffff",
                                     font=self.app.f["small"], activestyle="none", highlightthickness=1, highlightbackground=T["border"], relief=tk.FLAT,
                                     exportselection=False)
        self.lst_inputs.grid(row=0, column=0, sticky="ew")
        vbtn = tk.Frame(vids, bg=T["bg_card"])
        vbtn.grid(row=0, column=1, sticky="n", padx=(4, 0))
        self._task_buttons = []
        for text, cmd in (("↑", lambda: self.task_input_move(-1)), ("↓", lambda: self.task_input_move(+1)),
                          ("+", self._task_input_add), ("−", self._task_input_remove)):
            b = self.app._tool(vbtn, text, cmd)
            b.pack(side=tk.LEFT if text in "↑↓" else tk.LEFT, padx=(0, 2))
            self._task_buttons.append(b)

        lab(2, "Steps")
        self.var_task_compress = tk.BooleanVar(value=False)
        self.var_task_audio = tk.BooleanVar(value=False)
        self.var_task_whisper = tk.BooleanVar(value=False)
        steps = self.app._flow(form, padx=10, pady=2, bg=T["bg_card"])
        steps.grid(row=2, column=1, sticky="ew", pady=2)
        self.task_steps_flow = steps
        # a task that can't be changed shows its steps as words: Compress → Extract audio → Transcribe
        self.lbl_task_steps = self.app._label(form, "", font="small", fg=T["fg_primary"], anchor="w")
        self.lbl_task_steps.grid(row=2, column=1, sticky="ew", pady=2)
        self.lbl_task_steps.grid_remove()
        self.lbl_task_merge = self.app._label(steps, "", font="small_bold", fg=T["fg_primary"])
        steps.add(self.lbl_task_merge)
        self._task_checks = []
        for text, var in (("Compress", self.var_task_compress), ("Extract audio", self.var_task_audio), ("Transcribe", self.var_task_whisper)):
            chk = self.app._check(steps, text, var, font="small")
            steps.add(chk)
            self._task_checks.append(chk)
            var.trace_add("write", lambda *a: self.on_task_steps())

        lab(3, "Settings")
        srow = tk.Frame(form, bg=T["bg_card"])
        srow.grid(row=3, column=1, sticky="ew", pady=2)
        srow.columnconfigure(0, weight=1)
        self.lbl_task_settings = self.app._wrapping_label(srow, "", font="small", fg=T["fg_secondary"])
        self.lbl_task_settings.grid(row=0, column=0, sticky="ew")
        # folded to one short line ("▸ Whisper large-v3-turbo (GPU) …"); a click shows all of it
        self._task_settings_open = False
        self._task_settings_full = ""
        self.lbl_task_settings.configure(cursor="hand2")
        self.lbl_task_settings.bind("<Button-1>", lambda e: self._toggle_task_settings())
        self.btn_task_settings = self.app._tool(srow, "Use current Settings", self.use_current_settings)
        self.btn_task_settings.grid(row=0, column=1, sticky="ne", padx=(6, 0))

        lab(4, "Output")
        orow = tk.Frame(form, bg=T["bg_card"])
        orow.grid(row=4, column=1, sticky="ew", pady=2)
        orow.columnconfigure(0, weight=1)
        self.lbl_task_output = self.app._wrapping_label(orow, "", font="small", fg=T["fg_secondary"])
        self.lbl_task_output.grid(row=0, column=0, sticky="ew")
        self._task_output_full = ""
        self.app._tip(self.lbl_task_output, lambda: self._task_output_full)  # the whole folder, on hover
        self.btn_task_output = self.app._tool(orow, "Change…", self._task_change_output)
        self.btn_task_output.grid(row=0, column=1, sticky="ne", padx=(6, 0))

        lab(5, "Trim")
        trow = tk.Frame(form, bg=T["bg_card"])
        trow.grid(row=5, column=1, sticky="ew", pady=2)
        trow.columnconfigure(0, weight=1)
        self.lbl_task_trim = self.app._wrapping_label(trow, "", font="small", fg=T["fg_secondary"])
        self.lbl_task_trim.grid(row=0, column=0, sticky="ew")
        self.btn_task_trim = self.app._tool(trow, "Trim…", self.app._trim_task_video)
        self.btn_task_trim.grid(row=0, column=1, sticky="ne", padx=(6, 0))

        self.lbl_task_note = self.app._wrapping_label(card, "", font="small", fg=T["fg_dim"])
        self.lbl_task_note.pack(fill=tk.X, pady=(4, 0))
        self.show_task_details(None)

    def _mark_selected_tasks_checked(self, checked: bool):
        sel = set(self.queue_tree.selection())
        paths = [Path(t["doc_path"]) for t in self.jobs if t["id"] in sel and t.get("doc_path") and Path(t["doc_path"]).exists()]
        if not paths:
            self.app.lbl_status.config(text="Select finished tasks (with a transcript) first.")
            return 0
        return self.app._mark_transcripts_checked(paths, checked)

    def _show_queue_context_menu(self, event):
        row = self.queue_tree.identify_row(event.y)
        if row and row not in self.queue_tree.selection():
            self.queue_tree.selection_set(row)
        m = self.ctx_menu
        m.items = [it for it in m.items if not it.get("anyway")]
        task = self.selected_task()
        kept = (task or {}).get("kept")
        if kept:  # the copy wasn't made (it would not have been clearly smaller): make it all the same
            m.items[0:0] = [{"kind": "command", "anyway": True, "state": "normal", "accel": "",
                             "label": f"Compress Anyway (about {kept['estimate'] / 1e9:.1f} of {kept['source'] / 1e9:.1f} GB)…",
                             "command": lambda: self.compress_anyway(task)},
                            {"kind": "separator", "anyway": True}]
        m.tk_popup(event.x_root, event.y_root)

    def compress_anyway(self, task: Dict, ask: bool = True):
        """A compress-only task for a video whose copy was not made (not clearly smaller), forced this time."""
        kept = task.get("kept") or {}
        if not kept:
            return None
        if ask and not self.app._confirm(
                "Compress anyway", f"Condense kept the original of {Path(kept['input']).name}: {kept['reason']}.\n\n"
                f"Make the copy all the same (about {kept['estimate'] / 1e9:.2f} GB, the original is "
                f"{kept['source'] / 1e9:.2f} GB)? Nothing is transcribed again.", parent=self):
            return None
        new = self.new_task([kept["input"]])
        new["steps"] = {"compress": True, "audio": False, "whisper": False}
        new["settings"] = dict(new.get("settings") or {}, hb_force=True)
        new["output_dir"], new["output_auto"] = kept.get("output_dir") or new.get("output_dir"), False
        self.add_tasks([new], select=True)
        self.app.lbl_status.config(text=kbd("The compression is in Tasks, forced this time — ▶ Run Pending Tasks (⌘R) starts it."))
        return new

    # ================================================================== task handling
    @property
    def _queue_path(self) -> Path:
        return APP_SUPPORT_DIR / "queue.json"

    def save(self):
        try:
            APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
            tmp = self._queue_path.with_name("queue.json.tmp")
            tmp.write_text(json.dumps({"counter": self.job_counter, "tasks": self.jobs}, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._queue_path)
        except Exception as exc:
            self.app._append_log(f"Could not save the task queue: {exc}", "WARN")

    def load(self):
        try:
            data = json.loads(self._queue_path.read_text(encoding="utf-8"))
        except Exception:
            return
        self.job_counter = int(data.get("counter", 0))
        self.jobs = []
        for t in data.get("tasks") or []:
            if not isinstance(t, dict) or not t.get("inputs"):
                continue
            if t.get("status") == "Running":  # app was closed mid-run
                t["status"], t["stage"], t["progress"] = "Pending", "Interrupted — will run again", 0.0
            t.setdefault("steps", self.app._default_steps())
            t.setdefault("settings", self.app._settings_snapshot())
            self.jobs.append(t)
        self.refresh_tree()
        if self.jobs:
            self.app._append_log(f"Restored {len(self.jobs)} task(s) from the last session.", "INFO")

    def _default_output_dir(self, inputs: List[str], name: str) -> str:
        if self.app.var_auto_subfolder.get():
            first = Path(inputs[0])
            return str(first.parent / (name if len(inputs) > 1 else first.stem))
        return str(Path(self.app.var_output_dir.get()).expanduser() / name) if len(inputs) > 1 else str(Path(self.app.var_output_dir.get()).expanduser())

    @staticmethod
    def _merge_name(inputs: List[str]) -> str:
        stems = [Path(p).stem for p in inputs]
        prefix = os.path.commonprefix(stems).rstrip(" _-.")
        return f"{prefix}_merged" if len(prefix) >= 3 else f"{stems[0]}_merged"

    def new_task(self, inputs: List[str], name: Optional[str] = None) -> Dict:
        self.job_counter += 1
        name = name or (self._merge_name(inputs) if len(inputs) > 1 else Path(inputs[0]).stem)
        return {
            "id": f"task_{self.job_counter:04d}", "name": name, "inputs": list(inputs), "steps": self.app._default_steps(),
            "settings": self.app._settings_snapshot(), "output_dir": self._default_output_dir(inputs, name), "output_auto": True,
            "status": "Pending", "stage": "Queued", "progress": 0.0, "info": "", "doc_path": None, "created": now_iso(),
        }

    def _probe_quick_media_info(self, video_path: Path) -> str:
        data = ff.probe(video_path, "stream=width,height:format=duration", select="v:0", timeout=10)
        if not data:
            return ""
        try:
            streams = data.get("streams", [])
            h = streams[0].get("height") if streams else None
            dur_s = float((data.get("format") or {}).get("duration", 0.0) or 0.0)
            hrs, rem = divmod(int(dur_s), 3600)
            mins, secs = divmod(rem, 60)
            dur_str = (f"{hrs}:{mins:02d}:{secs:02d}" if hrs else f"{mins}:{secs:02d}") if dur_s > 0 else ""
            return " · ".join(x for x in (f"{h}p" if h else "", dur_str) if x)
        except Exception:
            return ""

    def _probe_tasks_async(self, tasks: List[Dict]):
        todo = [(t["id"], list(t["inputs"])) for t in tasks]

        def probe():
            for tid, inputs in todo:
                infos = [self._probe_quick_media_info(Path(p)) for p in inputs[:20]]
                self.app.msg_queue.put({"type": "job_info", "job_id": tid, "info": infos[0] if len(infos) == 1 else f"{len(inputs)} videos"})

        self.app._background(probe, what="Reading the new tasks' video size and length")

    def add_tasks(self, tasks: List[Dict], select: bool = True):
        if not tasks:
            return
        self.jobs.extend(tasks)
        self.refresh_tree()
        self.save()
        self._probe_tasks_async(tasks)
        if select:
            self.queue_tree.selection_set(tasks[-1]["id"])
            self.on_job_selected()

    def enqueue_video_paths(self, paths: List[str]):
        queued = {p for t in self.jobs if t["status"] in ("Pending", "Running") for p in t["inputs"]}
        files = [str(Path(f)) for f in paths if Path(f).is_file() and str(Path(f)) not in queued and not is_system_junk(Path(f).name)]
        tasks = [self.new_task([f]) for f in files]
        self.add_tasks(tasks)
        if tasks:
            self.app._append_log(f"Added {len(tasks)} task(s), one per video.", "INFO")

    def _ask_videos(self, title: str) -> List[str]:
        files = self.app._ask_open_files(title, self.app.settings.get("last_add_dir"), MEDIA_FILETYPES)
        if files:
            self.app.settings["last_add_dir"] = str(Path(files[0]).parent)
        return list(files or [])

    def add_videos(self):
        files = self._ask_videos("Add videos (one task per video)")
        if files:
            self.enqueue_video_paths(files)

    def add_merge_task(self):
        files = self._ask_videos("Choose the videos to merge (you can reorder them afterwards)")
        if not files:
            return
        files = sorted(files, key=lambda p: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", Path(p).name)])
        task = self.new_task(files)
        self.add_tasks([task])
        self.app._append_log(f"Added merge task '{task['name']}' with {len(files)} video(s). Check the order under Task Details.", "INFO")
        self.ent_task_name.focus_set()

    def add_folder(self):
        folder = self.app._ask_directory("Add every video in a folder (one task per video)", self.app.settings.get("last_add_dir"))
        if folder:
            self.app.settings["last_add_dir"] = folder
            found = sorted(str(p) for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS and not is_system_junk(p.name))
            if found:
                self.enqueue_video_paths(found)
            else:
                self.app._append_log(f"No video files found in {folder}.", "WARN")

    @staticmethod
    def _steps_text(task: Dict) -> str:
        st = task.get("steps") or {}
        parts = [f"Merge {len(task['inputs'])}"] if len(task.get("inputs") or []) > 1 else []
        parts += [label for key, label in (("compress", "Compress"), ("audio", "Audio"), ("whisper", "Transcribe")) if st.get(key)]
        return " → ".join(parts) or "nothing selected"

    @staticmethod
    def settings_summary(task: Dict) -> str:
        s, st = task.get("settings") or {}, task.get("steps") or {}
        parts = []
        if st.get("compress") or len(task.get("inputs") or []) > 1:
            goal = str(s.get("hb_goal") or "")
            if goal and not goal.lower().startswith("custom"):
                parts.append(f"Video: {goal.split(' (')[0]} — {s.get('hb_target') or 'Looks the same'}")
            else:
                parts.append(f"Video: {str(s.get('hb_encoder', '')).split()[0]} RF {s.get('hb_quality')}, {s.get('hb_container')}")
        if st.get("audio"):
            parts.append(f"Audio: {str(s.get('audio_format', '')).split(' (')[0]}")
        if st.get("whisper"):
            b = str(s.get("whisper_backend", ""))
            backend = "MLX" if b.startswith("MLX") else ("GPU" if b.startswith("PyTorch") else "CPU")
            diar = str(s.get("diarize_mode", "")).split()[0].replace("PyTorch", "spectral").replace("Pyannote.audio", "pyannote")
            lang = str(s.get("whisper_lang", "auto")).split()[0]
            fmts = [n for k, n in (("fmt_para_rtf", "¶RTF"), ("fmt_para_txt", "¶TXT"), ("fmt_srt", "SRT"), ("fmt_vtt", "VTT"),
                                   ("fmt_txt", "TXT"), ("fmt_rtf", "RTF")) if s.get(k)]
            vocab = [v for v in str(s.get("whisper_prompt") or "").split(",") if v.strip()]
            parts.append(f"Whisper {s.get('whisper_model')} ({backend}), language {lang}, speakers {diar}"
                         + (f", vocabulary {len(vocab)} term{'s' if len(vocab) != 1 else ''}" if vocab else "")
                         + (f", audio cleanup: {s['audio_cleanup'].lower()}" if s.get("audio_cleanup") not in (None, "", "Off") else "")
                         + f"; exports {', '.join(fmts) or 'none'}")
        return "  ·  ".join(parts) or "—"

    def job_values(self, task: Dict) -> Tuple[str, str]:
        """(name, status) as the task list shows them: the name alone, how far it is in a few words."""
        st, stage = task["status"], str(task.get("stage") or "")
        if st == "Running":
            status = f"{task['progress']:.0f}%" + (f" · {stage}" if stage else "")
        elif st == "Completed":
            status = stage.replace("Done ✓ · ", "").replace("Done ✓", "Done") or "Done"
        elif st == "Failed":
            status = "Failed"
        else:
            status = stage or st
        return (task["name"], status)

    def _task_tip(self) -> str:
        """The row under the mouse: video (resolution), steps and what it is doing."""
        try:
            y = self.queue_tree.winfo_pointery() - self.queue_tree.winfo_rooty()
            iid = self.queue_tree.identify_row(y)
        except tk.TclError:  # noqa: BLE001
            return ""
        task = next((t for t in self.jobs if t["id"] == iid), None)
        if task is None:
            return ""
        lines = [task["name"] + (f"  ({task['info']})" if task.get("info") else ""), self._steps_text(task)]
        if task.get("stage"):
            lines.append(f"{task['status']}: {task['stage']}")
        return "\n".join(lines)

    def _job_row(self, task: Dict) -> Dict:
        name, status = self.job_values(task)
        kw = {"text": name, "values": (status,), "tags": (task["status"],)}
        dot = self.app.__dict__.get("_task_dots", {}).get(task["status"])
        if dot is not None:
            kw["image"] = dot
        return kw

    def refresh_tree(self):
        sel = set(self.queue_tree.selection())
        self.queue_tree.delete(*self.queue_tree.get_children())
        for task in self.jobs:
            self.queue_tree.insert("", tk.END, iid=task["id"], **self._job_row(task))
            if task["id"] in sel:
                self.queue_tree.selection_add(task["id"])
        self._update_queue_counts()

    def update_job_row(self, task: Dict):
        if not self.queue_tree.exists(task["id"]):
            self.refresh_tree()
            return
        self.queue_tree.item(task["id"], **self._job_row(task))
        self._update_queue_counts()

    def _update_queue_counts(self):
        if self.app.__dict__.get("btn_side_tasks") is not None:
            self.app._side_switch_shown()
        if not self.jobs:
            self.lbl_queue_counts.config(text="empty")
            return
        pending = sum(j["status"] == "Pending" for j in self.jobs)
        done = sum(j["status"] == "Completed" for j in self.jobs)
        failed = sum(j["status"] == "Failed" for j in self.jobs)
        parts = [f"{len(self.jobs)} task{'s' if len(self.jobs) != 1 else ''}"]
        parts += [f"{n} {label}" for n, label in ((pending, "pending"), (done, "done"), (failed, "failed")) if n]
        self.lbl_queue_counts.config(text=" · ".join(parts))

    def _get_selected_indices(self) -> List[int]:
        sel = set(self.queue_tree.selection())
        return [i for i, j in enumerate(self.jobs) if j["id"] in sel]

    def selected_task(self) -> Optional[Dict]:
        ind = self._get_selected_indices()
        return self.jobs[ind[0]] if len(ind) == 1 else None

    def move_up(self):
        ind = self._get_selected_indices()
        if not ind or ind[0] == 0:
            return
        for i in ind:
            self.jobs[i - 1], self.jobs[i] = self.jobs[i], self.jobs[i - 1]
        self.refresh_tree()
        self.save()

    def move_down(self):
        ind = self._get_selected_indices()
        if not ind or ind[-1] >= len(self.jobs) - 1:
            return
        for i in reversed(ind):
            self.jobs[i + 1], self.jobs[i] = self.jobs[i], self.jobs[i + 1]
        self.refresh_tree()
        self.save()

    def remove_selected(self):
        sel = set(self.queue_tree.selection())
        self.jobs = [j for j in self.jobs if j["id"] not in sel or j["status"] == "Running"]
        self.refresh_tree()
        self.show_task_details(None)
        self.save()

    def reset_selected(self):
        sel = set(self.queue_tree.selection())
        for j in self.jobs:
            if (not sel or j["id"] in sel) and j["status"] != "Running":
                j["status"], j["stage"], j["progress"] = "Pending", "Queued", 0.0
        self.refresh_tree()
        self.on_job_selected()
        self.save()

    def clear_completed(self):
        self.jobs = [j for j in self.jobs if j["status"] != "Completed"]
        self.refresh_tree()
        self.show_task_details(self.selected_task())
        self.save()

    def combine_selected(self):
        """Turn several selected (pending) tasks into one merge task, in queue order."""
        ind = self._get_selected_indices()
        chosen = [self.jobs[i] for i in ind if self.jobs[i]["status"] == "Pending"]
        if len(chosen) < 2:
            self.app.lbl_status.config(text=kbd("Select two or more pending tasks to combine (⌘-click or ⇧-click)."))
            return
        inputs = [p for t in chosen for p in t["inputs"]]
        task = self.new_task(inputs)
        task["steps"] = dict(chosen[0]["steps"])
        task["settings"] = dict(chosen[0]["settings"])
        first = ind[0]
        ids = {t["id"] for t in chosen}
        self.jobs = [j for j in self.jobs if j["id"] not in ids]
        self.jobs.insert(min(first, len(self.jobs)), task)
        self.refresh_tree()
        self.save()
        self._probe_tasks_async([task])
        self.queue_tree.selection_set(task["id"])
        self.on_job_selected()
        self.app._append_log(f"Combined {len(chosen)} tasks into merge task '{task['name']}'.", "INFO")

    def split_merge_task(self):
        task = self.selected_task()
        if task is None or len(task["inputs"]) < 2 or task["status"] == "Running":
            self.app.lbl_status.config(text="Select one merge task to split it into single-video tasks.")
            return
        pos = self.jobs.index(task)
        singles = []
        for p in task["inputs"]:
            t = self.new_task([p])
            t["steps"], t["settings"] = dict(task["steps"]), dict(task["settings"])
            singles.append(t)
        self.jobs[pos:pos + 1] = singles
        self.refresh_tree()
        self.save()
        self._probe_tasks_async(singles)
        self.show_task_details(None)

    # ----- task details panel -----
    @staticmethod
    def _short_path(path: str, keep: int = 3) -> str:
        """The last few folders of a long path: …/Day 1 2026-03-12/Group 1/Session Recordings/demo_G1D1."""
        parts = Path(path).parts
        return str(path) if len(parts) <= keep + 1 or len(str(path)) <= 48 else "…/" + "/".join(parts[-keep:])

    def _set_task_settings_text(self, full: str):
        self._task_settings_full = full
        if not full:
            self.lbl_task_settings.config(text="")
        elif self._task_settings_open:
            self.lbl_task_settings.config(text="▾ " + full)
        else:
            first = full.split("  ·  ")
            short = next((p for p in first if p.startswith("Whisper")), first[0])
            short = short.split(";")[0]
            if len(short) > 46:
                short = short[:45].rstrip(" ,") + "…"
            self.lbl_task_settings.config(text="▸ " + short + ("" if short == full else "  …"))

    def _toggle_task_settings(self):
        self._task_settings_open = not self._task_settings_open
        self._set_task_settings_text(self._task_settings_full)

    def _set_output_text(self, path: str):
        self._task_output_full = str(path or "")
        self.lbl_task_output.config(text=self._short_path(self._task_output_full) if path else "")

    def show_task_details(self, task: Optional[Dict]):
        self._loading_details = True
        try:
            editable = task is not None and task["status"] == "Pending"
            state = tk.NORMAL if editable else tk.DISABLED
            self.lst_inputs.delete(0, tk.END)
            if task is None:
                n = len(self._get_selected_indices()) if self.app.__dict__.get("queue_tree") is not None else 0  # tree is built after this panel
                self.lbl_task_title.config(text=f"{n} tasks selected — right-click to combine" if n > 1 else "Task details — select a task")
                self.var_task_name.set("")
                for v in (self.var_task_compress, self.var_task_audio, self.var_task_whisper):
                    v.set(False)
                self.lbl_task_merge.config(text="")
                self._set_task_settings_text("")
                self._set_output_text("")
                self.lbl_task_trim.config(text="")
                self.lbl_task_note.config(text="")
            else:
                merge = len(task["inputs"]) > 1
                status = {"Completed": "done"}.get(task["status"], task["status"].lower())
                self.lbl_task_title.config(text=("Merge task" if merge else "Task") + f"  ·  {status}")
                self.var_task_name.set(task["name"])
                for p in task["inputs"]:
                    self.lst_inputs.insert(tk.END, Path(p).name)
                st = task.get("steps") or {}
                self.var_task_compress.set(bool(st.get("compress")))
                self.var_task_audio.set(bool(st.get("audio")))
                self.var_task_whisper.set(bool(st.get("whisper")))
                self.lbl_task_merge.config(text=f"Merge {len(task['inputs'])} videos  →" if merge else "")
                self._set_task_settings_text(self.settings_summary(task))
                self._set_output_text(task["output_dir"])
                if merge:
                    trims = [describe_trim(Path(p)) for p in task["inputs"]]
                    n = sum(1 for t in trims if t != "none")
                    self.lbl_task_trim.config(text=(f"{n} of {len(trims)} videos trimmed" if n else "none")
                                              + " — select a video above, then Trim…")
                else:
                    self.lbl_task_trim.config(text=describe_trim(Path(task["inputs"][0])) + " — parts left out before transcribing")
                if task["status"] == "Failed":
                    self.lbl_task_note.config(text=task["stage"], fg=THEME["err"])
                elif not editable:
                    self.lbl_task_note.config(text="Finished tasks can't be edited — ↻ Reset to Pending (right-click) to run again with changes.", fg=THEME["fg_dim"])
                elif merge:
                    self.lbl_task_note.config(text="Videos are merged top to bottom. Name = merged file and transcript name.", fg=THEME["fg_dim"])
                else:
                    self.lbl_task_note.config(text="+ adds another video and turns this into a merge task.", fg=THEME["fg_dim"])
            name_editable = editable and len(task["inputs"]) > 1
            self.ent_task_name.configure(state=tk.NORMAL if name_editable else tk.DISABLED, highlightthickness=1 if name_editable else 0)
            n_in = len(task["inputs"]) if task else 0
            self.lst_inputs.configure(state=tk.NORMAL, highlightthickness=1 if editable else 0,
                                      bg=THEME["bg_input"] if editable else THEME["bg_card"],  # a list to edit, or plain text
                                      height=3 if editable else max(1, min(3, n_in)))  # (as many lines as it has videos)
            for w in (*self._task_buttons, *self._task_checks, self.btn_task_settings, self.btn_task_output, self.btn_task_trim):
                w.configure(state=state)
            # what can't be used isn't shown: a task that ran (or none selected) reads as plain text
            for b in self._task_buttons:
                if editable:
                    b.pack(side=tk.LEFT, padx=(0, 2))
                else:
                    b.pack_forget()
            for b in (self.btn_task_settings, self.btn_task_output, self.btn_task_trim):
                if editable:
                    b.grid()
                else:
                    b.grid_remove()
            if editable or task is None:
                self.lbl_task_steps.grid_remove()
                self.task_steps_flow.grid()
            else:
                self.task_steps_flow.grid_remove()
                merge_txt = [f"Merge {len(task['inputs'])} videos"] if len(task["inputs"]) > 1 else []
                self.lbl_task_steps.config(text=" → ".join(merge_txt + [n for k, n in (("compress", "Compress"), ("audio", "Extract audio"),
                                                                                       ("whisper", "Transcribe")) if (task.get("steps") or {}).get(k)]) or "—")
                self.lbl_task_steps.grid()
        finally:
            self._loading_details = False

    def editable_task(self) -> Optional[Dict]:
        task = self.selected_task()
        return task if task is not None and task["status"] == "Pending" else None

    def _task_changed(self, task: Dict, refresh_details: bool = False):
        self.update_job_row(task)
        self.save()
        if refresh_details:
            self.show_task_details(task)
        else:
            self._set_task_settings_text(self.settings_summary(task))

    def on_task_name(self):
        if self._loading_details:
            return
        task = self.editable_task()
        name = self.var_task_name.get().strip()
        if task is None or not name or len(task["inputs"]) < 2:
            return
        task["name"] = re.sub(r'[\\/:*?"<>|]', "_", name)
        if task.get("output_auto", True):
            task["output_dir"] = self._default_output_dir(task["inputs"], task["name"])
            self._set_output_text(task["output_dir"])
        self._task_changed(task)

    def on_task_steps(self):
        if self._loading_details:
            return
        task = self.editable_task()
        if task is None:
            return
        task["steps"] = {"compress": bool(self.var_task_compress.get()), "audio": bool(self.var_task_audio.get()),
                         "whisper": bool(self.var_task_whisper.get())}
        self._task_changed(task)

    def task_input_move(self, direction: int):
        task = self.editable_task()
        sel = self.lst_inputs.curselection()
        if task is None or not sel:
            return
        i = sel[0]
        j = i + direction
        if not (0 <= j < len(task["inputs"])):
            return
        task["inputs"][i], task["inputs"][j] = task["inputs"][j], task["inputs"][i]
        self._task_changed(task, refresh_details=True)
        self.lst_inputs.selection_set(j)

    def _task_input_add(self):
        task = self.editable_task()
        if task is None:
            return
        files = [f for f in self._ask_videos("Add videos to this task (they will be merged)") if f not in task["inputs"]]
        if not files:
            return
        was_single = len(task["inputs"]) == 1
        task["inputs"].extend(files)
        if was_single:
            task["name"] = self._merge_name(task["inputs"])
        if task.get("output_auto", True):
            task["output_dir"] = self._default_output_dir(task["inputs"], task["name"])
        task["info"] = f"{len(task['inputs'])} videos"
        self._task_changed(task, refresh_details=True)

    def _task_input_remove(self):
        task = self.editable_task()
        sel = self.lst_inputs.curselection()
        if task is None or not sel or len(task["inputs"]) <= 1:
            return
        del task["inputs"][sel[0]]
        if len(task["inputs"]) == 1:
            task["name"] = Path(task["inputs"][0]).stem
            task["info"] = ""
            self._probe_tasks_async([task])
        else:
            task["info"] = f"{len(task['inputs'])} videos"
        if task.get("output_auto", True):
            task["output_dir"] = self._default_output_dir(task["inputs"], task["name"])
        self._task_changed(task, refresh_details=True)

    def use_current_settings(self):
        ind = self._get_selected_indices()
        tasks = [self.jobs[i] for i in ind if self.jobs[i]["status"] == "Pending"]
        if not tasks:
            return
        snap = self.app._settings_snapshot()
        for t in tasks:
            t["settings"] = dict(snap)
            self.update_job_row(t)
        self.save()
        self.show_task_details(self.selected_task())
        self.app.lbl_status.config(text=f"Applied the current Settings to {len(tasks)} task(s).")

    def _task_change_output(self):
        task = self.editable_task()
        if task is None:
            return
        f = self.app._ask_directory("Output folder for this task", task["output_dir"])
        if f:
            task["output_dir"] = f
            task["output_auto"] = False
            self._task_changed(task, refresh_details=True)

    # ----- selection / opening -----
    def open_selected_folder(self):
        task = self.selected_task()
        if task is not None:
            p = Path(task["output_dir"])
        elif self.app.active_doc is not None:
            p = self.app.active_doc.out_dir
        else:
            p = Path(self.app.var_output_dir.get()).expanduser()
        while not p.exists() and p != p.parent:
            p = p.parent
        self.app._open_externally(p)

    def _open_selected_transcript(self):
        task = self.selected_task()
        if task is None or not task.get("doc_path"):
            self.app.lbl_status.config(text="This task has no transcript yet.")
            return
        try:
            self.app._render_doc(TranscriptDocument.load(Path(task["doc_path"])))
            self.app.notebook.select(self.app.tab_preview)
        except Exception as exc:
            self.app._append_log(f"Could not load transcript: {exc}", "ERROR")

    def _on_task_double_click(self, event=None):
        task = self.selected_task()
        if task is not None and task.get("doc_path"):
            self._open_selected_transcript()

    def on_job_selected(self, _event=None):
        task = self.selected_task()
        self.show_task_details(task)
        if task is None:
            return
        doc_path = task.get("doc_path")
        if doc_path and Path(doc_path).exists() and (self.app.active_doc is None or str(self.app.active_doc.path) != doc_path):
            try:
                self.app._render_doc(TranscriptDocument.load(Path(doc_path)))
            except Exception as exc:
                self.app._append_log(f"Could not load transcript: {exc}", "ERROR")

    # ================================================================== running
    def start(self):
        if self.worker is not None and self.worker.is_alive():
            self.app._append_log("Pipeline is already running.", "WARN")
            return
        pending = [j for j in self.jobs if j["status"] == "Pending"]
        if not pending:
            self.app.lbl_status.config(text=kbd("No pending tasks. Add videos (⌘O) or a merge task first."))
            return
        empty = [t["name"] for t in pending if len(t["inputs"]) < 2 and not any((t.get("steps") or {}).values())]
        if empty:
            self.app.lbl_status.config(text=f"'{empty[0]}' has no steps ticked — choose at least one step in Task Details.")
            return
        if not self.app._gpu_preflight(pending):
            self.app.lbl_status.config(text="Not started. Help ▸ Test GPU shows why the GPU is not available.")
            return
        self.app._stop_whisper_worker()  # the tasks get the GPU and memory to themselves
        config = {
            "tasks": json.loads(json.dumps(pending)),
            "output_dir": self.app.var_output_dir.get(),
            "hf_token": self.app.var_hf_token.get(),
            "conf_high": 0.85, "conf_med": 0.60, "conf_poor": 0.40,
        }
        self.app._sync_token()
        self.app._save_settings()
        self.save()
        self.stop_event.clear()
        self.worker = PipelineWorker(config, self.app.msg_queue, self.stop_event)
        self.worker.start()
        self.app.btn_stop.config(state=tk.NORMAL)
        self.app.btn_run.config(state=tk.DISABLED)
        self.app.notebook.select(self.app.tab_console)

    def stop(self):
        if self.worker is not None and self.worker.is_alive():
            self.stop_event.set()
            self.app._append_log("Stopping pipeline…", "WARN")
