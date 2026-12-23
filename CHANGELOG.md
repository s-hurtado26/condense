# Changelog

## 0.68.2 — 2026-12-23

Themed in-window menu bar for Linux and Windows matching all 7 colour themes with smooth hover navigation.

- **Themed menu bar on Linux and Windows:** replaced Tk's unstyled Motif/Win95 `tk.Menu` bar on Linux and Windows with a
  flat, theme-aware in-window menu bar backed by Condense's `PopupMenu` (matching all 7 colour themes and eliminating
  XWayland hover flicker). macOS keeps its native global menu bar unchanged.

## 0.68.1 — 2026-12-23

Fix the Linux dock / sidebar icon on Wayland and X11 desktops.

- **Linux dock / sidebar icon on Wayland & X11:** set Tk's `className="Condense"` (`WM_CLASS=("condense", "Condense")`)
  on the main window so GNOME Wayland and other Linux desktops match running windows to `StartupWMClass=Condense` in
  `condense.desktop` and display the Condense icon instead of a generic gear.

## 0.68.0 — 2026-12-23

REFI-QDA (`.qdpx`) project export, optional `faster-whisper` (CTranslate2 + Silero VAD) backend, and Linux NVIDIA NVENC hardware video compression.

- **REFI-QDA (`.qdpx`) project export (`Export ▾ ▸ REFI-QDA Project (.qdpx)…`):** export a project's hierarchical codebook
  (colours, definitions, memos), coded transcript passages with exact character offsets, comments/memos, and document
  attributes as a standards-compliant REFI-QDA 1.0 archive for MAXQDA, ATLAS.ti, NVivo, and QualCoder — with optional
  pseudonymisation.
- **`faster-whisper` (CTranslate2) + Silero VAD backend:** optional high-speed Whisper backend (*Settings ▸ Advanced
  audio & model options ▸ Backend ▸ `faster-whisper (GPU / CPU — fast, VAD)`*) with built-in Silero VAD (`vad_filter=True`),
  automatic CUDA `float16` / CPU `int8` selection, persistent worker model caching, and graceful fallback to
  `openai-whisper` if not installed. Install with `pip install "condense[faster-whisper]"` or `pip install faster-whisper`.
- **Linux NVIDIA NVENC hardware video compression:** added `auto_h265` (probes NVIDIA NVENC and VA-API on Linux, falling
  back cleanly to CPU), `nvenc_h265`, and `nvenc_h264` to Linux video encoders alongside existing `av1_nvenc` support on
  RTX 40+ GPUs, with live ffmpeg encoder probing (`has_ffmpeg_nvenc` / `ffmpeg_vaapi_works`) and header NVENC status.
  Linux with NVIDIA GPUs is now promoted from preview to a main platform.

## 0.67.0 — 2026-12-22

New app icon, 7 colour themes, Command Palette (`⌘K`), customisable markers, a calmer Settings tab, portable cross-OS media paths, and internal streamlining.

- **New app icon and unified cross-platform icon pipeline (`platform/icon.py`):** replaced the video-player play-triangle
  icon with a 2-arc crimson **C** monogram framing vertical qualitative-coding stripes. macOS (`.icns`), Linux (`.svg`),
  Windows (`.ico`), and the runtime window icon (`iconphoto`) now all render from the same module.
- **Portable media paths across macOS, Linux, and Windows:** transcripts now store relative POSIX paths whenever linked
  videos or extra cameras live inside the project folder or parent directory, and older absolute paths from another OS
  fall back to matching files inside the synced study folder.
- **Calmer Settings tab:** inactive options stay hidden until needed (Custom video encoder fields appear only when Goal
  is *Custom*, Output folder appears only when saving to a subfolder is off, the Hugging Face token appears only for
  pyannote, and rare audio/model options live under *Advanced audio & model options*).
- **Command Palette (`⌘K` / `Ctrl+K`):** fuzzy-search actions, exports, transcripts in the open project, and codebook
  codes from one keyboard-driven launcher (`View ▸ Command Palette…`).
- **Customisable transcription markers:** add, edit, remove, and rebind quick markers globally or per project
  (`Edit ▸ Insert Marker ▸ Customise Markers…` or the editor's `⋯ ▸ Insert marker` menu).
- **7 colour themes (`View ▸ Appearance`):** choose from 3 dark palettes (*Dark*, *Dusk*, *Ocean Dark Teal*) and 4 light
  palettes (*Standard Light*, *Paper*, *Sepia*, *Sage*), with theme-aware transcript highlights, speaker colours, and
  timeline tints persisted across restarts.
- **Under the hood (code streamlining):**
  - Extracted the Whisper & speaker diarization runner out of an embedded string template into a normal Python module
    (`asr/_runner_body.py`), still assembled cleanly with `chunking.py` for external Whisper virtual environments.
  - Split `Timeline` (`timeline_geom.py`, `timeline_draw.py`) and `CodeMode` (`codebook_panel.py`, `coding_stripes.py`)
    into focused component parts, matching `TranscriptEditor` and `VideoArea`.
  - Detached standalone modal dialogs (`storage_ui`, `video_export_ui`, `subtitles_ui`, `maxqda_copy`) from
    `CondenseApp`'s mixin chain.
  - Hardened `scenario_windows` so hiding `HandBrakeCLI` keeps Homebrew's `ffmpeg` reachable on macOS.

## 0.66.0 — 2026-12-13

The first release since 0.41.4: a large clean-up and speed-up of the whole app (step by step in CHANGELOG.md, 0.42.0–0.65.0),
and a way back if anything in it gives you trouble.

**New: Help ▸ Install Another Version…** lists Condense's releases with their notes and installs the one you choose
— an earlier one, to go back if an update gives you trouble, or forward again. Your transcripts, projects, codebooks
and settings are kept, and open in either (checked against 0.41.4: everything saved now opens there unchanged).

**What changed since 0.41.4, in short**
- **One transcript for Edit and Code mode.** Switching changes only what is around it; opening a long session and
  the first switch to Code mode are faster.
- **The codebook is a tab in the side panel** (Project | Tasks | Codes). Code mode brings it up; the side panel's ◂
  hides it while you transcribe. Code mode shows cut segments struck through, and can show the confidence colours
  (Show ▾ ▸ Confidence colours, off at first).
- **Every window acts the same way:** Escape closes it, Enter presses its main button, it opens centred over the main
  window.
- **Questions that delete, replace, rename or move default to No,** with a warning sign; errors also go to the
  Console tab.
- **The same action has the same name** in every menu.
- **Faster on the Mac:** buttons, scrollbars and the slider draw quickly; switching modes no longer rebuilds the
  window.
- **Nothing you typed is lost without a word:** saving before quitting, updating or renaming says so if it fails, and
  a damaged settings file is kept.
- **On Linux, saving uses the desktop's own file window,** like adding videos; paging down in Code mode no longer
  hangs.
- **The overview of days, sections and episodes is a layout of *Report…*,** and *Report…* can save the pictures full
  size.
- Under the hood: the main window's areas are parts of their own, background work and errors go one way, and a much
  larger set of checks runs on Linux, Windows and the Mac (Tk 8.6 and 9) for every change.

**Going back to 0.41.4,** if you need to: Help ▸ Install Another Version… in this version; or in a terminal,
`~/.condense/install.sh --update --version v0.41.4` (macOS, Linux) or
`& "$HOME\.condense\install.ps1" -Update -Version v0.41.4` (Windows, PowerShell). Help ▸ Check for Updates brings
this version back when you're ready.

## 0.65.0 — 2026-12-13

- **Code mode can show the words' confidence colours,** as Edit mode does: Show ▾ ▸ Confidence colours. Off at first
  (Code mode stays as it was) and remembered. With them on, switching between the modes is a little quicker too: they
  needn't be turned plain and back.

## 0.64.0 — 2026-12-13

The codebook in the side panel. (Speed, step three, part two.)

- **The codebook is a tab in the side panel,** next to Project and Tasks (Project | Tasks | Codes). Switching to Code
  mode brings it up; going back to Edit mode shows the tab you had before. The side panel's ◂ hides it with the rest,
  and its strip has a Codes label to bring it back.
- **The transcript keeps its width in both modes,** whatever the window's size: nothing beside it comes or goes. So
  switching never wraps a long transcript again, and the video keeps its width too.
- The codebook's own fold (◂ / ▸) and its width setting are gone: the side panel's width is the codebook's.

## 0.63.0 — 2026-12-13

One transcript for Edit and Code mode. (Speed, step three.)

- **Edit and Code mode show the same transcript,** in one text, instead of each drawing all of it in a text of its own.
  Switching changes only what is around it: the segment editor or the codings under it, the checked bar or the codes'
  stripes beside it, and each mode's marks. A 5-hour session is laid out once instead of twice: opening it and the
  first switch to Code mode are faster (on Windows 1.2 → 0.6 s and 0.75 → 0.35 s).
- **The codebook column folds away:** ◂ at its top folds it to a thin strip, ▸ brings it back, and the app remembers.
  It takes its room from the video beside the transcript (the video keeps at least 360 px), so the transcript keeps its
  width. When the video can't give all of it, the transcript is a little narrower in Code mode and is wrapped again at
  each switch (on the Mac with Tk 9 and a 5-hour session about half a second); folding the codebook avoids that.
- In Code mode **cut segments are shown struck through,** as in Edit mode (they were left out).
- The codings list takes the segment editor's height, and gives way on small screens.
- The codebook's width is no longer dragged with a divider; it keeps the width it had.

## 0.62.2 — 2026-12-13

Start-up, measured part by part. (Speed, step two.) Everything looks and works the same.

- **Two new timing checks run on every CI platform** (informational): `tests/realtk/startup_parts.py` (the imports,
  every build step of the window, the first layout and draw) and `tests/realtk/startup_layout.py` (what each area of
  the window costs the first layout). Start-up is fast with Tk 8.6 (on screen after ~0.5 s on Linux and the Mac,
  ~0.9 s on Windows). With Tk 9.1 on the Mac it takes ~1.9 s, most of it Tk making the window's widgets.
- **The scroll frame (the Settings tab, and some windows) does its work only while it is on screen and when something
  changed,** with the scroll region set once when Tk is idle. In a fair comparison on the same machine it made no
  measurable difference to start-up; it stays as tidier behaviour.
- Tried and left out: hiding the window while it is built. With Tk 9 the gain was within the runners' noise, and with
  Tk 8.6 on the Mac it moved Code mode's view after a speaker key.

## 0.62.1 — 2026-12-13

A faster test suite. (Speed, step one.) The app is unchanged.

- **The end-to-end scenarios run side by side,** as many at a time as there are processors. They share nothing (each
  has its own copy of the media and its own home folder); one after another they took about 70 s.
- **The test of the quality search no longer encodes for real:** it checks how the search chooses, and each sample
  is now a file of the right size written at once (51 s → under 1 s). The real encoder is still tested by the others.
- The test camera clip is 10 s instead of 14 (still long enough that the size sample comes from the middle).
- Locally (2 processors) the suite went from 4 min 6 s to 2 min 30 s.

## 0.62.0 — 2026-12-13

The video, a part of its own. (Components, step six: the last of the main window's areas.) Everything looks and works
the same.

- **The video is a component** (`VideoArea`, held by the app as `app.video`): the preview synced to the player,
  the video window (one big and the others small, beside the transcript or in a window of its own) and a session's
  other videos with their sound and syncing. It is made of three parts, each in its own module: the preview and
  linking (`video.py`), the video window (`video_stage.py`) and more videos of a session (`video_sources.py`).
- Its names lost the `video` prefix (`app.video.refresh`, `.screen`, `.frame`); the 92 used elsewhere are its
  interface.
- The main window's areas are now all components: the task queue, the project panel, Edit mode, Code mode, the
  timeline and the video. What stays with the app is what they share: the open transcript, saving and undo, the
  mode, the player, the windows and menus.
- A performance check printed "video stream: off" whatever the stream did (it asked for a property by name); it now
  reads it.

## 0.61.0 — 2026-12-13

The timeline, a part of its own. (Components, step five.) Everything looks and works the same.

- **The timeline is a component** (`Timeline` in `gui/coding_timeline.py`, held by the app as `app.timeline`): the
  ruler, frames, who speaks, the episodes and the code lanes, with its zoom, scrubbing, marks and pictures. Its names
  lost the `cdt` prefix (`app.timeline.redraw`, `.state`, `.canvas`); the 57 used elsewhere are its interface.
- The player shares only the playhead's position with it, which stays the player's.

## 0.60.0 — 2026-12-13

Code mode, a part of its own. (Components, step four.) Everything looks and works the same.

- **Code mode is a component** (`CodeMode` in `gui/coding_tab.py`, held by the app as `app.code_mode`): the
  codebook, the coded transcript with its lines in the margin, the codings list and their state. Its names lost the
  `cd` prefix (`app.code_mode.render`, `.codebook()`, `.state`); the 50 used elsewhere are its interface.
- **The Code | Edit switch belongs to the Transcript tab** (`transcript_tab.py`), not to Code mode.
- **A new test checks that whatever the app looks up by name, the app sets.** A lookup by a name that moved finds
  nothing, silently. It found two things the move had missed (the timeline asking for Code mode's state, and two of
  Code mode's own records kept on the app), both fixed before release, and one line left over from the task list's
  old status dots (they went when tasks became cards), removed.

## 0.59.0 — 2026-12-13

Edit mode, a part of its own. (Components, step three.) Everything looks and works the same.

- **Edit mode is a component** (`TranscriptEditor`, held by the app as `app.editor`): the transcript's text, the
  segment editor under it, Edit's toolbar, its keys, selection, the checked bar, notes, and changing segments. It is
  made of four parts, each in its own module: drawing and the segment editor (`editor.py`), changing segments
  (`segments.py`), moving and selecting (`navigation.py`), and checked marks, markers and speakers
  (`review_marks.py`). It reaches the rest of the app through `self.app`.
- **What stays with the app** is what Edit and Code mode share: the open transcript, saving and undo, the mode, and
  the player.
- **What other parts use is its interface,** without an underscore (62 names, such as `render_doc`, `select_span`,
  `load_segment_into_editor`, `save_segment_edit`, `rerender`). Nothing was kept on the app to forward to it.
- **Two slips found by the tests before release, now checked for:** the editor first asked itself for the mode (so it
  would have redrawn while you code), and compared a key's window with itself (so Ctrl+Enter, check and next, stopped
  working). A new test checks that a component asks the app for the app's things.
- The component tests now cover a component made of several modules.

## 0.58.0 — 2026-12-13

The Transcript tab sorted, so the editor can become a part of its own. (Components, step three, part two.) Everything
looks and works the same.

- **The Transcript tab's layout is a module of its own,** `gui/transcript_tab.py`: the Code | Edit switch, the summary
  line with the text size, and the pane beside the video where Edit and Code mode lie one above the other (and how it
  keeps steady while the window is dragged). The editor module had built all of it.
- **The player builds its own row** (play, speed, follow, the time) and sets its own starting state.
- **Reopening a transcript where you left off** sits with moving between segments (`navigation.py`), not with saving
  and undo. `history.py` is now only saving, exports, undo and backups, for Edit and Code mode alike.
- The editor module keeps what is Edit mode's own: its toolbar, the segment editor, the transcript text, its keys,
  drawing, selection, the checked bar and notes.

## 0.57.0 — 2026-12-13

Each module does one job: the player only plays. (Components, step three, part one.) Everything looks and works the
same.

- **The player module only plays now:** playing and pausing, speed, skipping, going to a time and following along in
  the transcript. Half of it was other things, which now sit where they belong:
  - **Changing segments** (saving what is typed, reverting, inserting, deleting, splitting at a word, merging, and
    saving before quitting) is a module of its own, `gui/segments.py`. It will be part of the editor.
  - **The speakers window** sits with the speaker chips and number keys, in `review_marks.py`.
  - **Open Transcript and Re-export** sit with opening projects, in `project.py`.
  - **The timeline's own helpers** sit with the timeline, in `coding_timeline.py`.
- Typed times are read with the one `parse_time` everywhere; the app's alias for it is gone.
- **A test checks that no method is defined in two of the app's mixins,** so moving code can't change which one runs.

## 0.56.0 — 2026-12-12

The project panel, a part of its own. (Components, step two.) Everything looks and works the same.

- **The project panel is a component** (`ProjectPanel` in `gui/project_panel.py`), held by the app as
  `app.project_panel`, not one of the mixins the app is made of. It keeps its own state: its rows and cards, the
  folded sessions, the arrangement and its caches. It reaches the rest of the app through `self.app`.
- **What other parts call is its interface,** without an underscore: `build`, `refresh`, `select`, `activate`,
  `mark_open`, `update_doc`, `menu` and so on. Its private names lost their `_pp_` prefix, since they now live inside
  it. Other parts ask `project_panel.ready` instead of looking for its tree by name.
- **The test that keeps the queue a part of its own now covers every component:** the app doesn't mix it in, no code
  outside it reaches a private name, and its attributes are looked up by name only on it. Before converting, every
  lookup by name was searched for first, so none was missed this time.
- **A new test checks that everything a component asks of the app exists.** The panel's two colours (the open
  transcript's strip and the selected row) were first left behind as the app's; the real-Tk check caught it on CI,
  before release.
- The panel's right-click menus and its questions are given the main window, as Tk needs; the test that checks
  this for the queue covers the panel too.

## 0.55.0 — 2026-12-12

The task queue, a part of its own. (Components, step one.) Everything looks and works the same.

- **The task queue is a component** (`QueuePanel` in `gui/queue_panel.py`), held by the app as `app.queue`, not one
  of the 38 mixins the app was made of. It keeps its own state: the tasks, the worker running them and the task
  details' widgets. It reaches the rest of the app through `self.app`.
- **What other parts call is its interface,** without an underscore: `add_tasks`, `new_task`, `start`, `stop`,
  `save`, `show_task_details` and so on (30 names). Everything else is private to it, and a test checks that no code
  outside reaches a private name.
- **What wasn't the queue's moved to where it belongs.** The app's message loop went to the background-work module.
  The snapshot of the Settings tab for new tasks, the export formats, the output folder and the token went to the
  Settings tab. The system check at start-up went to the GPU check.
- The task cards are given the queue (its tasks), not the whole app.
- Two lookups by name that the move first missed are fixed (found on the Mac CI check, before release): the task
  cards scroll with the wheel and trackpad again, and choosing several tasks says "N tasks selected" again. A test
  now checks lookups by name too.
- The task queue's right-click menu and its "Compress anyway" question are given the main window again, as Tk needs
  (found before release, while converting the project panel). A test checks for this, and the real-Tk check now
  opens the menu.

## 0.54.0 — 2026-12-12

Where names and settings come from. (The interface, step eight.) Everything looks and works the same.

- **Every module says where its names come from.** The interface's 38 modules imported everything through one
  shared module (`from _common import *`), and six others did the same with the core helpers. Each now imports what
  it uses, from where it is defined; the shared module is gone.
- **Two missing names fixed on the way:**
  - Opening a transcript whose text needed matching to its timed words called a helper that wasn't imported (a
    method of the same name hid it from the checks).
  - Since 0.50.0, the rounded buttons' colour lookup would have failed on a closed window instead of skipping it.
- **One place for every setting** (`condense/settings.py`): its default, its type and what it is (58 settings). The
  defaults used to be written at each place a setting was read. A setting of the wrong type in the settings file now
  falls back to its default (and says so in the log) instead of reaching the code.
- Tests: no `import *`; every name a function looks up exists, checked scope by scope; every setting used is
  declared, and read without a default of its own.

## 0.53.0 — 2026-12-12

The last long functions, in parts. (The interface, step seven.) Everything looks and works the same.

- **Fixed: closing a window could, now and then, run another window's key handler** (seen as an error in CI on
  Windows and Linux). A timer set on a window that closed before it was due left Tk holding a stale name, which a new
  handler could take over. Timers for windows are now held by the main window and skipped once their window is
  gone; a test keeps it that way.
