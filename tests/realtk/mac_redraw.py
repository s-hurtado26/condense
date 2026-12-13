"""Why large redraws are slow on the Mac: Edit ↔ Code takes 2–2.6 s there (0.2–0.3 s on Linux), scrolling the coded
text 9× longer than with Show ▾ all off. Each part is turned off on its own, to find which one costs the time.

Prints a table (also to $GITHUB_STEP_SUMMARY). Informational: nothing is asserted.

    PYTHONPATH=src:tests/realtk python tests/realtk/mac_redraw.py      (Linux: xvfb-run)
"""
import os
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("CONDENSE_WORK") or tempfile.mkdtemp(prefix="mac_redraw_"))
os.environ["CONDENSE_WORK"] = str(WORK)
os.environ.setdefault("HOME", str(WORK / "home"))
Path(os.environ["HOME"]).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))

ROWS = []


def pump(app, seconds=0.0):
    end = time.perf_counter() + seconds
    app.update()
    while time.perf_counter() < end:
        app.update()
        time.sleep(0.01)


def ms(app, fn, repeat=3):
    """Median ms of fn() and the redraw after it."""
    got = []
    for _ in range(repeat):
        pump(app, 0.05)
        t = time.perf_counter()
        fn()
        app.update_idletasks()
        app.update()
        got.append((time.perf_counter() - t) * 1000)
    return statistics.median(got)


def row(label, value):
    ROWS.append((label, value))
    print(f"  {label:<72} {value:8.1f} ms", flush=True)


