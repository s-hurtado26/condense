"""How much a subtitle over the video costs per frame with this Tk: a 960×540 picture changed again and again (as while
playing), with nothing over it, with the old subtitle (a Text placed over it, which made playing lag on the Mac),
and with the one now (a few labels). Prints milliseconds per frame; fails when the labels cost more than the Text
did or more than a frame's 40 ms."""
import sys
import time
import tkinter as tk
import tkinter.font as tkfont

FRAMES = 60
W, H = 960, 540


def ppm(shade: int) -> bytes:
    row = bytes([shade, (shade * 3) % 256, (255 - shade)]) * W
    return b"P6\n%d %d\n255\n" % (W, H) + row * H


root = tk.Tk()
root.geometry(f"{W + 40}x{H + 60}+20+40")
label = tk.Label(root, bg="#000000", bd=0)
label.pack(padx=20, pady=20)
images = [tk.PhotoImage(data=ppm(s), format="ppm") for s in (40, 120, 200)]
words = "Robin  we built a raft with sticks and tape and then we tested it in the big blue tub".split()


def run(name: str, change_words) -> float:
    label.configure(image=images[0])
    root.update()
    t0 = time.perf_counter()
    for i in range(FRAMES):
        label.configure(image=images[i % 3])
        if i % 8 == 0 and change_words is not None:  # (a new word about 3 times a second)
            change_words(i // 8)
        root.update()
    ms = (time.perf_counter() - t0) / FRAMES * 1000
    print(f"{name:<34} {ms:6.1f} ms a frame", flush=True)
    return ms


bare = run("the picture alone", None)

font = tkfont.Font(family="Helvetica", size=20)
text = tk.Text(root, height=2, wrap=tk.WORD, bg="#000000", fg="#e5e7eb", relief=tk.FLAT, bd=0, highlightthickness=0,
               padx=12, pady=4, font=font)
text.tag_configure("all", justify=tk.CENTER)
text.tag_configure("cur", foreground="#ffffff", underline=1)
text.place(in_=label, relx=0.5, rely=1.0, y=-10, anchor="s", relwidth=0.86)


def text_words(k):
    text.configure(state=tk.NORMAL)
    text.delete("1.0", tk.END)
    for i, w in enumerate(words):
        text.insert(tk.END, w + " ", ("cur", "all") if i == k % len(words) else ("all",))
    font.configure(size=20 + (k % 2))  # (it set the font's size at every word)
    text.configure(state=tk.DISABLED)


old = run("with the Text over it (before)", text_words)
text.place_forget()

f1 = tkfont.Font(family="Helvetica", size=20)
f2 = tkfont.Font(family="Helvetica", size=20, underline=1)
box = tk.Frame(root, bg="#000000", padx=12, pady=4)
line = tk.Frame(box, bg="#000000")
line.pack()
parts = [tk.Label(line, text="", font=f, bg="#000000", fg="#e5e7eb", bd=0, padx=0, pady=0) for f in (f1, f2, f1)]
for p in parts:
    p.pack(side=tk.LEFT)
box.place(in_=label, relx=0.5, rely=1.0, y=-10, anchor="s")


def label_words(k):
    c = k % len(words)
    for p, t in zip(parts, (" ".join(words[:c]) + " ", words[c], " " + " ".join(words[c + 1:c + 6]))):
        if p.cget("text") != t:
            p.configure(text=t)


new = run("with the labels over it (now)", label_words)
print(f"Tk {root.tk.call('info', 'patchlevel')} {root.tk.call('tk', 'windowingsystem')}: picture {bare:.1f} ms, "
      f"Text {old:.1f} ms, labels {new:.1f} ms", flush=True)
root.destroy()
if new > max(old, bare + 2.0) * 1.05 or new > 40.0:
    sys.exit(f"the subtitle labels cost {new:.1f} ms a frame (the Text: {old:.1f}, the picture alone: {bare:.1f})")
print("OVERLAY TIMING OK")