- **Names & pseudonyms, Project speakers and Videos & clips** are each a class of their own (`NamesWindow`,
  `SpeakersWindow`, `VideosWindow`).
- **The timeline** works out what to draw in four steps: the bands (episodes, sections, pictures, videos, cuts), the
  ruler, the speakers, the code lanes. It then draws the shapes and the rows' names in two steps.
- **Drawing a transcript** is split into tidying a newly opened one, choosing what is shown (a filter, paragraphs or
  segments), building its lines (still only the paragraphs that changed), the summary line, and settling a newly
  opened one.
- **The Settings tab** is built one card at a time.
- No function in the interface is longer than 120 lines now (the longest is 113; there were 22). A test keeps it so.

## 0.52.0 — 2026-12-12

The next five long ones, in parts. (The interface, step six.) They look and work the same.

- **The trim window, Name recordings by pattern and the picture window** are each a class of their own (`TrimWindow`,
  `RenameWindow`, `PictureWindow`), not single functions of 166–199 lines.
- **The trim window's waveform, filmstrip and picture** come back through the app's one way of working in the
  background, not a message type of their own.
- **The menu bar** is built one menu at a time (File, Edit, Queue, View, Playback, Help, and the Mac's app menu), with
  the window's shortcuts bound in their own step. **Code mode** is built in four parts: the codebook, the toolbar,
  the text and the codings list.
- The trim window no longer has an Escape binding of its own: Escape closes it as its close button does.
- Functions over 120 lines: 12 → 7.

## 0.51.0 — 2026-12-12

The five longest windows, each in parts. (The interface, step five.) They look and work the same.

- **Coded passages, Episodes, Find interview clips and Project ▸ Overview** are each a class of their own
  (`RetrievalWindow`, `EpisodesWindow`, `ClipsWindow`, `OverviewWindow`). Each was a single function of 218–270
  lines, its parts sharing one dict. Now each part is its own method.
- **Report…** is built in parts (what goes in, the screenshots, the preset from Coded passages), and writing a report
  is split the same way: the checks, the workbook, the overview.
- The overview's filter and sort are plain functions now, with tests ("group 3" finds Group 3, not Group 1 of a
  13-minute session; Group 2 before Group 10).
- Find interview clips and the Overview no longer carry an Escape binding of their own: Escape closes them as their
  close button does, like every window.

## 0.50.0 — 2026-12-12

The other areas, tidied the same way. (The interface, step four.)

- **All background work runs one way.** That covers 17 places that each started a thread of their own: the system
  check at start-up, checking for and installing updates, exporting clips, trimmed recordings, videos with
  subtitles and MAXQDA copies, finding gaps and interview clips, the project panel and the overview, the trim
  window's pictures, re-running a passage, the background exports, and planning new names. An error in any of them
  now goes to the Console tab with where it happened, instead of being lost. A test keeps new ones on that path.
- **Fixed: the MAXQDA copy wrote to the Console tab from its own thread,** which Tk doesn't allow. It could crash or
  freeze the window on some systems.
