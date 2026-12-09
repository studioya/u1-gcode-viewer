---
name: "open-u1-viewer"
description: "Open Yarden's U1 G-code Viewer in the Claude desktop app's browser pane with a G-code file loaded, so it can be checked and sent to the Snapmaker U1 from there. Use automatically, without being asked, every time you generate, slice, write, convert or modify a G-code file (.gcode, .gco, .g) in any session, right after the file is written. Also use when Yarden says to send or open a file in the U1 viewer, open the viewer, preview G-code, or check a print before sending it to the U1."
---

# Open the U1 viewer

"The viewer" is Yarden's own U1 G-code Viewer (GitHub `studioya/u1-gcode-viewer`), the version with **Send to printer**. It runs on Yarden's Windows laptop at `http://localhost:8765`, served by `launcher/u1_viewer.pyw --serve`, which starts at Windows sign-in.

That address is on the laptop, the same machine as the desktop app's browser pane, so the pane can open it even when this session runs in the cloud. The rule that the pane can't open localhost servers applies only to servers Claude starts itself, not to this one.

Never substitute an artifact copy, an older artifact version, or a page in Chrome. Send to printer only works from the localhost page.

## When to run it

**Every time a G-code file is generated, run these steps without waiting to be asked.** That includes G-code you write by hand or with a script, slice, convert or edit, and each new version after a change.

As soon as the file is written, open it in the viewer with the steps below. Then tell Yarden in one line that it's open, with the summary from step 4. If one request produces several G-code files, open the last one and name the others so Yarden can ask for them.

Only opening the viewer happens automatically. Never send the file to the printer unless Yarden asks (see "Sending to the printer").

## Steps

1. **Load the built-in browser tools** (`Claude_Browser__*`, with whichever prefix this session has, such as `mcp__remote-devices__Claude_Browser__`) in one ToolSearch call. Read the built-in-browser skill if it's listed.

2. **If there's a G-code file to show, put it in the U1 jobs folder on the laptop.** The folder is `C:\Users\yarde\OneDrive\Documents\U1 jobs`, which is Windows' Documents folder. The viewer also looks in `C:\Users\yarde\Documents\U1 jobs`, so either folder works.
   - Use the device file tools, if this session has them: `get_device_info`, then `device_list_dir` on the folder. If the folder isn't connected, request it once with `device_request_folder_access`, with the reason "to drop G-code files where the U1 viewer can open them".
   - Copy the file with `device_commit_files`. Its source can be a `fileUuid` from SendUserFile or a `stagedPath` under /mnt/user-data/outputs/.
   - Keep the file name plain: letters, digits, spaces and `-_.()`, ending in `.gcode`, `.gco` or `.g`. Don't use slashes, colons or `..`.
   - **Running on the laptop itself** (a Claude Code session on Windows, with a shell and file tools)? Write or copy the file straight into `C:\Users\yarde\OneDrive\Documents\U1 jobs`, creating the folder if it's missing.
   - **A new version of the same print?** Give it a new name, for example by adding `v2`, so the viewer doesn't show an old copy.
   - **No way to write files on the laptop?** Send the file with SendUserFile and ask Yarden to save it into the U1 jobs folder, then continue.

3. **Open the viewer in the browser pane** with `preview_start` (or `navigate` if a pane tab is already open):
   - with a file: `http://localhost:8765/?file=<URL-encoded file name>`, for example `?file=benchy%20PLA.gcode`
   - without a file: `http://localhost:8765/`

4. **Confirm it loaded** with `get_page_text`, not a screenshot. The file name shows under "G-code Viewer" in the Summary tab. Report in a line or two:
   - print time, layers and filament
   - any check in the Checks tab that isn't "FINE"

## If it doesn't load

- **The page doesn't load at all (connection refused, timed out, or "the server hasn't started").** The background server isn't running. It can take a few seconds to start after sign-in, so retry once with `navigate` before saying so. Then ask Yarden to:
  1. click the **U1 Viewer** shortcut on the Desktop or in the Start menu, which starts the server and opens the viewer;
  2. if that shortcut does nothing or says its target is missing, double-click **Install shortcuts.cmd** in the repo folder, `D:\Google Drive (Studio)\My Drive\claude\u1`. The shortcuts point at the folder they were made in, so moving or renaming the repo folder breaks them, and the server then stops starting at sign-in. Install shortcuts.cmd remakes them and starts the server.

  Then retry step 3. A chat session can't start the server itself. A Claude Code session on the laptop can: start `pythonw "D:\Google Drive (Studio)\My Drive\claude\u1\launcher\u1_viewer.pyw" --serve` as a detached background process, or run it with `--install` if the shortcuts are broken.
- **"Couldn't open <file>: it isn't in the U1 jobs folder".** The file isn't there, or the name in the address doesn't match it exactly. Check with `device_list_dir` and retry.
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
