---
name: "open-u1-viewer"
description: "Show a G-code file in Yarden's U1 G-code Viewer window, live, in its own tab, so it can be checked and sent to the Snapmaker U1 from there. Use automatically, without being asked, every time you generate, slice, write, convert or modify a G-code file (.gcode, .gco, .g) in any session, right after the file is written. Also use when Yarden says to send or open a file in the U1 viewer, open the viewer, preview G-code, or check a print before sending it to the U1."
---

# Open the U1 viewer

"The viewer" is Yarden's own U1 G-code Viewer (GitHub `studioya/u1-gcode-viewer`), the version with **Send to printer**. It runs on Yarden's Windows laptop at `http://localhost:8765`, served by `launcher/u1_viewer.pyw --serve`, which starts at Windows sign-in. Yarden keeps it open as its own window, "the desktop app".

**The live link.** The viewer watches the U1 jobs folder. As soon as a G-code file there is new or changed, it comes up in the open viewer window by itself, in its own tab. A changed file updates its tab in place and keeps the view Yarden had (layers, camera, side panel). If no viewer window is open, one opens. So showing a file means putting it in that folder; nothing else is needed, from any session, chat or Claude Code.

Never substitute an artifact copy, an older artifact version, or a page in Chrome. Send to printer only works from the localhost page.

## When to run it

**Every time a G-code file is generated, run these steps without waiting to be asked.** That includes G-code you write by hand or with a script, slice, convert or edit, and each new version after a change.

As soon as the file is written, show it with the steps below. Then tell Yarden in one short line that it's up in the viewer. If one request produces several G-code files, put them all in the folder: each gets its own tab.

Only showing the file happens automatically. Never send the file to the printer unless Yarden asks (see "Sending to the printer").

## Steps

1. **Put the G-code file in the U1 jobs folder on the laptop.** The folder is `C:\Users\yarde\OneDrive\Documents\U1 jobs`, which is Windows' Documents folder. The viewer also watches `C:\Users\yarde\Documents\U1 jobs`.
   - **Running on the laptop itself** (a Claude Code session on Windows, with a shell)? Run
     `python "D:\Google Drive (Studio)\My Drive\claude\u1\launcher\u1_viewer.pyw" --show "<path to the file>"`.
     It copies the file into the jobs folder if it isn't there, starts the viewer's server if it isn't running, and brings the file up. It prints where it went, such as "sent to 1 open viewer page" or "opened a new viewer window".
   - **Any other session**: use the device file tools, if this session has them: `get_device_info`, then `device_list_dir` on the folder. If the folder isn't connected, request it once with `device_request_folder_access`, with the reason "to drop G-code files where the U1 viewer can open them". Copy the file with `device_commit_files`. Its source can be a `fileUuid` from SendUserFile or a `stagedPath` under /mnt/user-data/outputs/. The viewer picks it up within about two seconds.
   - Keep the file name plain: letters, digits, spaces and `-_.()`, ending in `.gcode`, `.gco` or `.g`. Don't use slashes, colons or `..`.
   - **A new version of the same print**: writing it under the same name updates that file's tab and keeps Yarden's view. Use a new name (for example with `v2`) only when Yarden should be able to compare the two side by side, in two tabs.
   - **No way to write files on the laptop?** Send the file with SendUserFile and ask Yarden to save it into the U1 jobs folder. It comes up as soon as it's saved.

2. **Don't open the browser pane to show it.** The file is already in Yarden's viewer window. Open the pane only if you need to read the result yourself, for example the print time or the checks for your summary: `preview_start` (or `navigate`) to `http://localhost:8765/?file=<URL-encoded file name>`, then `get_page_text`. The file name shows under "G-code Viewer" in the Summary tab; report print time, layers, filament and any check that isn't "FINE".

## If it doesn't load

- **The page doesn't load at all (connection refused, timed out, or "the server hasn't started").** The background server isn't running. It can take a few seconds to start after sign-in, so retry once with `navigate` before saying so. Then ask Yarden to:
  1. click the **U1 Viewer** shortcut on the Desktop or in the Start menu, which starts the server and opens the viewer;
  2. if that shortcut does nothing or says its target is missing, double-click **Install shortcuts.cmd** in the repo folder, `D:\Google Drive (Studio)\My Drive\claude\u1`. The shortcuts point at the folder they were made in, so moving or renaming the repo folder breaks them, and the server then stops starting at sign-in. Install shortcuts.cmd remakes them and starts the server.

  Then try again. A chat session can't start the server itself. A Claude Code session on the laptop can: `--show` starts it, or run the launcher with `--install` if the shortcuts are broken.
- **The file is in the folder but no tab came up.** The background server is an old version without the live link (the viewer has no "Live" mark at the right end of its tab row). Ask Yarden to end `pythonw.exe` in Task Manager and click the **U1 Viewer** shortcut, or to sign out of Windows and back in.
- **"Couldn't open <file>: it isn't in the U1 jobs folder"** (on the tab). The file isn't there, or the name doesn't match it exactly. Check with `device_list_dir` and retry.
- **Send to printer says "Couldn't reach Moonraker" and mentions `cors_domains`.** The background server is an old version without the relay. Ask Yarden to end `pythonw.exe` in Task Manager and click the **U1 Viewer** shortcut, or to sign out of Windows and back in. Then retry.
- **"Nothing answered at …" or "No printer answered".** The printer is off or asleep, or the laptop isn't on its network. Its Wi-Fi sometimes misses a search; try **Find printer** once more.
- **The browser pane is offline.** The Claude desktop app isn't open on the laptop. Say so; don't fall back to Chrome or an artifact.

## Sending to the printer

The viewer sends prints itself, through the U1's Moonraker. The localhost server relays the requests, so this works from the browser pane even though the pane can't reach the local network directly. Don't try to reach the printer from the pane yourself.

The printer's IP address changes now and then, so don't rely on a remembered one. When the saved address stops answering, **Test connection** and **Upload** search the network and switch to the printer they find; **Find printer** does the same on demand. The address it fills in ends in `:7125`, Moonraker's own port, which answers more reliably than the plain address.

1. Click **Send to printer** in the viewer.
2. If the address field is empty, click **Find printer**, and leave **Remember the address in this browser** ticked. If Upload reports that it switched to a new address, nothing was sent yet: press it again.
3. **Start printing as soon as it's uploaded** switches the button between **Upload and print** and **Upload**. If the printer is busy, the viewer only uploads.

A file without a thumbnail gets one drawn from the 3D view as it's sent, so the U1's screen shows the part instead of a stock rabbit.

Never click **Send to printer** or start a print unless Yarden asks for it in this conversation. A start is a real print on the U1: first confirm the file name and that someone is at the printer. After sending, read the dialog's status line with `get_page_text` and report it.