- **About 95 more catches narrowed** to what they mean: a window already closed, a widget Tk has but Python doesn't
  know (a combobox's drop-down list), a number typed that isn't one, or a program that couldn't start. Mistakes
  elsewhere now reach the Console tab instead of being silently skipped.
- **The Transcript tab is built in parts** (toolbar, player, info line, transcript area, segment editor, text, keys),
  not one 371-line function; the Workshop sections window is a class of its own, not one 354-line function. Both
  look and work the same.
- The tests' stand-in for Tk now answers like Tk where the broad catches had hidden the gaps: its Tcl interpreter,
  tkinter's constants, and Tk's error for an empty selection.

## 0.49.0 — 2026-12-12

The video area, tidied. (The interface, step three.)

- **The big video and the small ones read their frames the same way.** The big picture had its own copy of the code
  that reads frames from ffmpeg, about 90 lines alongside the small videos' reader. Now it uses that reader too,
  sharper (lanczos) and a few frames ahead, as before. When ffmpeg gives no picture, the reason is shown the same way
  for both.
- **Sync by hand is its own part of the code** (`gui/hand_sync.py`), not one 345-line function. The window is
  unchanged.
- **▾ menus open the same way everywhere.** Under their button, or at the mouse, from one place (`popup_below`,
  `popup_at_pointer`). Before, each had its own position sums and its own catch for a window closed meanwhile; two
  ▾ menus (the picture's code menu and "Add to timeline") had no catch.
- Lining a video up by its sound runs through the app's one way of working in the background, as the rest does.
- **An error in a click, a key or a timer now also goes to the Console tab,** with where it happened. Before, it went
  only to the log file, so a button that did nothing gave no sign why.
- In the video area, catches that hid any error now catch only what they mean: a window already closed (Tk's error),
  or a program that couldn't start. Other mistakes now reach the Console tab instead of being silently skipped.
- Tests check that frames are read in one place and that menus open one way.

## 0.48.0 — 2026-12-12

One way to ask, one name per thing. (The interface, step two.)

- **Questions that delete, replace, rename or move now default to No,** with a warning sign. Before, every question
  defaulted to Yes, so a stray Enter on the Mac deleted a code or replaced text in every transcript. That covers 19
  questions: deleting a code, an attribute, a segment or stored files; merging codes; Replace all; Restore all cuts;
  replacing a clip, a LosslessCut project, MAXQDA copies, subtitled videos or a trim; renaming recordings or a name
  throughout; tidying folders; using the clips' transcripts; marking transcripts; quitting during a run. Questions
  that only start something (transcribe, compress, link a video) still default to Yes.
- **Error messages also go to the Console tab,** so you can read them again after closing the message.
- **The same action has the same name wherever it appears,** as in the menu bar:
  - "Re-run speaker detection…", "Find interview clips in this recording…", "Who is who? (name the detected
    speakers)…", "Add photos to place on the timeline…", "Open transcript…", "Use Current Settings for Selected";
  - the videos window says "Show it big", "Play its sound", "Sync by its sound" and "Sync by hand…", as the
    video's own menu does.
- **The project panel's right-click menu mirrors Export ▸ Video…:** an "Export Video" submenu with its two kinds,
  under the same names ("A copy for MAXQDA (H.264)…", "With subtitles…"). Before, they had names of their own.
- **The speakers above the segment and the recent codes in Code mode are one kind of chip,** with the same size.
  Speakers that don't fit on the row now go in its ⋯ menu, as codes did.
- All messages are made one way (`_confirm`, `_inform`, `_warn`, `_report_error` in `gui/dialogs.py`). A test checks
  that new ones are too.

## 0.47.0 — 2026-12-12

Every window acts the same way. (The interface, step one.)

- **Escape closes every window.** About half of the 48 windows did before. Where a window does something when you
  close it (the trim window removes its preview files, the video window goes back into the main one), Escape does
  the same.
- **Enter presses the window's main (blue) button,** when there is exactly one and you aren't typing in a text box.
  Eight windows did anything on Enter before. In fields that already use Enter (Find, a name to add, the time in
  Sync by hand, the rename patterns), Enter does that field's job and goes no further: it never renames, closes or
  matches by surprise.
- **Every window opens centred over the main window,** on the screen it is on. Before, each opened wherever the
  system put it. The comment window and the video window still open where you last put them.
- All windows are now made one way (`gui/dialogs.py`). A test checks that new ones are too.

## 0.46.0 — 2026-12-12

Faster on the Mac. Measured with a 5-hour session on the Mac in CI (Homebrew Tk 9, what install-mac.sh sets up):

| | before | now |
|---|---:|---:|
| Code → Edit | 2.2 s | 0.36 s |
| Edit → Code | 2.6 s | 0.30 s |
| The first switch to Code mode | 2.8 s | 0.50 s |
| Opening the session | 3.5 s | 1.4 s |
| Start-up, to the first drawn window | 3.7 s | 1.8–2.3 s |
| Scrolling the coded text, a wheel step | 13–15 ms | 4 ms |
| Coding selected words | 1.1 s | 0.36 s |

- **Rounded buttons, scrollbars and the slider were slow to draw on the Mac.** Each is a small image that Tk
  stretches by drawing its middle again and again. With a middle of 2 px, one button took dozens of draws, and on
  the Mac each draw is slow: 80 buttons took 0.3 s to redraw. The images are now large enough to be drawn in one go.
  They look the same: same size, same corners.
- **Switching between Edit and Code mode no longer rebuilds the window.** The two modes now lie one above the other,
  and a switch brings the other to the front. Before, one mode was taken out and the other put in: both texts laid
  out every line again, and the video column moved.
- **Code mode is drawn again only if the transcript changed in Edit mode.** The timeline isn't redrawn on a switch
  (it shows the same in both modes). The coding lines in the margin are drawn once per scroll instead of several
  times.
- With python.org's Python on the Mac (Tk 8.6), scrolling the transcript is about 4× faster (40 wheel steps: 0.76 s,
  was 3.5 s). Code → Edit takes 53 ms (was 0.6 s), and opening the session 0.4 s (was 2.3 s).
- Linux and Windows are faster too: on Linux, Code → Edit takes 50 ms (was 0.2 s), and resizing the window 11 ms
  (was 84 ms).
- *For development:* `tests/realtk/mac_redraw.py` turns each part of a redraw off on its own, on every CI platform.

## 0.45.0 — 2026-12-11

The cleanup, step four: nothing you typed is lost without a word.

- **Saving before quitting, updating or renaming now says so if it fails.** Before, Condense quit, updated or renamed
  anyway, and what you had typed in the open segment was gone. Now it shows the reason and asks whether to go on.
- **A damaged settings file is kept.** A cut-off `settings.json` (a full disk, a crash while saving) used to be
  read as empty, and the next save wrote over it. Condense now starts from the defaults, says so on the Console tab,
  and keeps the old file beside it as `settings.json.broken`. A settings file that can't be saved is reported too.
- **The pictures on the timeline no longer stop getting their thumbnails** after one picture fails to load.
- **Sync by hand:** the precise time showed 59.999 s as `0:00:60.00`. It now shows `0:01:00.00`.
- Failures that were passed over in silence are written to the Console tab: reading a transcript's speakers, opening
  a transcript again after renaming it, the timeline's frames, the trim window's waveform. Closing a window while
  it updates is still quietly fine.
- One parser for typed times (there were three copies). Sync by hand's time display, its list of lines around each
  picture and its word search are now plain functions with their own tests. Three more background jobs use the shared
  helper: the new tasks' video size and length, the timeline's picture thumbnails, and the reference picture.

## 0.44.0 — 2026-12-11

The cleanup, step three: background work and errors.

- **On Linux, paging down in Code mode could make the app hang** and keep a CPU core busy. The margin with the
  coding lines changed its width to fit what was on screen, and that rewrapped the text beside it. A rewrap could
  call for the old width again, so the two kept switching for ever. The margin now only widens while the same
  transcript and *Show ▾* choices are shown. Found by the 5-hour timing test, which never finished on Linux.
- **One failing background message no longer stops all the others.** If handling one message from background work
  raised an error, Condense stopped listening to the rest until a restart: pipeline progress, finished exports and
  test results never arrived. Each message is now handled on its own, and an error is logged with where it happened.
- **Errors in background work are shown, not lost.** Work done in the background now goes through one helper. It
  hands the result back to the window, or logs what failed on the Console tab. This covers the comment report, the
  blocks report, the GPU test, counting the codes of the project, and the memory meter.
- **Failures that don't stop the work are written down.** Before, a failed backup of a transcript or a failed TXT/SRT
  of a linked clip went unnoticed. They now appear on the Console tab as warnings, and in the launcher's log file
  with where they happened.
- Tests now check that right-click and ▾ menus are all the same themed menu. On Linux, Tk's own popup looked like
  another program's.

## 0.43.0 — 2026-12-11

The cleanup, step two: one way to run ffmpeg.

- **Every ffmpeg and ffprobe command is now built and run in one place** (`media/ff.py`), with the same flags
  everywhere. It replaces 45 commands put together by hand in 23 files. A fix there now reaches every use, and a
  test keeps new commands from being built by hand again.
- **The copy for MAXQDA can no longer stall.** ffmpeg's messages went into a pipe that was read only at the
  end. A file that makes ffmpeg warn a lot (some camera files do, for every frame) could fill the pipe, and then
  ffmpeg would wait forever. Long runs (the MAXQDA copy, trimmed copies, subtitles) now write their messages to a
  temporary file.
- **When ffmpeg fails, Condense shows ffmpeg's own last error line,** for example when preparing the sound for
  playback without ffplay. Before, it said only that the command failed.
- No ffmpeg run can read from the keyboard any more (`-nostdin` everywhere). Started from a terminal, some runs
  could wait for input.
- A frame from a video (for reports, the timeline's frames, the trim window, pictures) is grabbed the same way
  everywhere, and the video picture's command is built once instead of twice.

## 0.42.0 — 2026-12-11

The first step of the cleanup: one way to do each thing, and less code that nothing uses.

- **Every export asks where to save with the same window as adding videos.** On Linux, saving a report, a picture or
  the overview opened Tk's old file window, while adding videos already used the desktop's own (GNOME's or KDE's,
  with your drives, bookmarks and recent places). Saving now uses it too, and asks before replacing a file. On macOS
  and Windows nothing changes: the system's own window, as before.
- **The overview of days, sections and episodes is now a layout of *Report…* like the others,** with its options
  under it: how long a column is, the kinds of episode, a row of comment counts. Its days and groups are the ones
  ticked in the transcript boxes above. It used to open a second, older window.
- **In blocks of a few minutes** has its options back under it in *Report…*: how many minutes a block is, and a
  sheet per transcript when there are several.
- ***Report…* can also save the pictures full size,** in a folder beside the Word file (with pictures ticked), as the
  old pictures export did.
- **Removed:** the three old windows *Report…* replaced in 0.38 (the comment report, commentary over time, the
  pictures export; none could be opened from the menus any more), ten functions nothing called, and three settings
  only those windows used: about 290 lines fewer, with the new options in.
- *For development:* `tests/realtk/baseline.py` puts the numbers the refactor is measured by into one table on every
  CI platform: start-up, the main window's redraw, and the timings of the 5-hour session and of playing.

## 0.41.4 — 2026-12-04

- **Sync by hand: *Listen* plays from the exact moment.** It played with ffplay's own seek, which jumps to the
  nearest point the video can be decoded from — often seconds before (a GoPro's or an iPad's keyframes) — so a
  step of 0.5 s, or 0.1 s, often sounded the same. The sound is now cut first, to the sample, and then played.
  *Both together* mixes the two cuts into one sound, so they start at the same instant (two players started one
  after the other were a little apart).

## 0.41.3 — 2026-12-04

- **Sync by hand, by the words said:** under each picture, the lines of its transcript around its moment (the
  current one chosen) — the session's on the left, and on the right the other video's own transcript, if it has
  one. Click a line to go there, or type words you hear and *Find* them; find the same sentence on both sides and
  *Match*. A video with sound but no transcript yet: *Transcribe it, to match by its words* puts it in the queue, and
  its words show in the window (it can stay open) once it is done.
- **Sync by hand, more precise:** steps of ±10 s, ±1 s, ±0.5 s, and a second row of ±0.1 s and ±1 frame — a frame of
  that video's own rate (it was always 1/25 s, so a 60 fps GoPro or iPad video skipped frames); ← → one frame, Shift
  ← → 0.1 s. Each side's time can be typed (1:23.45 or 83.45, Return) to go exactly there, and the window says how
  far apart they are to 1/100 s.
- The times in the window no longer read "0:10:57.".

## 0.41.2 — 2026-12-04

- **The video beside the transcript is tidy again:** "+ Reference picture" was left behind each time the videos were
  laid out again (several of them, one over another); a long file name under a small video (an iPad's
  "RPReplay_Final…") made the row of small videos so wide that it pushed the big picture away. Names are shortened
  to the video's width now (the whole name when you point at it), and a video that isn't synced yet says so with one
  orange *Not synced ▾* (by its sound, or by hand).
- **The small videos fit the column:** under the big picture when a row of them fits there (the big picture a little
  smaller if need be); in a short, wide column, beside
  it in one column, as small as it takes to fit its height; and in a column too small for either, only their names
  under the big picture (click one to show it big) — the big picture keeps the room.
- **Sync by hand:** the *Match* button was off the window: the empty picture on the right made the window far too
  big until it had a picture — and it had none, because an unsynced video opened at the transcript's moment, past its
  own end. It opens at its start now, and a picture that can't be shown says why under it.
- **Sync by hand, by ear:** *▶ Listen* under each picture plays its sound from that moment (4 s), and *▶ Both
  together* plays the two at once — one sound when they are in step, an echo when not.

## 0.41.1 — 2026-12-03

- **Sync by hand, made clear:** the transcript's video on the left and the other video on the right, each with its own
  slider and steps (±10 s, ±1 s, ±1 frame; ← → on the right one), and the words said at the left one's moment. Move
  both to the same moment (a tap on the screen, a hand reaching for it, a clap) and *Match these two moments*; it
  says what that means ("it started 0:11:17 after the transcript"). Then it offers a second moment near the end, with
  both pictures there as synced, to correct how the recording's clock drifts — or *Done*.
- **"not synced — sync…"** under a video that isn't lined up yet: click it for *By its sound* or *By hand…*.
- **Playing beside the transcript no longer lags or gets stuck on the Mac.** Measured in the real app: there, Tk
  draws the whole main window again for any change in it (about 90 ms a time, against 4 ms on Linux), and the big
  picture, each small video and the subtitles each changed it at their own moments — more redraws a second than
  there was time for. Now they change together, once a frame of the big picture; and when the window still can't
  keep up, the big picture plays at fewer frames a second (15 → 10 → 7, back up when it keeps up again) instead of
  making everything wait. In its own window it plays as before.
- Subtitles are a few plain labels instead of a text box, changed only when the words do.
- **Side by side, smoother:** beside the transcript (a column taller than wide) the two are one above the other, each
  the column's width — next to each other they were half of it; a small video clicked goes into the second big place;
  a video beside the big one, or in the grid, gets its pictures at its real size when its place changes (it could
  stay as small as when it was first put there).
- **Two videos big, the ones you choose:** a video's menu has *Show it big beside …* (Side by side, with that one
  beside the big one; kept per transcript) and, on the one beside, *Back to small*.

## 0.41.0 — 2026-12-03

**The video window, made again** — beside the transcript and in its own window (⤢):
- **One big, the others small below:** the session's other videos (an iPad's, a phone's, a second camera) play along
  under the big one, each from its own decoder; click one to show it big. **Side by side** and **Grid** put them next
  to the big one at the same size (*Layout ▾*, or the switch at the top of its own window; kept).
- **Each video's own things are on it:** its name opens its menu (show it big, its sound, its episode, sync again, by
  hand, rename, remove); **♪** plays its sound (again: the transcript's); **‹ ›** move its picture 0.1 s against the
  sound. The row of buttons and chips above the picture is gone.
- **Subtitles (CC):** the words being said, from the transcript, on the big video — the speaker, a line or two at a
  time, the word now underlined. Also *Playback ▾ ▸ Subtitles on the video*.
- **A reference picture** beside the small videos, so the artifact you are looking for is in view: one of the
  timeline's pictures (with its codes), the latest one before the playhead (it follows), or a photo from a folder.
  Click it to open it.
- **One place for the video's things — its ⋯:** add a video from another device, Videos & clips, link or unlink, the
  sharper preview, the sound, subtitles, the reference, pictures of the moment, photos to place, open in QuickTime.
  *Playback ▾* keeps playing only (follow the text, snippets, skip cut parts, go to time), with the video shown, its
  own window, the sound and subtitles.
- **Its own window has a player bar:** where you are (episodes marked; click to go there), back, play, forward, the
  time and episode, subtitles, the sound, the speed.

## 0.40.0 — 2026-12-03

**An episode with a video of its own has a transcript of its own, kept in step with the session** — one rule for the
three ways that happens:
- **A video from another device as an episode** (a phone filming an interview): *Make it an episode…* on the video
  (in *Videos & clips*, or ⋯ above its picture) opens the Episodes dialog with the stretch it shows; on the timeline,
  right-click an episode ▸ *Its own video*. Its transcript is written next to the video (in the folder named like
  it, as when a video is transcribed), on **that video's clock** — as it is synced, drift included — so its subtitles
  and exports fit the phone's video.
- **If that video was transcribed on its own already**, Condense asks: use its text in the session for the episode
  (undo in the session), or write the session's text into it (a backup is kept).
- **An episode exported as a clip** (*Export clip…*) is linked too: its transcript no longer stays as it was when
  exported.
- From then on, **corrections in the session go into the episode's transcript** — text, speakers, checked marks,
  codings and comments, cut parts — and its TXT, SRT … are written again, so the interview's transcript can be
  exported on its own. Synced again or nudged, its times follow. Changed on its own, it is not overwritten (*Videos &
  clips* says so: *Write this transcript into it*).
- *Open its transcript* — on the video, on the episode (right-click on the timeline) and in *Videos & clips*.
- Coded passages, counts and reports don't count an episode's transcript twice when its session is chosen too.

## 0.39.0 — 2026-12-03

**Coded passages and counts across the project** (*Project ▸ Coded Passages & Counts…*, *Passages…* in the codebook,
or right-click a code ▸ *Its passages across the project…*):
- **A table of every coding** of the chosen codes (with their subcodes, if wanted) in the chosen transcripts — the
  project's, narrowed by Day, Group and Type as in the report — with the code, where (Day · Group), the transcript, the
  time, the length, who speaks, the workshop section and the passage with its memo. Click a column's name to sort;
  filter by text (in the passage, memo, section or episode) and by speaker as you type.
- **The row chosen:** its passage, section and episode below; change its memo there; **▶ Play** it; **Go there**
  (or double-click) opens its transcript at it with the coding chosen.
- **Overview:** how often each code is used per transcript, Group or Day, the total and the minutes, and the codes it
  most often overlaps; click a number to list those passages.
- **Codes workbook:** a new layout of *Export ▾ ▸ Report…* (where every export is): every coded passage (with
  pseudonyms, if set), the counts by transcript and by Day, Group …, co-occurrence (code × code) and the codebook with
  each code's count. *Report…* in Coded passages opens it with the codes, transcripts and filters chosen there (only
  the passages shown, or all of them); switch it to *By code* for a code report in Word.
