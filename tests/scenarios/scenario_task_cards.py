"""The task cards: which steps a task has, how far each is from what the pipeline reports, and the list's calls
(insert, select, delete) that the queue makes."""
import os
import sys
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2  # noqa: F401,E402
from condense.gui.task_cards import step_progress, task_steps  # noqa: E402


def ok(msg):
    print("  ✓", msg)


ALL = {"compress": True, "audio": True, "whisper": True}
print("[1] the steps of a task")
assert task_steps({"inputs": ["a"], "steps": ALL}) == ["compress", "audio", "whisper"]
assert task_steps({"inputs": ["a", "b"], "steps": ALL}) == ["merge", "compress", "audio", "whisper"]
assert task_steps({"inputs": ["a"], "steps": {"compress": True, "audio": False, "whisper": False}}) == ["compress"]
ok("a single video: compress, audio, transcribe; a merge first merges; Compress (right-click) only compresses")

print("[2] how far each step is")
t = {"inputs": ["a"], "steps": ALL, "status": "Running", "stage": "HandBrake 42% (310 fps)"}
assert step_progress(t) == {"compress": ("run", 0.42), "audio": ("todo", 0.0), "whisper": ("todo", 0.0)}
t["stage"] = "Stage 4: Transcribing 30%"
assert step_progress(t) == {"compress": ("done", 1.0), "audio": ("done", 1.0), "whisper": ("run", 0.3)}
t["stage"] = "Stage 3: Extracting Audio"
assert step_progress(t)["audio"][0] == "run" and step_progress(t)["compress"] == ("done", 1.0)
t.update(status="Failed", stage="Error: Whisper failed")
assert step_progress(t)["whisper"][0] == "fail"
t.update(status="Completed", stage="Done ✓ · 27% checked")
assert set(step_progress(t).values()) == {("done", 1.0)}
t.update(status="Pending", stage="Queued")
assert set(step_progress(t).values()) == {("todo", 0.0)}
m = {"inputs": ["a", "b"], "steps": ALL, "status": "Running", "stage": "Stage 1: Normalizing a.mp4..."}
assert step_progress(m)["merge"][0] == "run" and step_progress(m)["compress"] == ("todo", 0.0)
ok("HandBrake 42 % fills compress; Stage 3 / 4 fill audio and transcribe after it; failed in red; done all green")

print("[3] the list answers the queue's calls")
import tkinter as tk  # noqa: E402  (the stand-in)
from condense.gui.task_cards import TaskCards  # noqa: E402


class App:
    f = {"body": type("F", (), {"metrics": lambda self, k: 16})(), "small": type("F", (), {"metrics": lambda self, k: 13})()}


class Queue:  # (TaskCards is given the queue: its tasks, and the app's fonts through it)
    app = App()
    jobs = [{"id": "t1", "inputs": ["a"], "steps": ALL, "status": "Pending"},
            {"id": "t2", "inputs": ["b"], "steps": ALL, "status": "Completed"}]


root = tk.Tk()
cards = TaskCards(root, Queue())
fired = []
cards.bind("<<TreeviewSelect>>", lambda e=None: fired.append(cards.selection()))
cards.insert("", tk.END, iid="t1", text="demo_G1D1", values=("Queued",), tags=("Pending",))
cards.insert("", tk.END, iid="t2", text="demo_G2D1", values=("27% checked",), tags=("Completed",))
assert cards.get_children() == ("t1", "t2") and cards.exists("t2")
cards.selection_set("t2")
assert cards.selection() == ("t2",) and fired[-1] == ("t2",)
cards.selection_add("t1")
assert set(cards.selection()) == {"t1", "t2"}
cards.item("t1", values=("Running 5%",), tags=("Running",))
assert cards.rows["t1"]["values"] == ("Running 5%",)
cards.delete("t2")
assert cards.get_children() == ("t1",) and cards.selection() == ("t1",)
ok("insert, item, select (and the selection event), delete — as the queue used the Treeview")
print("TASK CARDS PASSED")
