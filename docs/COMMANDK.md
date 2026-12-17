# Swim — the quick bar

Status: the first part is built (`swim/quick.py`, `swim/routes/quick.py`, `swim/web/quick/`, `desktop/quick.js`).
Read `VISION.md` first.

One box, opened from anywhere on the computer, where the owner asks Zero.

## What is built

- **Option+Space** (Alt+Space off the Mac), from any app, opens a floating window over what is on screen; the same keys,
  Esc or a click elsewhere put it away. Other keys are picked in Settings → General → Quick bar (`quick_keys` in the
  preferences; the desktop app takes them at once and says when another app holds them). Meanwhile the menu bar's
  "Ask Zero" opens it.
- It starts in **text**. The mic button, **⌘N** while it is open, or **Space** in the empty box talks instead
  (`docs/VOICE.md`), in the same conversation. While the owner talks, a click elsewhere leaves the bar on screen.
- **Recent**: under the empty box, the bar's last five conversations (`quick.recent`). One archived by itself is taken
  up again in the bar (`quick.resume`); one kept is a thread of Zero, opened in the main window.
- **Size**: the window fits what the bar holds, up to the bottom of the screen. The grip on its bottom edge resizes it
  (its right corner the width too); that size is kept (the desktop app's `quick.json`), a double click on the grip lets
  it fit again.
- It talks with **Zero's Main**, with Zero's powers: it sees every workspace (the briefing, their threads, knowledge
  and history). It works out which workspace the owner means; when it cannot tell and it matters, it asks one short
  question ("Swim or Client X?") and never acts on a guess.
- Without asking, from the bar, it may answer, **add a task or an event in any workspace** (the one thing Zero's agent
  may write elsewhere, and only from a quick conversation: `quick.may_write`), and **start a thread** in a workspace
  when there is real work to do. Anything else that acts goes through a thread of that workspace, or a confirm block.
- A conversation of the bar is a thread of Zero marked `quick`, shown in no list. It ends one of three ways:
  - **by itself**: when the bar closes, it waits five minutes to be taken up again, then is archived in Zero, with its
    entry in Zero's history. "New" puts it away at once. One left open an hour (Swim quit) is closed.
  - **kept**: "Make it a thread" (or said out loud) asks Zero's Main to start a thread in the workspace it is about,
    with a full brief, or, when it is about none or several, to keep it in Zero (`stay`: it shows with Zero's threads).
  - **by Zero**: its Main starts a thread in a workspace when there is work to do there.
- A thread named in a reply opens in the main window.

- **Go to**: before a conversation starts, what is typed is looked for across Swim (`quick.find`, no model): workspaces,
  threads (open before archived, the bar's own left out), people, tasks of the backlogs, knowledge files. Every word
  must be in the name. Enter opens the chosen one in the main window, ↑↓ choose, the last line or ⌘Enter asks Zero.

## Next

- More of Swim reachable from the bar: settings, each panel's page, mail conversations, actions ("new thread in X").
- In the web app without the desktop window (a browser tab), the bar is only at `/quick`.