- Opening it again reads only the transcripts that changed.

## 0.38.2 — 2026-12-03

Fine tuning:
- **Sync by hand at two moments:** set a second moment near the end of a long recording (more than two minutes from
  the first) and Condense follows how that device's clock drifts between them. *Use only this moment* starts over.
- **Compress Anyway:** when Condense keeps the original (a copy would not be clearly smaller), the Console says how big
  the copy would be, and right-clicking the task offers *Compress Anyway* — a compress-only task, forced.
- **Pictures:** drag one along its lane to move it (its codes come along); right-click it there to open, code, move to
  the playhead or remove it; **P** takes a picture of this moment (or of the marked stretch), in Edit and Code mode.
- **Timeline:** the codes fold into one line too (▾ Codes); each transcript's zoom is kept for when it is opened again;
  hovering over a picture or a section shows its name.
- **When the sound or the picture can't be played**, the status line says why (ffmpeg's or ffplay's own message)
  instead of nothing; also for the preview in *Trim before transcribing*.
- Clicking a picture's coding in Code mode (the ◆ line) opens the picture.

## 0.38.1 — 2026-12-03

- **Choose where the sound comes from** (*Playback ▾ ▸ Sound from…*, the ⋯ above the picture, or ♪ in *Videos &
  clips*): the transcript's audio (as before), the video shown (it follows the chips above the picture), or one of the
  session's other videos — an iPad's or a phone's is sometimes clearer. Where that video didn't record, the
  transcript's audio plays, and the player switches over by itself where its stretch begins and ends. Kept with the
  transcript; the chosen video's chip shows ♪.

## 0.38.0 — 2026-12-03

- **One Report dialog** (*Export ▾ ▸ Report…*) instead of four: which transcripts (this one, or the project's ticked
  by Day, Group, Type), what goes in (comments, coding memos, the codings of chosen codes with or without subcodes,
  pictures, episodes), and how it is laid out — one entry each (Word), **by code: a code report** (Word, a heading per
  code with its codings from every transcript), in blocks of a few minutes (spreadsheet), or the overview of days,
  sections and episodes (spreadsheet).
- **More screenshots** in the Word reports: frames from **every video of the session side by side** (the room, an iPad,
  a phone), **the photos and pictures placed** in each entry's stretch, a **filmstrip** of 4–8 small frames across a
  long entry, and each entry's **timeline strip with the rest of the timeline** around it — sections, episodes, the
  codes, the pictures. A picture's entry shows the picture itself.
- **One Video dialog** (*Export ▾ ▸ Video…*) instead of four menu entries: which transcripts, then the kind — a copy
  for MAXQDA and any player, with subtitles, without the cut parts (trimmed), or the interviews and phases as clips —
  each then with its own options as before. Export ▾ now has Report…, Video…, pseudonymised transcripts and the open
  transcript's files.
- **Videos & clips** (*Playback ▾*, the ⋯ above the picture, or right-click a session in the project panel): the
  transcript's own video, the session's other videos and the interview clips cut out of it, in one window — how each
  is linked or synced, what part of the session it shows, a clock's drift, a moved file (*Locate…* keeps its sync) —
  with Show, ◂ ▸, sync by sound or by hand, rename and remove on each. Lining up by sound runs the same way everywhere
  (progress, Stop).

Timeline items, tidied (feature review, item 1):
- **+ Add ▾ on the timeline:** a comment, a code (any of the codebook), an episode, a picture or photos — on what is
  selected, the range marked on the timeline, or the playhead. One place for everything you put on the timeline.
- **Episodes can be coded**, like pictures: right-click an episode on the timeline ▸ *Code the episode … with*. It is a
  coding over the episode, counted wherever codings count; it follows the episode when its times change and goes when
  it is removed.
- **Segment notes are comments now.** A note on a segment (the ✎ box under it) is a comment on that segment's words:
  it shows in Code mode with the other comments, in the comment report and the commentary, and still as [Note: …] in
  the TXT and paragraph exports. Notes in older transcripts become comments when they are opened (nothing is lost).
  The reports no longer have a separate *segment notes* box.

## 0.37.2 — 2026-12-03

Tidying (from the feature review):
- *View ▸ Transcript Text Size ▸* Larger / Smaller / Default — one submenu instead of three lines beside the window's
  text size.