def main():
    import perf_long as pl
    from condense.core import coding as cod
    from condense.core import project as proj
    from condense.gui.app import CondenseApp
    import random

    study = WORK / "Study"
    folder = study / "Day 1" / "Group 1" / "Session Recordings" / "G1D1_session"
    folder.mkdir(parents=True)
    proj.create_project(study)
    proj.update_project(study, levels=["Day", "Group"])
    doc = pl.make_session(folder)
    cbk = cod.Codebook.for_project(study)
    codes = [cbk.add(n) for n in ("Making", "Materials", "Help", "Ideas", "Rules", "Feelings", "Play", "Tools")]
    cbk.save()
    words = [(si, wi, w) for si, s in enumerate(doc.segments) for wi, w in enumerate(s["words"])]
    random.seed(3)
    for _ in range(500):
        i = random.randrange(0, len(words) - 12)
        a, b = words[i][2], words[i + random.randint(2, 10)][2]
        cod.add_coding(doc, random.choice(codes), a["start"], b["end"], a["wid"], b["wid"])
    for _ in range(100):  # codings by time (◆ lines), as in perf_long.py
        a = random.uniform(0, 5 * 3600 - 60)
        cod.add_coding(doc, random.choice(codes), a, a + random.uniform(3, 40))
    doc.save()
    from condense.core import sections as seclib
    sd = seclib.load(study)
    sd["days"]["Day 1"] = [{"name": f"Section {k}", "start": k * 2400.0, "end": (k + 1) * 2400.0} for k in range(7)]
    seclib.save(study, sd)

    app = CondenseApp()
    app.geometry("1500x950+20+20")
    pump(app, 1.0)
    app.editor.open_at(doc.path)
    pump(app, 1.0)
    app.notebook.select(app.tab_preview)
    app._set_tx_mode("code")
    pump(app, 1.0)
    app._set_tx_mode("edit")
    pump(app, 0.5)
    ct, pt = app.code_mode.text, app.editor.preview_text
    show = app.code_mode.var_show

    def set_show(**kw):
        for kind, on in kw.items():
            show[kind].set(on)
            app.code_mode.show_changed(kind)

    def wheel(txt, n=20):
        txt.yview_moveto(0.4)
        app.update()
        t = time.perf_counter()
        for _ in range(n):
            txt.yview_scroll(3, "units")
            app.update()
        return (time.perf_counter() - t) * 1000 / n

    def switch_pair():
        return ms(app, lambda: app._set_tx_mode("code")), ms(app, lambda: app._set_tx_mode("edit"))

    tk_ver = f"{app.tk.call('info', 'patchlevel')} {app.tk.call('tk', 'windowingsystem')}"
    print(f"Tk {tk_ver}; {len(doc.segments)} segments, {ct.count('1.0', 'end', 'lines')[0]} lines in Code mode", flush=True)

    print("\nEdit ↔ Code", flush=True)
    a, b = switch_pair()
    row("Edit → Code, as it is", a)
    row("Code → Edit, as it is", b)
    for label, kw in (("codes off (no underline)", {"codes": False}), ("episodes off (no tints)", {"episodes": False}),
                      ("comments off", {"comments": False}),
                      ("all off", {"codes": False, "episodes": False, "comments": False})):
        set_show(**kw)
        a, b = switch_pair()
        row(f"Edit → Code, {label}", a)
        row(f"Code → Edit, {label}", b)
        set_show(codes=True, episodes=True, comments=True)

    print("\nEdit ↔ Code from the middle of the transcript, a segment open (as in perf_long.py)", flush=True)
    app._set_tx_mode("edit")
    pump(app, 0.3)
    pt.yview_moveto(0.5)
    pump(app, 0.3)
    app.editor.select_span(len(app.editor.word_spans) // 2)
    pump(app, 0.3)
    import cProfile
    import io
    import pstats
    prof = cProfile.Profile()
    prof.enable()
    t0 = time.perf_counter()
    app._set_tx_mode("code")
    t1 = time.perf_counter()
    app.update_idletasks()
    app.update()
    t2 = time.perf_counter()
    prof.disable()
    row("Edit → Code from the middle (the call)", (t1 - t0) * 1000)
    row("  … and the redraw after it", (t2 - t1) * 1000)
    out = io.StringIO()
    pstats.Stats(prof, stream=out).sort_stats("cumulative").print_stats("condense|tkinter", 18)
    print("\n".join("      " + ln[:150] for ln in out.getvalue().splitlines() if ln.strip())[:6000], flush=True)
    row("Code → Edit from the middle", ms(app, lambda: app._set_tx_mode("edit"), 1))
    row("Edit → Code from the middle, again", ms(app, lambda: app._set_tx_mode("code"), 1))
    row("Code → Edit from the middle, again", ms(app, lambda: app._set_tx_mode("edit"), 1))
    print("\nEach text measured again on its own (its padding changed, then sync: every line)", flush=True)

    def remeasure(txt):
        def go():
            px = int(txt.cget("padx"))
            txt.configure(padx=px + 1)
            app.tk.call(txt._w, "sync")
            txt.configure(padx=px)
            app.tk.call(txt._w, "sync")
        return ms(app, go, 1) / 2

    app._set_tx_mode("code")
    pump(app, 0.3)
    row("Code mode's text: every line measured", remeasure(ct))
    app._set_tx_mode("edit")
    pump(app, 0.3)
    row("Edit mode's text: every line measured", remeasure(pt))
    counts = {tg: len(pt.tag_ranges(tg)) // 2 for tg in pt.tag_names() if pt.tag_ranges(tg)}
    print("  (Edit's tags, ranges: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:14])
          + ")", flush=True)
    counts = {tg: len(ct.tag_ranges(tg)) // 2 for tg in ct.tag_names() if ct.tag_ranges(tg)}
    print("  (Code's tags, ranges: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:14])
          + ")", flush=True)
    print(f"  (characters: Edit {len(pt.get('1.0', 'end'))}, Code {len(ct.get('1.0', 'end'))}; "
          f"Edit's lines: {pt.count('1.0', 'end', 'lines')[0]}, display lines {pt.count('1.0', 'end', 'displaylines')[0]}; "
          f"Code's: {ct.count('1.0', 'end', 'lines')[0]}, {ct.count('1.0', 'end', 'displaylines')[0]})", flush=True)
    print(f"  (widths: Edit's text {pt.winfo_width()} px, Code's {ct.winfo_width()} px)", flush=True)
    for group in (("HIGH", "MED", "LOW", "POOR"), ("SEG_HDR",), tuple(t for t in pt.tag_names() if t.startswith("SPK")),
                  tuple(t for t in pt.tag_names() if t.startswith("EPC"))):
        saved = {tg: pt.tag_ranges(tg) for tg in group}
        for tg in group:
            pt.tag_remove(tg, "1.0", "end")
        row(f"Edit mode's text, without {'/'.join(group)[:40] or 'nothing'}", remeasure(pt))
        for tg, rngs in saved.items():
            for k in range(0, len(rngs), 2):
                pt.tag_add(tg, rngs[k], rngs[k + 1])
    f_t = app.f["transcript"]
    print(f"  (fonts: transcript {app.tk.call('font', 'actual', f_t)}; small {app.tk.call('font', 'actual', app.f['small'])})",
          flush=True)
    print(f"  (Edit mode's text: {len(pt.tag_names())} tags, {pt.count('1.0', 'end', 'lines')[0]} lines; "
          f"Code mode's: {len(ct.tag_names())} tags)", flush=True)
    row("Edit mode's text: sync() after the window 1 px narrower",
        ms(app, lambda: (app.geometry("1499x950"), app.update_idletasks(), app.tk.call(pt._w, "sync"),
                         app.geometry("1500x950")), 1))

    print("\nThe window 1 px narrower, Edit mode, from the middle with a segment open — areas hidden one at a time",
          flush=True)
    app._set_tx_mode("edit")
    pump(app, 0.3)

    def narrower():
        return ms(app, lambda: (app.geometry("1499x950"), app.update_idletasks(), app.update(),
                                app.geometry("1500x950")), 1) / 2

    def profiled(label, fn, top=22):
        import cProfile
        import io
        import pstats
        prof = cProfile.Profile()
        prof.enable()
        fn()
        app.update_idletasks()
        app.update()
        prof.disable()
        out = io.StringIO()
        st = pstats.Stats(prof, stream=out)
        st.sort_stats("tottime").print_stats("condense", top)
        st.sort_stats("ncalls").print_stats("condense", 12)
        print(f"  [profile: {label}]", flush=True)
        print("\n".join("      " + ln[:170] for ln in out.getvalue().splitlines()
                        if ln.strip() and not ln.strip().startswith(("Ordered", "List reduced"))), flush=True)

    row("as it is", narrower())
    profiled("the window 1 px narrower, Edit mode", lambda: (app.geometry("1499x950"), app.update_idletasks(), app.update(),
                                                            app.geometry("1500x950")))
    hides = []
    vf = app.video_frame if app.__dict__.get("_video_panel_shown") else None
    if vf is not None:
        hides.append(("the video column", lambda: app.tx_paned.paneconfigure(vf, hide=True),
                      lambda: app.tx_paned.paneconfigure(vf, hide=False)))
    hides.append(("the segment editor", lambda: app.editor.tx_edit_panel.grid_remove(), lambda: app.editor.tx_edit_panel.grid()))
    if app.tl_frame.winfo_manager() == "panedwindow":
        hides.append(("the timeline", lambda: app.right_area.paneconfigure(app.tl_frame, hide=True),
                      lambda: app.right_area.paneconfigure(app.tl_frame, hide=False)))
    hides.append(("the side panel", lambda: app.paned.paneconfigure(app.side_left, hide=True),
                  lambda: app.paned.paneconfigure(app.side_left, hide=False)))
    for label, hide, unhide in hides:
        try:
            hide()
            pump(app, 0.5)
            row(f"without {label}", narrower())
            unhide()
            pump(app, 0.5)
        except Exception as exc:  # noqa: BLE001
            print(f"  ({label}: {exc})", flush=True)
    try:
        for _label, hide, _u in hides:
            hide()
        pump(app, 0.5)
        row("without all of them", narrower())
        for _label, _h, unhide in hides:
            unhide()
        pump(app, 0.5)
    except Exception as exc:  # noqa: BLE001
        print(f"  (all: {exc})", flush=True)
    if vf is not None:
        app.tx_paned.paneconfigure(vf, hide=True)
        pump(app, 0.5)
        row("Edit → Code, without the video column", ms(app, lambda: app._set_tx_mode("code"), 1))
        row("Code → Edit, without the video column", ms(app, lambda: app._set_tx_mode("edit"), 1))
        app.tx_paned.paneconfigure(vf, hide=False)
        pump(app, 0.5)
    profiled("Code → Edit from the middle", lambda: (app._set_tx_mode("code"), app.update(), app._set_tx_mode("edit")))

    print("\nButtons: a window of 80, made 1 px narrower (the rounded backgrounds are small images ttk stretches)",
          flush=True)
    import tkinter as tk
    from tkinter import ttk
    from condense.gui import rounded
    style = ttk.Style(app)
    big = {}
    from condense.gui.theme import THEME as T
    for name, (w, h) in (("Big", (220, 64)), ("Mid", (60, 30))):
        try:
            img = rounded.photo(app, T["bg_soft"], side=w, height=h)
            big[name] = img
            style.element_create(f"Test{name}.background", "image", img, border=rounded.RADIUS + 1, padding=0, sticky="nsew")
            style.layout(f"Test{name}.TButton", [(f"Test{name}.background", {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
            style.configure(f"Test{name}.TButton", **{k: v for k, v in (style.configure("Tool.TButton") or {}).items()})
        except Exception as exc:  # noqa: BLE001
            print(f"  ({name}: {exc})", flush=True)
    for label, st in (("Tool.TButton, as now (14 px image, 2 px middle)", "Tool.TButton"),
                      ("plain TButton (clam, no image)", "TButton"),
                      ("rounded, 60×30 image", "TestMid.TButton"), ("rounded, 220×64 image", "TestBig.TButton")):
        top = tk.Toplevel(app)
        top.geometry("900x600+40+40")
        for k in range(80):
            ttk.Button(top, text=f"Button {k}", style=st).grid(row=k // 8, column=k % 8, padx=3, pady=3, sticky="ew")
        for c in range(8):
            top.columnconfigure(c, weight=1)
        pump(app, 0.5)
        row(f"80 buttons: {label}", ms(app, lambda: (top.geometry("899x600"), app.update_idletasks(), app.update(),
                                                     top.geometry("900x600")), 3) / 2)
        top.destroy()
        pump(app, 0.2)
    widgets, kinds = 0, {}

    def walk(wdg):
        nonlocal widgets
        for c in wdg.winfo_children():
            if c.winfo_ismapped():
                widgets += 1
                key = c.winfo_class() + ("/" + str(c.cget("style")) if c.winfo_class().startswith("T") and
                                         "style" in c.keys() and c.cget("style") else "")
                kinds[key] = kinds.get(key, 0) + 1
            walk(c)
    walk(app)
    print(f"  (the main window: {widgets} widgets on screen; most: "
          + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])[:12]) + ")", flush=True)

    print("\nThe parts of a switch, by hand (Code mode shown)", flush=True)
    app._set_tx_mode("code")
    pump(app, 0.3)
    paned = app.code_mode.split  # (Code mode: the codebook | the coding view)
    row("cd_text unmapped and mapped again (pack_forget / pack)",
        ms(app, lambda: (ct.pack_forget(), app.update_idletasks(), ct.pack(side="left", fill="both", expand=True))))
    w0 = ct.winfo_width()
    row("cd_text 1 px narrower (its frame's width)", ms(app, lambda: paned.paneconfigure(app.code_mode.body, width=w0 - 1), 1))
    row("cd_text 1 px wider again", ms(app, lambda: paned.paneconfigure(app.code_mode.body, width=w0), 1))
    row("cd_text.sync() after a width change (all lines measured)",
        ms(app, lambda: (paned.paneconfigure(app.code_mode.body, width=w0 - 1), app.tk.call(ct._w, "sync")), 1))
    paned.paneconfigure(app.code_mode.body, width=w0)
    pump(app, 0.3)
    for label, kw in (("episodes off", {"episodes": False}), ("codes off", {"codes": False})):
        set_show(**kw)
        row(f"cd_text 1 px narrower and sync(), {label}",
            ms(app, lambda: (paned.paneconfigure(app.code_mode.body, width=w0 - 1), app.tk.call(ct._w, "sync")), 1))
        paned.paneconfigure(app.code_mode.body, width=w0)
        set_show(codes=True, episodes=True, comments=True)
        pump(app, 0.3)
    try:
        for k in range(8):
            ct.tag_config(f"EPB{k}", lmargincolor="", rmargincolor="")
        row("cd_text 1 px narrower and sync(), episodes tinted but no margin colours",
            ms(app, lambda: (paned.paneconfigure(app.code_mode.body, width=w0 - 1), app.tk.call(ct._w, "sync")), 1))
        paned.paneconfigure(app.code_mode.body, width=w0)
        for k, tint in enumerate(app.code_mode.ep_tints):
            ct.tag_config(f"EPB{k}", lmargincolor=tint, rmargincolor=tint)
    except Exception as exc:  # noqa: BLE001
        print(f"  (margin colours: {exc})", flush=True)

    print("\nScrolling, ms per wheel step", flush=True)
    row("Code mode, as it is", wheel(ct))
    for label, kw in (("codes off (no underline)", {"codes": False}), ("episodes off (no tints)", {"episodes": False}),
                      ("comments off", {"comments": False}), ("all off", {"codes": False, "episodes": False, "comments": False})):
        set_show(**kw)
        row(f"Code mode, {label}", wheel(ct))
        set_show(codes=True, episodes=True, comments=True)
    for k in range(8):
        ct.tag_config(f"EPB{k}", lmargincolor="", rmargincolor="")
    row("Code mode, episodes tinted but no margin colours", wheel(ct))
    for k, tint in enumerate(app.code_mode.ep_tints):
        ct.tag_config(f"EPB{k}", lmargincolor=tint, rmargincolor=tint)
    ysc = ct.cget("yscrollcommand")
    ct.configure(yscrollcommand="")
    row("Code mode, without the margin redrawn on each step", wheel(ct))
    ct.configure(yscrollcommand=ysc)
    ct.yview_moveto(0.4)
    pump(app, 0.2)
    t = time.perf_counter()
    for _ in range(20):
        app.code_mode.draw_stripes()
    row("  the margin's Python alone (_cd_draw_stripes, no redraw)", (time.perf_counter() - t) * 1000 / 20)
    t = time.perf_counter()
    for _ in range(20):
        app.code_mode.draw_stripes()
        app.update_idletasks()
    row("  the margin and its redraw", (time.perf_counter() - t) * 1000 / 20)
    print(f"  (the margin: {len(app.code_mode.stripes.find_all())} canvas items, {app.code_mode.stripes.winfo_width()}×"
          f"{app.code_mode.stripes.winfo_height()}; pens placed on the text: "
          f"{len([c for c in ct.winfo_children() if c.winfo_manager() == 'place'])})", flush=True)
    app._set_tx_mode("edit")
    pump(app, 0.3)
    row("Edit mode, as it is", wheel(pt))

    print("\nThe window 1 px wider", flush=True)
    for mode in ("edit", "code"):
        app._set_tx_mode(mode)
        pump(app, 0.3)
        row(f"in {mode.capitalize()} mode", ms(app, lambda: app.geometry(f"{1500 + (int(time.time() * 10) % 2) + 1}x950"), 3))
    app.destroy()

    lines = [f"### Mac redraw — {platform.system()} {platform.machine()}, Tk {tk_ver}", "", "| | ms |", "|---|---:|"]
    lines += [f"| {label} | {value:.1f} |" for label, value in ROWS]
    table = "\n".join(lines)
    print("\n" + table, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(table + "\n\n")
    print("MAC REDRAW DONE", flush=True)


if __name__ == "__main__":
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("CONDENSE_PERF_TIMEOUT", "420")), exit=True)
    main()