- Choosing transcripts (this one, or the project's ticked by Day, Group and Type) is one shared piece now, used by the
  comment report and by the coming report and video-export dialogs.
- The folder template and *Name Recordings by Pattern* use one set of placeholders, explained the same way in both.

## 0.37.1 — 2026-12-03

- **Add an iPad recording (or a phone's, a second camera's) from the project panel:** right-click it ▸ *Add to the
  Session's Timeline* — beside its group's session, Condense opens the session and lines the video up by its sound (or
  asks to sync it by hand). Several selected are lined up one after another. The panel then marks it *▣ on the session's
  timeline*; right-click ▸ *Remove from the Session's Timeline* takes it off again.
- **+ Video** under the picture does the same for any file (it was only under *Playback ▾*).

## 0.37.0 — 2026-12-02

- **Coding pictures.** A picture's window has a Codes row: *+ Code ▾* codes the picture with any code of the codebook
  (or a new one). It is a coding over the picture's moment or stretch, so it counts wherever codings count — the
  codebook's numbers, the coding list, the timeline's lanes, the exports — and moves with the picture, goes when it is
  removed, and is listed with it in *Pictures of the session*.
- **The timeline zooms on the Mac:** two fingers up and down on the trackpad zoom at the pointer, sideways moves the
  timeline (Tk 9 sends the trackpad as its own event, which the timeline didn't listen to); the Mac's mouse wheel zooms
  in smaller steps.
- **No more red ticks for uncertain words on the timeline** — in most sessions there was one in every sentence, and
  they hid the speakers. The transcript still marks those words, and ◀ ▶ go through them.
- **Compression works again for GoPro and phone videos.** The quality check paired each frame of a sample with its
  neighbour at 59.94 fps, so no setting ever "looked the same", the best quality was chosen, and the copy was judged
  not smaller — nothing was compressed. Frames are now compared in order.

## 0.36.0 — 2026-12-01

- **More videos of one session.** An iPad's screen recording, a phone filming an interview or a second camera can be
  shown with the transcript (*Playback ▾ ▸ Add a video from another device…*). Each is lined up by its sound (it may
  start later and cover only part of the session) and checked again every ten minutes for the devices' clocks drifting
  apart. One without sound (an iPad with its microphone off) is synced by hand: pick the moment in it that matches where
  the transcript is, then nudge it by 0.1 s. The recordings' own clocks are not used (GoPros' are often wrong).
- Chips above the picture switch between the videos; the coding timeline shows a lane per video where it has a
  picture (click one to show that video there). The transcript's own video stays the main one for exports and trimming.
- **Pictures on the timeline.** *Picture* (under the video) puts this moment of the shown video on the timeline's new
  Pictures lane — or the stretch marked on the timeline. Only where it is is kept: the image comes from the video at its
  full size when you open or export it, so marking a moment and taking its picture are one step.
- **Photos placed by hand** (a Leica, a phone): *Playback ▾ ▸ Add photos to place on the timeline…*, then place each at
  the playhead or over a marked stretch. Once one is placed, the others from the same camera can follow it by their own
  times (the camera's clock may be wrong; the time between its photos is right) — only when you say so.
- A picture's window: its image large, a title and a note, *Go there*, *Move to the playhead*, *Save image as…*.
- **Export ▾ ▸ Pictures of the session (Word, with the images)**: the pictures in the order of the session, with their
  times, sections, titles and notes, and a folder of the images at full size.
- **The timeline's rows fold away:** click a row's name (▾ / ▸) — sections, video frames, videos, pictures — to keep a
  long session's timeline small. Condense remembers which ones.

## 0.35.3 — 2026-11-30

- **Linking a video no longer gets stuck.** Lining a video up by its sound could wait forever when ffmpeg wrote many
  warnings while reading it. The video was then never linked (sound but no picture), and *Link a video…* did nothing
  until the project was opened again.
- **While a video is being lined up**, the status line shows how far it has got, and clicking *Link a video…* again
  asks whether to stop it (it said nothing before). A 5-hour video takes a minute or more.
- **When ffmpeg can't show a picture**, the video column says why instead of staying black.

## 0.35.2 — 2026-11-30

Faster with long sessions (measured on a 5-hour session: 2,284 segments, 40,000 words, 600 codings, 20 episodes,
7 workshop sections):

- **Giving a segment a speaker** is quick again — in Edit mode about half the time it took, in Code mode a quarter
  (2.4 s → 0.5 s). The transcript hidden behind Code mode is no longer redrawn after every change: it catches up
  when you switch back. Code mode reuses the paragraphs that didn't change, as Edit mode does.
- **Scrolling the transcript:** the transcript isn't laid out again when it's redrawn (its read-only switch did
  that, twice per redraw); the green bar for checked segments only looks at the segments in view and isn't redrawn
  when nothing moved.
- **The timeline** draws one shape per run of pixels for the speakers instead of one per segment (2,992 shapes →
  1,230 for 5 hours), merges overlapping coding bars when zoomed out, and is drawn once per change instead of twice.
- **Saving** a 5-hour transcript takes a third of the time (the file is written with Python's fast JSON writer);
  the exports after a change are written by a Python of their own, so the window doesn't slow down meanwhile.
- Smaller things: word confidence isn't worked out again on every redraw; codings, episodes and speakers find
  their segments by binary search instead of going through all of them; section tags are set up once.

## 0.35.1 — 2026-11-30

- **Workshop sections: Save always in view.** The window grew with every transcript of the day until Save was off the
  screen. Now the day's sessions come first, and the interview clips (and other transcripts without sections) are
  folded under one line — *▸ 21 interview clips and other transcripts* — to unfold when you want to give one sections.
  The list scrolls (also with the mouse wheel or trackpad) once it is long, and Save and Close stay at the bottom.

## 0.35.0 — 2026-11-30

- **Timeline overview** (*Export ▾ ▸ Timeline overview*): the whole project on one sheet — a column per 5 minutes (or
  1, 2, 10 or 15), and for each day a row with its workshop sections, then a row per group with its episodes labelled
  with their times, e.g. *I4: (00:10:56 - 00:13:20)*. Tick the days, groups and kinds of episode; optionally a row
  under each group with how many comments each column has. Excel with the sections' and episodes' colours, or CSV
  with the same text.

## 0.34.3 — 2026-11-30

- **Workshop sections on the timeline** (Transcript tab, Code and Edit mode): a thin band of the sections, with their
  names, right under the time ruler, and a faint line through the lanes where each one starts. Click a name to zoom to
  that section, double-click to play from its start.
- **Section zoom** beside *Whole / Episode / 10 min / 2 min*: the section at the playhead fills the timeline; **‹ ›**
  go to the one before or after — to work through a long session part by part.
- **The whole session above the timeline** (when it has sections, or while you are zoomed in): a strip with the
  sections, the part in view outlined and the playhead; click or drag in it to move there.
- **Every window can go to another screen on the Mac** — Workshop sections, Project settings, the episodes, find,
  re-transcribe and all other dialogs, not only the comment window: they were tied to the main window, and macOS
  doesn't let a tied window leave its screen (it disappeared when dragged there). A dialog that goes behind the main
  window is in the new **Window** menu. (On Windows and Linux dialogs stay above the window they came from.)
- **Workshop sections: choose each section's colour** — click its square for ten colours or *Other…* for any; a name
  keeps its colour on every day. New sections get the next free colour, and it no longer changes with every letter you
  type (the preview handed out a colour to each half-typed name).

## 0.34.1 — 2026-11-30

- **Translations and re-transcriptions start at once after the first:** Whisper stays loaded between re-runs instead of
  loading the model every time (*Settings ▸ Keep loaded*: off, 5 or 10 minutes — the default —, 30 minutes or an hour).
  Measured on an Apple Silicon Mac, a following large-v3 translation of a short stretch took 7 s instead of 26 s. The
  memory meter shows *Whisper … loaded* while it holds the model; running the task queue or quitting frees it; if it
  ever fails, the re-run runs on its own as before.
- **Translate to English** now offers the models that can translate — large-v3 (best), medium (about twice as fast),
  small (fastest) — and remembers your choice, instead of quietly swapping turbo for large-v3.
- **The comment window can go to another screen** (on the Mac it disappeared when dragged there) and opens where you
  left the last one.

## 0.34.0 — 2026-11-30

- **Workshop sections** (*Project ▸ Workshop Sections…*): the agenda of a workshop day — named parts with start and
  end, from the start of the recording — set once for the day and followed by all its groups. A group whose recording
  started later or earlier is shifted; one that ran differently gets its own times; interview clips have none unless
  you choose. *Copy from…* reuses another day's agenda; each name keeps one colour. Separate from episodes.
- **A calmer comment report:** each transcript gets one heading with its length, date, speakers and number of comments,
  and an **overview timeline** of the session — its sections, every comment marked and numbered, interviews as thin
  lines. Each comment's title is just its number, with its range and length in grey — *(1:12:05 – 1:19:40; 7 min
  35 s)* — and its section; under it, a **thin timeline** shows where it sits. The repeated Day/Group/file line and the
  speakers of each comment are gone. The spreadsheet gains a *Section* column.

## 0.33.0 — 2026-11-30

- **Export ▾ in the top bar** (and an *Export* menu): every export in one place — the comment report, commentary over
  time, trimmed video & transcript, video with subtitles, Copy for MAXQDA, interview and phase clips, transcripts with
  pseudonyms, the open transcript's files again. They are no longer spread over *Transcript ▾*, *Project* and *File*.
- **Comment report (Word, with video frames):** *Export ▾ ▸ Comment report* writes
  every comment as an entry of a Word document — its time range and length, the episode, who speaks, one to three
  video frames (start and end by default; one for a comment under 20 s), what you wrote, the codes in that stretch and
  its transcript (none, the first turns, or all of it). For comments of any length, not only 5-minute blocks. Coding
  memos and segment notes can be entries too. For a project, tick the Days, Groups and Types to include; headings by
  Day then Group (or Group first). **Pseudonyms** are used when set. *Also a spreadsheet* writes the same entries,
  numbered alike, as `.xlsx` to sort and filter. Nothing new to install: Condense writes the .docx itself.

## 0.32.2 — 2026-11-29

- **The mouse wheel and the trackpad scroll the Tasks and Project cards again** (and the Settings cards). The Tasks
  cards had no wheel at all; and with the Tk that Homebrew installs on the Mac (Tk 9), two fingers on the trackpad
  arrive as an event of their own, which Condense did not listen to. A test on such a Mac now checks both.
- The status line after a comment pointed to an *Export* menu that doesn't exist: it now says *Transcript ▾ ▸
  Commentary over time* (or *Project ▸ Commentary over Time*).

## 0.32.1 — 2026-11-29

- **Tasks as cards:** each task with its name, a status dot and how far it is, and a bar per step — merge,
  compress, audio, transcribe — that fills as the step runs (green done, blue running, red where it failed). The
  selected task's details open right under its card; a task that ran shows only the lines it has.
- **Episodes, codes and comments at a glance in Code mode** (as in MAXQDA): an episode's text is tinted faintly in
  its colour, with its line in the margin beside the text; codes are thin rounded lines (like the green check line in
  Edit mode), side by side where they overlap; a comment is a ✎ at the end of its line — rest the mouse on it to read
  it, click it to select it. **Show ▾** on the Code bar switches each of the three on and off, and is remembered.
- **A slimmer bottom bar:** the progress line across the whole window is gone; a small rounded bar beside the memory
  meter shows how far something is while it runs — tasks, **re-transcribing** (it never showed there before), Copy for
  MAXQDA and subtitles — and goes away when it is done. *Run Pending Tasks* is no taller than the buttons beside it.
- **The thin scrollbars really are thin now — on the Mac too.** Tk's own scrollbar settings were applied after the
  thin ones and replaced them; with the Tk that Homebrew installs (Tk 9) they were 25 px wide. A new test runs on a
  Mac set up as `install-mac.sh` does, so this is checked there from now on.

## 0.32.0 — 2026-11-29

- **Thin scrollbars everywhere**, the same on every system: a 6 px thumb in a faint track (they were massive on the
  Mac). **The mouse wheel over a scrollbar scrolls** its list (it did nothing: you had to drag it), and over the
  transcript's margin too.
- **The video in its own window takes its box with it:** while it plays in a window of its own, the Transcript tab
  has no empty dark column; *Back into the window* brings the column back, as wide as it was.
- **The text-size slider is back** beside "Aa", thin like the speed slider, from **60 %** (was 80 %) to 250 %;
  double-click the size for 100 %. *View ▸ Smaller Text* (the whole window) goes down to 60 % too.
- **Re-transcribing uses the model you chose in Settings** (such as large-v3-turbo): the Re-transcribe dialog always
  started with large-v3, and *Find untranscribed stretches* used the model the transcript was first made with. The
  dialog can still pick another model for one passage; an English version (translate) still uses large-v3.

## 0.31.2 — 2026-11-29

### The keys stay where you work
- **No more lockout:** a tooltip (resting the mouse on a button, or on the segment box) took the keyboard: when it
  went away the keys went nowhere — ↑/↓, Return and typing did nothing until a dialog (such as Insert) was opened
  and closed. Tooltips and pop-up menus no longer take the keys, and on the Mac a click into Condense takes them
  back if no part of it has them.
- **Space and Esc mean the same everywhere:** Space plays / pauses wherever you are in the window unless you are
  typing (it pressed the button clicked last, such as ⟳, again); Esc plays / pauses, and while typing it means
  done — back to the transcript, without starting or stopping playback. No button, check box or slider in the main
  window takes the keys when clicked.
- The segment box has no tooltip any more (its timing hint is on the segment's title).
- A new test works the way you do — ↓ · Return · type · Esc · rest on ⟳ · click the box · type · Esc · click a word ·
  Space, three times over, with nothing forced — on macOS and Linux.

## 0.31.1 — 2026-11-28

### A much faster window in big studies
- **The Project panel is drawn in one go** (one canvas instead of thousands of small widgets): in a study with 210
  recordings resizing the window took 1.7 s, now about 0.2 s; showing the cards, by day or by group, from 1.9 s to
  under 0.1 s.
- **While you drag the window or a divider**, the transcript keeps its width and wraps once when you let go; the
  project's cards and the timeline are drawn again then too, not for every pixel.
- **On macOS, moving the side panel's divider could keep the window busy for ever** (a text that wraps to its width
  and the layout kept changing each other). Fixed.
- **The timeline no longer draws itself again for every video frame that arrives**; toolbars place only what moves;
  recording lengths and the project's episode types are looked up once instead of on every redraw (slow on an
  external drive).

## 0.31.0 — 2026-11-28

### The Project panel as cards
- **By day or by group:** each day has a card per group (or, with the switch, each group a card per day — to follow
  one group through the workshop). In a card the session (**S**), then its interviews (**I**), with their length, how
  far they are checked ("27% checked", "✓ checked", "in Tasks") and their episodes. Headings fold to one line
  (remembered); a bar under the study's name shows transcribed and checked; a blue strip marks the open transcript.
- **Transcribe** right there: a recording without a transcript has a button that puts it into Tasks.
- **Compress a video** from its right-click menu: a smaller copy with the current Settings, next to its transcript
  (which then plays it); nothing is transcribed again.
- **A Project | Tasks switch** (Tasks says how many are waiting) instead of the small tabs; ◂ beside it hides the panel.

## 0.30.2 — 2026-11-28

- **↑ / ↓ through segments is smooth again:** the speaker chips are no longer built anew for every segment (they
  blinked and, held down, lagged) — only their colours change; the row of buttons above them stays put.
- **The video runs down to the timeline;** the segment editor sits under the transcript, as wide as it.
- **The transcript keeps the keys:** clicking ⟲ / ⟳, ▶, *Step ▾*, the switches or ✓ no longer takes the keyboard
  away from it (↑/↓ and Return stopped working); a choice in *Paragraphs* / *Show*, a typed
  speed and the pop-up menus give it back; tooltips can't take it on the Mac.
- **The note is there when you want it:** **N** (or *⋯ ▸ Note…*) opens the note line; segments with a note show it,
  the others don't take the room.

## 0.30.1 — 2026-11-28

### Calmer still
- **Rounded buttons** everywhere (quiet, red, the play button, the Code | Edit and zoom switches), drawn smooth on any
  background; the switches show the chosen part in a pill. **The speed slider** is a thin line with a small round knob.
- **Shortcuts on hover:** buttons say only what they do ("Merge", "Save & next", "Code selection"); their key shows in a
  tooltip.
- **The segment editor in one row:** the segment, the clicked word, then ✓ (green when checked), Split, Merge, Insert,
  Delete, **⋯** (Save, Revert, Re-transcribe, markers) and Save & next. The speaker box is gone: the chips under it set
  the speaker and show it (filled), without outlines. The timing hint is a tooltip on the text box; only what matters
  about a segment (re-transcribed, Whisper wrote something else) still shows under it.
- **The transcript:** speaker and times above a paragraph are small and quiet; checked segments have a thin green bar
  in the margin instead of a ✓ in the text. One info line above it; messages such as "Resumed where you left off" are
  in the status line.
- **Code mode:** the recent codes are at the end of the code bar (one row); the codebook's buttons on one row with ⋯
  and a "Search codes" hint; the codings list fits its pane, with light headings.
- **Tasks:** the list shows the name with a status dot and how far it is — video, steps and stage on hover. A task that
  ran shows its details as plain text (no greyed-out boxes and buttons); the settings fold to one line (click for
  all), the output folder shows its last parts (all of it on hover).
- **Header:** a dot and "GPU ready" (or what is wrong) instead of the hardware list, which is on hover and in Setup &
  Status (a click opens it).
- **One heading style** (Tasks, Codebook, Codings, Timeline, Settings cards); the speed is no longer repeated after the
  time.

## 0.29.0 — 2026-11-28

### A calmer, sleeker window
- **Player:** ⟲ back · ▶ · forward ⟳ by a step you choose once (*Step ▾*: 5, 10, 15 or 30 s, remembered); ⌘[ ⌘]
  (Ctrl+[ Ctrl+]) jump one step, with ⇧ three. The play button is small and the only red one there.
- **Toolbars on one line:** what doesn't fit in a narrow window goes into a **⋯** menu at the row's end, instead of a
  second row (Transcript, Code mode, timeline, tasks; the tasks' ⋯ also holds the task actions).
- **Quiet buttons:** soft, borderless; red only for the main action of a place (Run Pending Tasks, + Videos,
  Save & next). *Code | Edit* and the timeline's *Whole · Episode · 10 min · 2 min* are switches.
- **Tabs underlined**, panels and lists without outlines, thin scrollbars without arrows, a slim progress bar and
  status line.
- **Timeline bar as one strip:** zoom switch, then ▶ ⟳ ✕ (with tooltips); hints only where they help.
- **Info line:** shorter and calmer; the text size is a small *Aa 100 %* — click it for larger, smaller or default
  (also *View ▸*, ⌘⌥+ / ⌘⌥−).

### Fixed
- **Giving a segment the speaker above could send the transcript to its end.** When a word ended up cut off at the
  bottom edge, the view was moved by that cut-off height (a pixel or two) instead of a text line. It now steps by
  whole lines and takes back a step that goes past the screen.

## 0.28.1 — 2026-11-27

- **Re-transcribing or translating a passage on a Mac uses the GPU (MLX) again** for transcripts made on a Windows or
  Linux computer. The re-run took the backend recorded in the transcript ("PyTorch GPU"), which a Mac doesn't have, so
  it ran on the CPU; now the transcript's backend is used only when this computer has it, else this computer's own.
- On a Mac, the message for that case names MLX instead of ROCm/CUDA.

## 0.28.0 — 2026-11-27

### Checked interview transcripts into the session
- **Use the clips' transcripts here** (*Episodes ▸ Find Interview Clips in Recording…*): interviews cut out of a session
  before and transcribed and checked on their own bring their transcripts into the session, at the place found by
  their sound. Text, speakers, checked marks, notes, codings and comments replace the session's stretch (also checked
  segments); session segments over the edges are cut there at word level. One undo step. Speakers new to the session
  are added to it.
- **Linked from then on:** every change of the session in that stretch — text, speakers, checked, codings, comments,
  and undo — is written into the clip's transcript too. A clip changed on its own is not overwritten (the status line
  and the window say so): take it over again, or *Write the session into the clips*.
- The clip's place is the one found by sound: moving the episode's edges later doesn't shift what is written into it.

## 0.27.0 — 2026-11-27

### Name recordings by a pattern
- **Project ▸ Name Recordings by Pattern…**: names that say what a recording is — `final video.mp4` in
  *Day 3 2026-08-12 / Group 4* becomes `G4_Day3_2026.08.12_Session.mp4` — only when you ask for it. A pattern for
  sessions (`G{group}_Day{day}_{date}_{type}{part}` by default) and one for interviews; `{date}` (yyyy.mm.dd) from the
  folder names, else the video's recording date.
- Split recordings get `_part1`, `_part2` …; a video merged in Condense keeps the plain name and its parts are numbered
  in the order they were merged.
- A preview first: leave recordings out, write a name yourself; missing dates, clashes and names that are already right
  are shown. The recording's results folder, transcript, backups, copies (compressed, trimmed, MAXQDA) and exports go
  along, and every link in the project's transcripts is updated. **Undo the last renaming** puts it all back.
- Optionally, new interview clips are named by the new pattern too (the old names stay recognised for numbering);
  `{date}` can be part of a clip name.
- Fixed: the project overview could give a merged video's transcript to one of its parts.

### Steady view
- **The transcript no longer shifts when you give a segment a speaker** (or merge, split, cut): the first line on
  screen stays where it is, as in a document editor, and what changed moves below it (a sentence given to the
  speaker above joins that paragraph). Before, the view kept the clicked word in place, so everything above it slid
  down by a speaker header each time, and a small error added up until the selection left the screen. The view only
  follows the open segment when it would otherwise be out of sight. The same in Code mode.

## 0.26.0 — 2026-11-27

### Comments and commentary over time
- **Comments:** a note on a passage or a stretch of the recording, without a code — e.g. a description of what the
  participants do every 5 minutes. On selected words (Code mode), selected segments (Edit mode), a range marked on the
  timeline, or a whole block (right-click the timeline). **M** in Code mode and on the timeline, **⌘K** / **Ctrl+Shift+K**
  anywhere, *✎ Comment* in the Code toolbar, right-click in both modes. Paragraphs are kept.
- They follow their words through edits like codings, have a *✎ Comments* lane on the timeline (in both modes), a
  stripe in Code mode and a row in the codings list; edit, delete, undo, or turn one into a coding later.
- **Commentary over time** (*Transcript ▾*, *Project ▸ Commentary over Time*): comments, coding memos and segment
  notes as a spreadsheet, in blocks of 1–30 minutes (5 by default). Every block is a row, also empty ones, with one
  video frame from its middle; each comment sits in the block where it starts, with its start, end, speakers and
  passage. For one transcript or the whole project (one sheet, with Day, Group, Type and attributes; optionally a sheet
  per transcript). Excel with frames, or CSV.
- New dependencies, installed by the installer: openpyxl (MIT) and Pillow (MIT-CMU), for the spreadsheet and its
  pictures. Without them (an older installation) the export offers CSV.
- Memos of codings keep their line breaks.

## 0.25.0 — 2026-11-26

0.24.0 was not released on its own: everything below up to 0.23.0 is in this release.

### One workspace: Code and Edit mode
- **The Coding tab is now Code mode of the Transcript tab.** *Code | Edit* at the left of the toolbar, or ⌘E / Ctrl+E,
  switches; ⌘3 opens Edit mode, ⌘4 Code mode. One transcript, one player, one video and one timeline for both, so
  a mistake noticed while coding is fixed without changing tabs: click the word, ⌘E, fix it, ⌘E — you are back where
  you were. The mode you used last is kept.
- **Code mode:** the codebook on the left, the transcript with its stripes, the codings under it, the coding toolbar
  and the recent codes (1–9) in place of the review toolbar.
- **Edit mode:** as the Transcript tab was: the segment editor, speakers, checked, cuts, episodes, Find (which opens
  Edit mode).
- **Speakers in both modes:** ⌃1–9 (Mac) / Alt+1–9 give the speaker to what is selected in the mode you see — in Code
  mode the segments of the selected words, or of the word you clicked. Before, these keys in the Coding tab changed the
  segment that was selected in the (hidden) Transcript tab.
- The video has one place in the tab instead of a column in each tab.

### One timeline
- **The Transcript tab and the Coding tab share one timeline**, under both tabs: frames of the video, speakers,
  episodes, the codes' lanes and the zoom — and, from the Transcript tab's old strip, uncertain words (red ticks),
  checked segments (a green bar) and cut parts (hatched). It is built once and drawn for the tab that is open, so
  switching tabs no longer loads a second timeline; Settings and Console don't show it.
- **Scrubbing:** drag the playhead, or the ruler when the whole recording is shown; the playhead follows and Condense
  jumps once, when the mouse rests or is let go. Dragging anywhere else marks a range to code, as in the Coding tab. A click jumps; ⌘J / Ctrl+J still goes to a typed time.
- **Codings stay where they are after editing in the Transcript tab:** the timeline places them by the transcript as
  it is now, not by what the Coding tab showed last.
- Mark a range and code it by time (I / O, then ↩ or 1–9) from the Transcript tab too.

### Smaller videos: AV1
- **A goal instead of encoder settings** (Settings ▸ Video): *Small: AV1, up to 1080p* is the new default. Camera files
  get several times smaller (often a quarter of the size or less) with the picture as before. Before, the
  default quality was close to lossless for the GPU encoders and the resolution was kept, so copies often came out as
  large as the original, or larger.
- **The best AV1 encoder of the computer:** the GPU on AMD RX 7000 / Intel Arc (VA-API) and recent NVIDIA / AMD / Intel
  cards on Windows, otherwise SVT-AV1 on the CPU (Macs have no AV1 encoder, M5 included). If AMD's encoder pads 1080p
  to 1082 lines (a known driver issue), Condense switches to the CPU.
- **Samples first:** a few short samples estimate the size; with VMAF in ffmpeg they also find the smallest setting that
  still looks the same (within a safe range). Without VMAF, the usual setting for "looks the same" is used — SSIM is not
  used to choose, because on grainy camera footage it rates a blurred copy almost as well as a good one.
- **Never larger:** if a copy would not be clearly smaller (or comes out that way), none is kept and the original is
  used. "1080p" limits the short side, so phone videos in portrait stay 1080×1920. Sound: AAC 128 kbit/s.
- *Compatible: H.264 MP4* for files that play everywhere; *Custom* keeps the encoder settings as before (and tasks saved
  before this version keep theirs).

### Long sessions: coding without waiting
Measured with a 5-hour session (2,300 segments, 600 codings) on a Mac, in the real app:
- **The Coding tab opens in half a second** instead of 19 seconds; coding words, coding by time, changing a code or
  deleting a coding take about half a second instead of 4–6, undo under a second instead of 5, and showing the whole
  recording on the timeline 0.15 instead of 13 seconds. The cause: the timeline worked out the recording's length again
  for every shape it drew — thousands of times, each going through every segment.
- **Coding words doesn't lay out the transcript again** (only highlights, list, stripes and timeline change).
- **The project's code counts are counted in the background**, from the overview's cache (only transcripts that changed
  are read), so the Coding tab no longer waits for every transcript of the study to be read.
- The project's settings and folder are looked up once, not for every episode drawn (slow on network drives); saving no
  longer reads the whole file back first; the video caption doesn't check the disk for every frame.
- **Smaller transcript files:** one segment per line (with its words) instead of one line per word — 40 % smaller,
  quicker to save and back up. They open as before, in Condense and any JSON reader.
- Video playback was measured too: 15 frames/s with the window staying responsive, in the tab and popped out.

### Fixed
- **The video window can go to another screen.** On macOS it disappeared when dragged to a second display: like every
  window, it was tied to the main window, and macOS keeps such windows on their parent's screen.

### MAXQDA
- **Copy for MAXQDA (H.264 MP4)** (Transcript ▾, or right-click transcripts in the Project tab): MAXQDA recommends
  H.264 and may not play AV1. 720p (MAXQDA's advice) or 1080p, timed like the transcript, next to it as
  `<name>_MAXQDA.mp4`; optional, and can be made again any time. Clips exported with *Exact* are H.264 MP4 already.

## 0.23.0 — 2026-11-25

### Platforms
- **Linux with an AMD GPU is now a main platform**, next to macOS on Apple Silicon. NVIDIA, CPU-only Linux and Windows
  stay a preview.

### Coding video on a timeline
- **A real timeline in the Coding tab**, under the transcript and the video: a ruler, frames of the video, who speaks,
  the episodes, and one lane per code (time codings outlined, codings of words solid). Its height can be dragged.
- **Zoom** to the whole recording, the episode at the playhead, or 10 / 2 minutes around it; the mouse wheel zooms where
  the mouse is, Shift+wheel or dragging the ruler moves along, a click jumps there, and it pages along while playing.
- **Code by time without a dialog:** drag a range (or I and O at the playhead), then Return, 1–9 or N — like words.
  Works before the transcript is checked, and for what happens without words.
- **Coding while watching:** with nothing marked, 1–9 starts a coding at the playhead and the same key ends it.
- **Drag a bar's edge** to change a coding (codings of words take the words at the new place). Right-click a bar:
  play, loop, memo, change code, delete, **attach to the words said in it** (or keep by time only).
- **Lanes for the codes you choose** (codebook: right-click ▸ Show on the timeline, marked ◉), like activated codes in
  MAXQDA; until you choose, the codes used in view.
- **Watching closely:** L loops the marked range or a coding, . and , step a frame, > and < a second, X clears the mark;
  *⇔ Video size* gives the video more than half of the tab.

### More room
- **Hide the Tasks / Project panel** (⌘B / Ctrl+B, View menu, or ◂ next to the Tasks tab): it becomes a strip at the
  left, and the Transcript and Coding tabs get the whole width. Click the strip to bring it back; remembered.

### Speakers
- **Detect speakers in a highlighted passage:** right-click ▸ *Detect speakers in this passage…*. Only those segments
  get new speakers, matched to the names already used there.

### Tests
- The playback-speed test counted video stills taken in the background as player restarts, so it failed now and then
  (on macOS); it counts only the player now.

## 0.22.0 — 2026-11-24

### Study overview
- **Project overview is a table:** one row per transcript with Day, Group, Type (session / interview) and Date read
  from the folders and file names, length, % checked, codings and speakers; episodes under their transcript.
- **Filter by typing** (every word has to match: `group 3 interview`, `day 2`), **sort** by any column, and the totals
  of what is shown. *Save as CSV* includes Type, Date, codings and your attributes.
- **Faster with many transcripts:** each row is remembered and only re-read when its transcript changed — also for the
  Project tab.

### Fixed
- **Clicking an episode or interview in the Project tab goes there**, also in a transcript you were already working
  in. It used to jump there and then straight back to where you had left off. The same for episodes in the overview
  and results of Find in all transcripts. Clicking one in the transcript that is already open no longer reloads it, so
  it is instant (also for long sessions) and undo is kept.
- **Lossless clips and cuts stay in sync with their transcript.** For recordings whose internal clock doesn't start at
  0 — common for camera files (.MTS, many MP4/MOV) — lossless episode clips and lossless Cut exports came out
  seconds off: the keyframes were looked up on the file's clock but cut on a clock from 0. MPEG-TS (.MTS) copies also
  keep a little sound from before the keyframe, and a timestamp shift added up to another 0.5 s; both are now measured
  from the written clip. Lossless is now as accurate as the re-encoded export (within a frame or two).

- **Memory no longer piles up while you watch video.** Every pause, jump or click during playback left the video
  preview's ffmpeg running in the background — stuck, but holding its memory (hundreds of MB for a long HD or 4K
  recording with the sharper preview). Over a long session these added up to gigabytes, enough for the system to
  close other programs. Stopped video streams now end for good.

### Memory meter
- **Memory at the bottom right:** what Condense and the programs it started (video preview, playback, transcription)
  use, measured every 10 seconds. Amber ▲ at a quarter of the computer's memory, red ⚠ at 40 %, with one line in the
  status bar and the Console when it gets there (no popups).
- **Click it for the Memory window:** each program's share, the undo history, how much it grew in the last 30 minutes,
  and two ways out — *Free memory*, or *Restart Condense…*, which saves everything and reopens the transcript where you
  were.

### Episode names
- **A new episode's label starts with its name:** for an interview in Group 4 on Day 3, *G4D3_I14* with the number
  selected, so you only type the number. `14` or `I14` is completed to `G4D3_I14` when saved (with a preview while you
  type), and when exporting. Before, a typed `I14` stayed like that until the clip was exported. Short labels from
  before can be completed with one click in the Episodes dialog, and they count as taken numbers.
- **Names for other episode types** (Project Settings ▸ Episode names, e.g. `Phase: G{group}D{day}_P{n}`), numbered
  per group like interviews — for workshops and studies that mark more than interviews.

### Attributes
- **Describe transcripts with attributes** (activity, site, consent, …): set them for several transcripts at once from
  the overview, or define them in *Project ▸ Attributes…*, optionally with a list of values. Renaming or deleting one
  follows in every transcript. Each becomes a column to filter, sort and export.

### Names and pseudonyms
- **Project ▸ Names & Pseudonyms…:** one list of the people in the study — every transcript's speakers, plus people who
  are only talked about.
- **Rename throughout:** speaker labels, the text, the project's speaker lists and exports, in every transcript, after
  showing what will change. Whole words only; other people whose name contains it (*Robin Meyer* when renaming
  *Robin*) are left alone. Codings stay on their words, transcripts keep a backup, the open one can be undone.
- **Pseudonyms** for each person (or numbered suggestions: P01, P02, …), and **export with pseudonyms**: copies of the
  transcripts with every name replaced, while the originals keep the real names.

## 0.21.0 — 2026-11-24

### Video while you work
- **The Coding tab shows the video** next to the transcript, with its own play/pause and ⤢ — for coding what happens,
  not only what is said.
- **⤢ Video in its own window:** as large as you like, on a second screen, full screen (F or double-click). Closing it
  puts the video back into the tab.
- **The picture fills its column** (fitted to width and height, enlarged when the video is small, never distorted) and
  is fitted again when you resize the column or the window. Sharper scaling, and smoother playback (15 instead of 10
  frames per second). The video column starts wider.
- **Playback ▾ ▸ Sharper preview: from the original recording** — the preview decodes the camera's original instead
  of the compressed copy, when the transcript is on its timeline.

## 0.20.0 — 2026-11-24

### Episode clips get their own transcript folder
- **Export clip…** now lays a clip out like transcribing it: `Semi-structured Interviews/G3D1_I1.mp4` and, next to it,
  the folder `G3D1_I1/` with the clip's transcript, its exports and the `.episode.json` record. Before, the exports of
  every clip landed loose in the interviews folder.
- The folder holds a real **`.transcript.json`** timed to the clip: it keeps the corrections, speakers, checked marks
  and notes made in the session transcript, and opens, edits and codes like any transcript. The project overview shows
  the clip as transcribed.
- Exporting the same episode again asks first and keeps the old transcript in `_backups`.

### Long recordings: fewer stretches Whisper skips
- **Settings ▸ Long recordings — Split at pauses if over 1 hour** (the default; also *Always* or *In one go*): Whisper
  transcribes long recordings in pieces of about 4 minutes, cut in the quietest moment, each started fresh with the
  vocabulary. Over hours Whisper otherwise loses track after one bad window and skips or repeats long stretches; now
  such an error stays inside its piece. Long silences are left out (Whisper invents text there); anything with sound
  is transcribed. The pieces are recorded in the transcript's provenance.
- **Transcript ▾ ▸ Find untranscribed stretches…** lists where the recording has voices as loud as the transcribed
  talk but the transcript has nothing, to listen to and re-transcribe one after another (also for transcripts made
  before).
- **Right-click in the transcript ▸ Re-transcribe this passage…** with the times of what you highlighted (or of the
  segment under the mouse); *Play this passage* too.
- Reading a recording's sound (finding clips, linking a video, untranscribed stretches) no longer holds it all in
  memory: 5 hours took ~600 MB.

### Video with subtitles
- **Transcript ▾ ▸ Video with subtitles…** (and right-click transcripts in the Project tab, several at once): a copy of
  the video with the transcript as subtitles, next to the transcript. As a **subtitle track** (seconds, nothing
  re-encoded; switch it on in the player) or **burned into the picture** (always visible; re-encodes). Subtitles are
  made from the words — two lines at most, a few seconds each, the speaker's name when the speaker changes — and leave
  out cut parts.

### Storage
- **Project ▸ Storage (Backups, Leftovers)…** shows what backups, leftovers of interrupted exports and the audio cache
  take, and clears them after asking: keep the newest 10 / 5 / 3 / 1 backups of each transcript, or none.

### Playback speed
- A **slider**, and the speed can be **typed** (1.3, 1.3×, 130 %; 0.5–3×). Playback restarts once when the slider
  rests, not on every move. ⌘⇧. / ⌘⇧, still step through the usual speeds; a typed speed is remembered.

### Menus
- Right-click menus and the ▾ menus are drawn in Condense's own theme on Linux and Windows, and **close when you click
  elsewhere** (on Linux they stayed open), press Esc or switch to another app. ↑/↓, Return, → and ← work in them. On
  macOS they stay the system's own menus.

## 0.19.0 — 2026-11-24

### Long sessions (3–5 hours) stay responsive
- **Corrections no longer redraw the whole transcript.** After saving a segment, changing a speaker, splitting,
  merging, undo …, only the lines that changed are redrawn; the rest stays as it is (also in the Coding tab when you
  code). On a 5-hour session that is one or two lines instead of ~30 000 words. Opening a transcript sends the text in
  a few large pieces instead of one piece per word.
- **Exports of long sessions are written in the background** (from about an hour of conversation): the transcript
  itself is saved at once, the `.srt`, `.vtt`, `.txt` and `.rtf` files a moment later. Quitting waits for them.
  Exports are also faster to write.
- **Dragging along the timeline** moves only the playhead; Condense jumps there once you stop or let go, instead of
  starting a video frame and the player for every mouse movement. The timeline shows the **time under the mouse**.
- **Go to time** (⌘J / Ctrl+J, *Playback ▸ Go to Time…*): type `2:15:30`.
- Video frames are taken one at a time; moving quickly through the transcript only asks for the newest one.
- The timeline draws segments that fall on the same pixels as one shape.
- **Undo needs far less memory:** each undo step is kept compressed. On a 5-hour transcript, 100 steps took ~650 MB;
  now ~110 MB.

### Link a video to a transcript
- **Playback ▾ ▸ Link a video…** (also a button in the empty video panel) shows a video with a transcript that has
  none, without compressing anything again: the original recording of a transcript made from a LosslessCut-trimmed
  video without *Compress*, a video that was moved or renamed, or a separate camera's video that started earlier or
  later. Condense lines it up with the transcript by its sound (each kept LosslessCut part separately, to a few
  hundredths of a second) and saves the link in the transcript; the video file is not changed. *Unlink the video*
  removes the link, and undo works.

## 0.18.0 — 2026-11-24

- Published before the changes of 0.19.0 were merged: the same as 0.17.0 (and it still reports itself as 0.17.0).
  Update to 0.19.0.

## 0.17.0 — 2026-11-23

### Fixed
- **↑/↓ in the transcript on a Mac** move between segments again. The Mac sends arrow keys with its *fn* bit set, and
  Condense took that for a shortcut and ignored them (the same happened on Windows with Num Lock on).
- **Bigger windows on an external monitor:** the window can now grow beyond the size of the Mac's built-in screen, and
  full screen fills the whole display without a dark band, also after switching to another app and back. Condense
  reopens at its last size and place on that monitor when it is still connected.

## 0.16.0 — 2026-11-23

### Moved to github.com/s-hurtado26/condense
- The project's GitHub address changed. Update checks and the installers use the new one; installed copies find it
  through GitHub's forwarding until they have updated to this version.

### Coding (first version)
- A **Coding** tab (⌘4 / Ctrl+4): the project's **codebook** on the left, the transcript with a coloured **stripe** for
  every coding, and the transcript's codings below (time, code, speaker, text, memo).
- **Inductive and evolving:** select words and press **N** for a new code that codes them; **1–9** reuse recent codes;
  subcodes; each code has a colour, definition, *use when* / *not when*, example and memo. **Merge** codes (subcodes and
  memos move along), **split** a code by giving some of its codings a new code, delete codes. The codebook
  (`condense-codebook.json` in the study folder) records every change in its log.
- **Moments without speech:** drag on the timeline, choose a code and describe what happens (materials, devices,
  gestures); shown in the transcript at its time.
- Codings are saved in the transcript, with backups and undo, and stay on their words through corrections, splits,
  merges and re-transcribed passages.

### Under the hood: ready for coding
- Every word now has a permanent id. Corrections, splits, merges, deleted or inserted segments and re-transcribed
  passages keep the ids of the words they don't change, so anything attached to words — codes, coming next — stays on
  the right words. Older transcripts get ids when opened. Tested with thousands of random edits.

## 0.15.0 — 2026-11-22

### Who is who?
- Detected speakers (`SPEAKER_01` …) take over a saved name for the **whole transcript**: right-click a speaker chip ▸
  *All segments of SPEAKER_01 are… Robin*, or the yellow **Who is who?…** chip (also in *Transcript ▾*) to name all
  of them at once — with each one's speaking time, a typical line and ▶ *Listen*. Two labels can get the same name
  (merged). One undo step.

### Windows open in front
- Every window Condense opens comes to the front with the keyboard focus, and stays above the window it was opened from.
  Before, e.g. Speakers opened from the Project overview could appear behind it.

### Split, merge, insert, delete: one click, one key
- The segment editor has buttons again for **Split (S)**, **Merge (M)**, **+ Insert (I)** and **Delete (Del / ⌫)**, and
  the letters work as shortcuts in the transcript (Delete asks first). Re-transcribe, revert and the markers are under
  *More ▾*.

## 0.14.0 — 2026-11-22

### A tidier transcript tab
- **Fewer buttons:** *Transcript ▾* holds open, speakers, speaker detection, episodes, finding interview clips, the
  trimmed export, marking a whole transcript checked and restoring cuts. Review tools stay visible: view, *Show*, *Find*,
  ◀ *Uncertain* ▶, *✂ Cut*, *Episodes*.
- **Playback ▾** holds the player's options (follow the text, snippet on jump, skip cuts, video, open in a video player)
  instead of a row of checkboxes and a hint line.
- **Segment ▾** in the editor holds split, merge, insert, delete, re-transcribe, revert and the markers; *Mark checked*,
  *Save* and *Save & next* stay as buttons.
- **Text size is a slider** (Aa) next to the transcript's summary line; double-click it for 100 %.

### Project tab
- Shows each recording's **length** (measured once with ffprobe and remembered) and each episode's length and start.
- Recordings sort naturally: I4 before I10. More space at the edges of the Tasks and Project tabs.

### Speakers per group
- Each group is its own case: *Project ▸ Speakers (Project and Groups)…* keeps a speaker list for the **whole project**
  (people in every group, e.g. facilitators) and one **per group** (its children). A transcript gets the project's
  speakers first, then its group's — on every day, since Group 1 on Day 2 is the same group as on Day 1. So in Group 1,
  Facilitator is 1, Robin 2, Sam 3; Group 3's children don't appear there.
- The dialog opens on the open transcript's group; right-click a group (or a recording) in the Project tab for
  *Speakers of Group …*. *Add names from transcripts* collects the names already used in that group.

## 0.13.0 — 2026-11-22

### The project, always in view
- A **Project** tab next to *Tasks* shows every recording of the study by day and group — **transcribed or not** —
  sorted into *Sessions*, *Interviews* and *Other recordings* (like screen recordings), with each transcript's progress
  and episodes. The open transcript is highlighted; progress updates as you check segments.
- **Double-click** opens a transcript (or an episode in it); on a recording without a transcript it offers to add it to
  Tasks. Right-click: transcribe several at once, find interview clips in a session, show in folder.
- New transcripts appear when a run finishes. Condense's own copies (compressed videos in result folders) and macOS `._`
  files are not listed.

### Fixed
- **The transcript no longer jumps** when you give a segment another speaker, merge or split segments, cut, or undo.
  The paragraphs regroup after such a change, and the view used to be restored as a fraction of the whole text, which
  then pointed somewhere else. The segment you are working on now stays at the same place on screen.
- The lines above and below the transcript (summary, word info, the segment editor's hint, its buttons and the speaker
  chips) keep a fixed height, so moving with ↑/↓ no longer shifts the layout.

### Editing
- **Mark a whole transcript checked (100 %)** — or not checked — from the right-click menu of the Project tab (several
  at once) or the task list, or *Edit ▸ Mark Whole Transcript Checked*. Cut segments don't count; a backup is kept,
  the edit log records it, and ⌘Z / Ctrl+Z undoes it when the transcript is open.
- **Esc while typing** in the segment box (or the note field) saves and takes you back to the transcript, where ↑/↓ move
  on and Return edits again. Outside the text boxes Esc still plays and pauses.

### Clip names in more than one pattern
- Interview clips named in different ways (`G1D1_I1`, `D1G4_I1`) are all recognised: the patterns are learned from the
  clips already in the interview folders, and the template accepts alternatives (`G{group}D{day}_I{n} | D{day}G{group}_I{n}`).
  New clips use the first; numbering counts all of them.
- A level with a single folder (only `Day 1 …`) is recognised too.

## 0.12.0 — 2026-11-22

Workshops with groups: episodes for interviews and activity phases, projects that follow your folders, and interviews you
already cut out found again in their session by their sound. Projects stay optional — without one, Condense works file
by file as before.

### Episodes: interviews and activity phases
- An **episode** labels a stretch of a recording: the facilitator's interview with a group, or a phase such as
  *Dioramas*. Nothing is removed. Select segments and press **E**, or use *Episodes…* in the transcript toolbar.
- Episodes show as **coloured bands on the timeline** and as **headers in the transcript** (▶ … / ■ end of …), and start
  new paragraphs. Phases you only know roughly can be marked *approximate*.
- **Show ▸ In Interview / In Phase …** moves through only the segments of one kind of episode.
- **Export an episode as a clip** with a transcript timed to it (SRT, TXT, paragraphs for MAXQDA) and an `.episode.json`
  record. Interviews are saved next to the group's other interviews. Exact export now jumps straight to the episode
  instead of decoding the whole recording before it.

### Interviews you already cut out
- **Find interview clips…** (Episodes dialog or Edit menu) finds each clip from the group's interview folder in the
  session recording **by its sound** — to a few hundredths of a second, whatever tool cut it — and adds it as an
  Interview episode labelled with the clip's name. Uncertain matches are marked for checking; running it again updates
  instead of duplicating. The session's sound is read once and cached.

### Your folder structure, as a template
- *Project ▸ Project Settings* describes the study's structure as templates, read from your folders when the project is
  created: `{Day}/{Group}/Session Recordings` and `{Day}/{Group}/Semi-structured Interviews/G{group}D{day}_I{n}`.
  Presets (*Workshops*, *Interview study*, *One folder*), a live example, and *Read from my folders*.
- `{n}` numbers a group's interviews **across all days**. A new interview marked with **E** or exported as a clip gets the
  next name (e.g. `G1D2_I14`) and goes into the group's interview folder; *Find interview clips* looks exactly there.
- **Tidy Unsorted Folders** (Project menu) is a plan first: for each file in a …Unsorted folder, where it belongs and why.
  Duplicates, unrecognised names and missing folders stay put. Nothing moves until you confirm; moves are recorded in
  `condense-moves.json` and can be undone.

### Projects follow your folders
- Levels are read from folder names: `Day 1 2026-08-10/Group 1/…` gives *Day* and *Group*. Media folders inside a group
  stay part of it.
- **Consent forms** and **…Unsorted** folders are skipped: never opened or listed.
- **Project ▸ Project Settings…**: name, levels, skipped folders and episode types (Interview, Phase, Plenary …).
- The **overview is a tree** — Day ▸ Group ▸ transcript ▸ episodes — with totals per day and group; double-click an
  episode to go to it. The CSV has a column per level.

### Reviewing
- **Transcript text size:** *A−* / *A+* in the transcript toolbar (80–250 %), Ctrl/⌘ + scroll wheel over the transcript,
  or *View ▸ Larger / Smaller Transcript Text*. Sizes the transcript and the segment box only, on top of the window zoom,
  and is remembered.

### Projects are now something you open
- A new **Project** menu: *New Project…*, *Open Project…*, *Open Recent*, *Close Project*, *Project Overview…* and
  *Project Speakers…*. A project is still just the study's folder; nothing is moved.
- The button at the top right shows the open project (click it for the overview), or **No project open** (click it to
  start or open one).
- Opening a transcript of a study opens its project. *Open Transcript* and *Search All Transcripts* start in the project's
  folder.
- The user guide's project section explains the workflow.

### Fixed
- **Opening the project overview could freeze Condense.** With no transcript open, it searched your whole home folder,
  external drives included, before showing anything. It now never searches without a project, searches in the
  background, skips hidden folders and backups, and stops on very large drives. *Search All Transcripts* uses the same
  safe search.
- **macOS `._` files on external drives** (a Mac writes one next to every file on exFAT drives such as a T7) are no
  longer added as videos by *+ Folder* or listed as broken transcripts.

## 0.11.0 — 2026-11-22

Cut recordings down to what matters, review faster, keep a whole study in view — and Condense now runs on Windows.
New here? The [user guide](https://github.com/s-hurtado26/condense/blob/main/docs/user-guide.md) walks through a
whole study, from recordings to a checked transcript in MAXQDA (also under *Help ▸ User Guide*).

### Highlights
- **Cutting:** press **X** to leave segments out of the transcript, then export a trimmed video with a transcript timed to
  it, ready for MAXQDA.
- **Trim before transcribing:** mark setup time and breaks on a filmstrip; they are skipped before Whisper runs.
- **Find & replace**, in one transcript or across every transcript of a study.
- **Notes on segments** and a **Show filter** (uncertain / not checked / with notes / cut).
- **Project overview** and **project speakers**: progress of every session at a glance, and the same number keys and
  colours for the same people in every session.
- **Clean up for Whisper:** levelling and noise reduction for quiet children and noisy rooms.
- **GPU check:** Condense tests the GPU before you transcribe, and *Help ▸ Test GPU…* shows the details.
- **Windows** (preview), with NVIDIA and AMD GPUs.

### ⚠ Changed shortcuts on Linux and Windows
- Assigning a speaker **while typing** in the segment box is now **Alt+1–9** (was Ctrl+1–9). Ctrl+1–3 switch tabs again.
- **Markers** are **Ctrl+Shift+letter** (as the menu always said). Before, Ctrl+C inserted `[crosstalk]` as well as
  copying, and Ctrl+I inserted `[inaudible]` instead of a segment.
- In the transcript itself nothing changes: **1–9** assign speakers as before. The Mac keeps ⌃1–9 and ⌃letter.

### Cutting and trimming
- **Cut while reviewing:** select segments and press **X** (or *✂ Cut / restore*). Cut segments are struck through, left
  out of every export (TXT, SRT, VTT, RTF, paragraphs), skipped while playing (*Skip cuts*) and don't count towards
  % checked. Nothing is deleted: X again restores them, *Edit ▸ Restore All Cuts…* restores everything, and ⌘Z / Ctrl+Z
  undoes.
- **Export trimmed video & transcript** (File menu or the transcript toolbar): the video without the cut parts, and a
  transcript re-timed to it, so MAXQDA links them correctly.
  - *Exact* re-encodes and cuts exactly where you cut.
  - *Lossless* is fast and keeps full quality but can only start on keyframes. The transcript is timed to what was
    really written, and cuts too short to apply are reported.
  - A `.cuts.json` record documents what was cut; the cuts can also be saved as a LosslessCut project.
- **Trim before transcribing** (*Task Details ▸ Trim…*): mark parts to leave out on a filmstrip and waveform, with a frame
  preview and 5-second playback (I / O mark a cut's start and end). Saved as `<video>-proj.llc`, which Condense applies
  before transcribing and LosslessCut opens too. Condense never deletes a LosslessCut project it did not write.
- When LosslessCut cuts are applied before transcribing, the trimmed video the transcript is timed to is now kept
  (`<name>_trimmed.<ext>`) instead of being discarded.

### Reviewing
- **Find & replace** (⌘F / Ctrl+F, or *Find…*): matches are highlighted; Return / ⇧Return step through them. *Replace* and
  *Replace all* are one undo step each, with options for match case and whole words. Word timings are kept.
- **Search all transcripts** (*Edit ▸ Search All Transcripts…*): searches every transcript in a folder and its subfolders,
  opens a hit at its segment, and can replace everywhere — for a name Whisper always gets wrong, or to swap a name for a
  pseudonym. Each changed transcript gets a backup, new exports and an entry in its edit history.
- **Notes on segments:** a ✎ Note field under the segment text. Notes show in the transcript and appear as `[Note: …]` in
  the TXT and paragraph exports.
- **Show filter:** All segments / Uncertain / Not checked / With notes / Cut. ↑/↓ then move only through those segments.
- **Clean up for Whisper** (*Settings ▸ Audio & Whisper*): *Level quiet voices* or *Reduce noise + level voices*. Only
  the audio Whisper hears is cleaned; your video and audio files are unchanged. The setting is recorded in the
  transcript's provenance.

### Projects
- **Project overview** (*File ▸ Project Overview…*): every transcript in a study folder with its length, % checked,
  % uncertain words, speakers (and how many are still unnamed), cut time, notes and last change. Double-click opens one;
  *Save as CSV* writes `condense-overview.csv`.
- **Project speakers:** the people of a study (facilitators, the children's pseudonyms) in a fixed order, saved as
  `condense-project.json` in the study folder. They come first in every transcript below it, so they have the same
  number key and colour in every session. *Add names from transcripts* collects the names you already used.

### Windows (preview)
- Windows 10/11, 64-bit. Whisper and speaker detection run on the GPU through PyTorch: CUDA on NVIDIA; AMD's ROCm for
  Windows on the Radeon RX 7900 / RX 9000 series (Windows 11, AMD Software 26.2.2 or later); otherwise the CPU.
- Video compression on the GPU: NVENC (NVIDIA), AMF (AMD) or Quick Sync (Intel). The default tests which encoder really
  works on the PC and falls back to the CPU.
- One-line install from PowerShell (see below); winget installs Python 3.12, FFmpeg and HandBrake CLI. In-app updates
  work as on macOS and Linux.
- Hugging Face token in the Windows Credential Manager; Start-menu and Desktop shortcuts; no console windows; sharp text
  on high-resolution screens.

### Linux
- **Native file chooser:** the desktop's own dialog (GNOME/GTK via `zenity`, KDE via `kdialog`) with external drives,
  bookmarks and search, instead of Tk's old dialog. It starts in the last folder used and also finds upper-case
  extensions such as `.MP4`. The installer adds `zenity`.
- **Ctrl+Enter** (save, mark checked, next segment) now also works when the transcript has the focus, and with the
  number-pad Enter.
- The harmless `amdgpu.ids: No such file or directory` message from ROCm builds of PyTorch no longer appears in the
  Console.

### All platforms
- **GPU check:** at start-up Condense runs a short calculation on the GPU instead of only asking whether one is visible
  (with ROCm a card can be visible yet unusable). The header shows the result; *Help ▸ Test GPU…* shows the details. If a
  task would transcribe on the CPU although a GPU backend is chosen, *Run* asks first. The Linux and Windows installers
  run the same test.
- **User guide** with screenshots: *Help ▸ User Guide*.
- Buttons and hints show Ctrl+S, Ctrl+Enter … on Linux and Windows instead of Mac symbols.
- Without HandBrake, the x265/x264 encoders use ffmpeg's own instead of failing.
- Whisper's output is read as UTF-8.
- Faster re-timing for long sessions with many cuts; the project overview table is readable on Linux.

### Under the hood
- Every CI run now tests the real app on macOS, Linux and Windows, including real key presses for the shortcuts, and a
  3-hour session through every core path and both trim modes.
- The largest modules (editor, pipeline worker) are split into smaller ones.

## 0.10.0 — 2026-11-20

### Installing and updating
- One-line installer for macOS and Linux: `curl -fsSL https://raw.githubusercontent.com/s-hurtado26/condense/main/install.sh | bash`. It downloads the latest release, installs Homebrew on a Mac if needed, runs the platform installer and remembers its options.
- Updates from inside the app: a daily check (Help ▸ Check for Updates Automatically, can be turned off) shows what is new; **Update now** installs it without a password and offers a restart. "Skip this version" is remembered. Also Help ▸ Check for Updates… and `~/.condense/install.sh --update`.
- Help menu: installation guide, release notes, report a problem, About.

### Linux (preview)
- New Linux platform layer. Whisper (openai-whisper) and speaker detection run on the GPU through PyTorch — ROCm on AMD, CUDA on NVIDIA — or on the CPU. The GPU and API used are recorded in each transcript's provenance.
- Video compression with VA-API on AMD and Intel GPUs (`vaapi_h265`, `vaapi_av1`, `vaapi_h264`); without a VA-API encoder Condense falls back to HandBrake on the CPU and says so.
- Hugging Face token in the desktop keyring (GNOME Keyring / KWallet via `secret-tool`), app-menu entry (`condense --install-app`), XDG locations (`~/.config/condense`, `~/.local/state/condense`), `xdg-open` for folders and the video player, X11 mouse-wheel scrolling, Linux fonts.
- `scripts/install-linux.sh`: apt packages, the matching PyTorch build (`--gpu rocm|cuda|cpu`, `--torch-index`), or reuse of an environment whose PyTorch already works (`--venv`); PyTorch is pinned so later packages cannot replace it.
- `CONDENSE_WHISPER_PYTHON` runs Whisper from another Python environment; `CONDENSE_VAAPI_DEVICE` picks the render node.

### Editor
- Speakers by number key: in the transcript, 1–9 assign speaker 1–9 and 0 adds a new one (⌃1–9 still work while typing). The speaker chips show their number.
- Select several segments — drag across them, ⇧-click, ⇧↑/⇧↓ or ⌘A — and assign a speaker (key, chip or the editor's speaker list) or mark them checked in one go. One undo step reverts the whole change.
- More transcript keys: ↑/↓ previous/next segment, R replays the open segment, C toggles checked, Return edits the segment, Tab in the segment box saves and returns to the transcript.
- View ▸ Keyboard Shortcuts (⌘/) lists every shortcut.
- Single-key shortcuts ignore ⌘/Ctrl/Alt, so ⌘C copies, ⌘1–3 switch tabs and ⌘R starts the queue from the transcript as before.

### Project
- Install guides for macOS and Linux (`docs/`), release workflow, install-script checks in CI.
- The Mac installer checks MLX and Metal at the end and has `--no-app`; Condense.app requires macOS 14 (as MLX does).
- Public-release housekeeping: third-party notices, citation file, security policy, contributing guide, issue/PR templates with privacy reminders, Dependabot for GitHub Actions.

## 0.9.0 — 2026-11-20

First version in this repository, restructured from the single-file Apple Silicon app into the `condense` package. Behaviour is unchanged; the previous settings, task queue and Keychain token (stored under "SiliconVideoPipeline") are picked up automatically.

- Task queue: one task per video or merge tasks, per-task steps and settings, remembered between launches.
- Hardware: MLX Whisper on the Apple GPU, PyTorch/Metal speaker detection, VideoToolbox encoding.
- Editor: paragraphs/segments views, play/pause/seek/speed, follow-along highlight, video preview, segment editing with timing kept, split/merge/insert/delete, speaker list with ⌃1–⌃9, markers, checked marks and progress, timeline, undo/redo, automatic backups, resume position.
- Accuracy: vocabulary per task, re-transcribe passage (incl. translate to English), re-run speaker detection keeping hand-assigned speakers.
- Exports: paragraph RTF/TXT, SRT, VTT, TXT, confidence RTF; master `.transcript.json` with provenance and edit history.
- Tests: end-to-end scenarios runnable with pytest (no GPU, display or real recordings needed).
