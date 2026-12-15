# U1 G-code Viewer

A 3D G-code viewer and pre-print checker for the **Snapmaker U1** tool changer. It's a single HTML page. Open a `.gcode` file and it's read entirely in your browser: nothing is uploaded.

## Using it

Open `index.html` in a recent desktop browser (Chrome, Edge, Firefox or Safari with WebGL 2). To send prints to the printer, open it from `localhost` instead (see [Sending a print to the printer](#sending-a-print-to-the-printer)). Drop a `.gcode` file on the page or use **Open G-code**. With no file open, it shows the empty build plate. Close a tab with its ×; closing the last one leaves the empty plate.

The page loads three.js from jsDelivr and its fonts from Google Fonts, so it needs an internet connection the first time.

## What it shows

- **Toolpaths in 3D**, coloured by tool (using the filament colours stored in the file), feature, speed or volumetric flow. Click legend entries to hide tools or features.
- **A layer range and move scrubber**, with play-through and buttons that jump to the previous or next tool swap.
- **Tool-swap markers** where each incoming head starts printing, and the **four docks** drawn at their positions from the U1 firmware config, in the nozzle plane of the current layer.
- **The G-code behind any move**, with the matching line highlighted.
- **A summary**: the slicer's print time next to the viewer's own estimate, a breakdown of time spent extruding, travelling and swapping, time per layer, filament per tool, and labeled objects.

## Sending a print to the printer

**Send to printer** uploads the open file to the U1 through Moonraker, the API behind Fluidd. It sends the same upload request Fluidd does, and can start the print straight away. It works with stock U1 firmware and needs no changes to the printer.

### Opening the viewer

The browser sends the file straight to the printer, and the U1 only accepts that from a page served on your own computer at `localhost`. Double-clicking `index.html` opens it from disk, which the printer refuses. Use one of these instead. Both need [Python](https://www.python.org/downloads/).

**On Windows: the U1 Viewer shortcut (easiest).** Double-click **Install shortcuts.cmd** once. It adds a **U1 Viewer** shortcut to your Desktop and Start menu. To pin it to the taskbar, open Start, right-click **U1 Viewer**, then **Pin to taskbar**.

Clicking the shortcut opens the viewer in its own Chrome or Edge window, without tabs or an address bar. Behind it, `launcher/u1_viewer.pyw` serves the page at `http://localhost:8765`:

- It's visible to this computer only, and serves only the viewer page, not the rest of the folder.
- Clicking the shortcut again opens another window instead of starting a second server.
- The server stops by itself after two hours without page loads. Windows that are already open keep working.
- To remove the shortcuts, run `python launcher\u1_viewer.pyw --uninstall`.
- If you move this folder, run **Install shortcuts.cmd** again.

**Running in the background.** Install shortcuts.cmd also starts the viewer in the background whenever you sign in to Windows, at `http://localhost:8765`, with no window. The shortcut then just opens a window onto it. `python launcher\u1_viewer.pyw --uninstall` removes the sign-in entry along with the shortcuts.

**Opening a file by name.** G-code files saved in `Documents\U1 jobs` open with `http://localhost:8765/?file=<file name>`. Only that folder is served, only files ending in `.gcode`, `.gco` or `.g`, and only to this computer. **Live link and tabs.** The viewer watches `Documents\U1 jobs`. When a G-code file there is new or changed, it comes up in the open viewer window by itself, in its own tab; a changed file updates its tab and keeps your view (layers, camera, side panel). If no viewer window is open, one opens. This is how Claude shows you a file from any chat or Claude Code session: it saves the file there. On this computer, `python launcher\u1_viewer.pyw --show <file>` does the same for a file anywhere. Every file you open gets a tab, and the tabs come back when you reopen the window.

**Anywhere: run a server yourself.**

1. In the viewer's folder, run:

   ```bash
   python -m http.server 8000 --bind 127.0.0.1
   ```

2. Open **http://localhost:8000**.
3. Press **Ctrl+C** in that window to stop the server when you're done.

`--bind 127.0.0.1` keeps the server visible to your computer only. Don't use `--bind 0.0.0.0`: it shares the folder with every device on your network.

**In the Claude desktop app:** the repo includes `.claude/launch.json`. In a Claude Code session in this folder, ask Claude to "open the U1 viewer", and it opens the viewer in Claude's browser pane, at `http://localhost:8765`.

Each browser remembers the printer address separately, so enter it once in each.

### Sending a file

1. Open your G-code file, then click **Send to printer**.
2. Enter the address you open Fluidd at, for example `192.168.1.50`. **Test connection** shows whether the printer is reachable and whether it's idle. Or click **Find printer** to have the launcher look for it on your network (it checks every address on this computer's /24 network for Moonraker, which takes about 5 seconds, or up to 20 if the printer is slow to answer). It fills in Moonraker's own port, like `http://10.0.0.2:7125`: on the U1 it answers at once, while the web interface on port 80 sometimes takes seconds or times out. Uploads work the same on either.
   If the printer's address changes later, nothing needs re-entering: when the saved address doesn't answer, Test connection and Upload search for the printer and switch to the address they find. Upload then asks you to press it again, so nothing is ever sent to an address you haven't seen. Find printer only appears when the viewer runs from the launcher.
3. Leave **Start printing as soon as it's uploaded** ticked to print right away, or untick it to only add the file to the printer's file list.

Some safeguards:

- If the Checks tab lists any problems, you have to tick a box to start the print anyway. Uploading without printing doesn't need it.
- If the printer is already printing or paused, or Klipper isn't ready, the file is only uploaded.
- A file with no thumbnail gets one drawn from the 3D view as it's sent, so the printer's screen shows the part. Only comments are added, and the file on your computer isn't changed.
- The printer address (and API key, if you set one) is remembered in this browser only, unless you untick **Remember**.

A print started from the viewer is a real print. Start one only when someone can keep an eye on the printer.

### If it can't reach the printer

When the viewer comes from the **U1 Viewer** launcher, the launcher relays printer requests itself, so the page only talks to `localhost`. That works in browsers that block pages from the local network, such as the browser pane a Claude chat session drives. The relay forwards only the viewer's three requests (printer info, printer status, upload), only to addresses on your own network, and only for the viewer on this computer. Other websites, the internet and this computer itself are refused. If a printer error mentions `cors_domains`, the launcher running in the background is an older version: sign out of Windows and back in, or end `pythonw.exe` in Task Manager and click the shortcut.

Without the launcher, for example with `python -m http.server`, the page calls the printer directly:

- **Check the page address** starts with `http://localhost` or `http://127.0.0.1`, not `file://`.
- **Check Fluidd opens** at the printer address from the same computer.
- **Allow local network access** if Chrome or Edge asks, for the viewer only.
- **Don't use an HTTPS copy.** A page served over HTTPS, such as GitHub Pages, can't call a printer over plain HTTP.
- **API key.** If the printer asks for one, paste it under **API key**. Moonraker shows the key at `http://<printer>/access/api_key`.

Why `localhost` works: the U1's stock `moonraker.conf` lists `*://localhost:*`, `*.local` and `*.lan` in `cors_domains`, so pages from those addresses may call the printer. This was checked on a U1 running stock firmware. If your printer's settings differ, add the page's address to `cors_domains` under `[authorization]`, for example through the community [Extended Firmware](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware)'s `extended/moonraker/` folder.

### Security notes

- The viewer can do only what Fluidd can already do from your browser.
- three.js is pinned with integrity hashes, so the browser refuses a modified copy from the CDN.
- The U1's stock settings let any device on your network control the printer without a login (`trusted_clients`), and allow any page served from `localhost` to call it. Keep the printer on a network only trusted devices use, never forward its ports to the internet, and decline local-network access requests from websites you don't trust.

## Printing on another head

In the **Tools** tab, **Print on head** picks which of the U1's four heads prints each tool, for example a print sliced for T0 printed on T2 (head 3). The open file is rewritten to match, and its tab shows the changed file, named `<name> on T2.gcode`: the T commands, the temperatures set for that head (M104/M109 T), the U1's start-up steps (EXTRUDER= and INDEX= of its SM_PRINT macros) and the per-filament lists in the header (colours, types, amounts) all move together. Picking a head another tool already uses swaps the two, so the start-up steps still cover every head. **Send to printer** and **Muddle** use the changed file.

Moving a tool to a head also gives it the filament in that head, as Calibration has it: the nozzle temperatures (first layer and after, with the start-up cleaning temperatures moved by the same difference), the part fan, the flow (the E of printing moves), retraction length and speed, pressure advance, and a speed cap where the new filament's max volumetric flow is lower than the slice's. With the same material, only values Calibration measured for that filament replace the slicer's; a different material brings all of its values (measured, or the material's standard ones), and on a single-tool print the bed temperature too. Layer heights, line widths and speeds stay as sliced. The header's per-filament lists name the new filament, the file's first line says what was changed, and the Tools tab shows it. **Use head N's filament** does the same for a tool without moving it.

The viewer reads from **Calibration** which filament sits in each head. The 3D view, the legend and the Tools tab show that filament's name and colour for each tool, and the head picker lists what each head holds. **Checks** flag a tool that would print on an empty head or on a head with another material than the file was sliced for (both count as problems, so Send to printer asks before starting), and a filament whose calibrated temperature is 10 °C or more away from the file's. The viewer reads Calibration again when its dialog closes or the window comes back into focus.

## Muddling a print

**Muddle** (top bar, next to Send to printer) muddles the open file the way Yarden's G-code muddler does: in every layer it shuffles the moves and shifts them sideways, so a clean print turns into something like a bird's nest.

1. Open a real slice (sliced with arc fitting off), then click **Muddle**. The **Muddle** panel opens on the right, and the 3D view shows the muddled print.
2. Drag **Jitter** (how messy: 0 is the clean print, 1% the top of the website's gauge), **Shift at full jitter** or **Reach**, or change the **Seed** (**New seed** gives a different nest with the same settings). The 3D view, Summary and Checks follow each change in about half a second on a 5 MB file. **Website settings** puts everything back to the website's.
3. **Progressive** makes the jitter change with height. Each point sets the jitter at one layer (layers counted from 1, as the layer slider shows them); between two points it changes evenly, and below the first point and above the last it stays as that point's. Clean, then messy, then clean again is three points: layer 1 at 0%, layer 150 at 0.8%, the top layer at 0%. **Drag the dots** in the chart above the points. The chart stands like the print, layer 1 at the bottom: up and down for the layer, sideways for the jitter. Double-click the chart to add a dot there, double-click a dot to remove it. **Add point** adds one at the top layer you're looking at; × removes one. A progressive file is named after its points, like `<name> muddled L1j0 L150j0.8 L300j0 s7.gcode`; `muddle.py --ramp "1:0,150:0.8,300:0"` makes the same file.
While you change the jitter or move a point, the print in the 3D view is tinted by how messy each height will be (blue 0%, red 1%, with a key under the print), so the chart can be read on the print itself; the normal colours come back a moment after you stop.
4. **Show clean** goes back to the original. Switching to another tab does too.
5. **Save muddled file** saves what's on screen in `Documents\U1 jobs` as `<name> muddled j<jitter> s<seed>.gcode`, never overwriting a file. Opened without the launcher, it downloads the file instead. **Send to printer** sends what's on screen, saved or not.

While the muddled print shows, the **Summary** starts with a **Muddled** box: the settings, and filament, printing path and strand lengths against the clean print. **Checks** adds what to watch: moves that run dry, the muddled first layer, and whether every move stays on the bed (a muddle that leaves the bed can't be saved). The slicer's time and filament in the file's header are the clean print's; the viewer's own time and filament read the muddled moves.

The muddler runs in the page (`#muddle-src` in index.html), a line-for-line port of `launcher/muddle.py`, the gcode-muddler Claude skill's script, which is itself a port of Reel Studio's `muddle()`. The two write the same file byte for byte; if one changes, change the other and compare their output. It writes relative E, lays the slicer's bead per mm along each new move, keeps each move at its own speed, and refuses files with arc moves or sliced for a simulated nozzle.

## Calibration suite

**Calibration** (top right in the viewer) opens over the viewer in the same window; **Close**, Esc or **Back to the viewer** returns to your tabs as you left them. Its **Open in viewer** closes it and opens the print in a viewer tab; its **Send to printer** keeps calibration open and opens the send window over it. `http://localhost:8765/calibration` still opens it on its own page. It generates calibration prints for each filament and head, and keeps a record of what they showed. It only works through the launcher, which reads and saves the data.

- **Filaments**: what's in each head (drag a filament onto another head to swap them, onto Other filaments to unload it, or press Alt+↑/↓ on a head), the values each filament prints with (calibrated, or the material's default), and its calibration in order: temperature tower, max volumetric flow, pressure advance, flow ratio, retraction, cooling, and a shrink and skew frame. **Set up a print** suggests a range, and **Generate G-code** saves the file to `U1 jobs` and links to it in the viewer. Once it's printed, **Record what it showed** sets the value.
- **Printer**: a head alignment print (verniers that read each head's X and Y offset from head 1 to 0.1mm), and a log for the U1's own calibrations (input shaper, head offsets, bed levelling, PID).
- **Plates**: up to four calibration prints of one material on one plate, printed one object after another, so the heads swap only between objects. **Check the layout** places them and draws a top view; **Generate plate** writes one file, and each print's result is recorded on the Filaments tab as usual.
- **History**: every print and result.

### Plates and clearance

Printing object by object means the head and the gantry pass prints that are already finished. The planner follows Snapmaker Orca's by-object rules for the U1:

- **Clearance radius, 72.5mm.** Prints are kept at least that far apart.
- **Gantry rod, 26mm.** The rod sits 27.05mm above the nozzle tip (Snapmaker's CAD), less a 1mm margin. A print taller than that keeps a band of Y, 41.2mm either side of later prints, to itself. The tallest prints go last.
- **Between objects** the head lifts 3mm above the tallest finished print before it moves or swaps. The next object's head starts heating about 150s before the swap, and a head that's done is switched off.

With these rules, four of any one test fit on a plate for each material (PLA, PETG, ABS and ASA): temperature towers, flow pads, pressure advance lines, retraction towers, cooling columns, and 60mm shrink frames (a 100mm frame fits one per plate). The max-flow comb is 180x100mm and takes a plate of its own. Mixed plates work too, for example flow, pressure advance and retraction together. Prints that sit in the head's path when a later print starts are refused, with the reason.

If you measure how far the lowest part of the head sits above the nozzle tip, and store it as the printer value `head_clearance` (mm), prints lower than that are exempt from the radius rule, so flat prints can sit closer. Until then the planner keeps the full distance.

A filament is its brand, material and colour: picking its colour (from a palette of common filament colours, or any other) makes its id, such as `snapmaker-pla-red`, so two colours of one brand and material are calibrated separately. Changing the colour renames the filament, and its history follows it.

Every result asks whether the hood was open or closed, so results can be compared later. While a calibration print runs, the launcher also reads the U1's chamber sensor once a minute (`calibration/u1cal/chamber.py`) and keeps the lowest, average, and highest with the print, plus the reading before it started, which is about room temperature if the bed was cold. It only reads from the printer, and only while the launcher is running; other prints say "not logged". The printer's address, taken from the viewer, is kept in `%LOCALAPPDATA%\U1 Viewer`, not in the repo. A printer that needs an API key isn't read. Ranges narrow as results come in: a filament's next print centres on its own value, and a new spool starts from other spools of the same material.

The temperature tower is OrcaSlicer's own (the one in its Calibration menu): each 10mm block has 30°, 45° and 60° overhangs, two bridges, a stringing cone and its temperature embossed. The suite slices it with your installed Snapmaker Orca (`C:\Program Files\Snapmaker_Orca`, or set `U1CAL_ORCA`), using the U1 profiles: it trims the tower to the chosen range as Orca's menu does, and adds a temperature step at each block for the head that prints it (`calibration/u1cal/orca.py`). Several towers share a plate object by object, placed by the suite's planner. Record the best-looking block, the strongest when snapped with pliers, and the temperature to use.

Max volumetric flow is OrcaSlicer's own max flowrate test. Its model is a STEP file the command line can't read, so the suite rebuilds the same comb from that file's outline (three 20mm fingers, 180x100mm), slices it with Orca's settings for the test (one 0.7mm wall in vase mode, 0.32mm layers, no cooling slowdown), and sets the speed of every layer as Orca's menu does, so the flow at height h is start + h × step mm³/s. The base is stronger than Orca's, because the first comb peeled off the plate: an 8mm brim outside the wall and a 3mm one inside, both joined to it (no elephant-foot compensation), a slow first layer, and the side fan off. Measure with calipers where the wall first goes wrong and pick the height just below it; the suite stores 90% of that flow. The slicer's time estimate in the file is too short (it's from before the speeds are set); the viewer's own estimate is right.

The other prints are drawn directly in Python (`calibration/u1cal`), with the same start and end sequence as Snapmaker Orca's U1 profile. They're being moved onto Orca's trusted test models one at a time, in this order: pressure advance (pattern), flow ratio (YOLO), retraction. The data is plain JSON in `calibration/data`. `history.jsonl` is append-only, and no value changes without a line there saying why. `python -m u1cal` (run in `calibration/`) does the same from the command line, plates included (`python -m u1cal plate flow:<filament> pressure_advance:<filament> --plan`); that's what Claude uses.

To test a changed copy beside the one running in the background, run `python launcher\u1_viewer.pyw --serve --port 8779`. Set `U1CAL_DATA` and `U1_JOBS_DIR` to keep its data and files apart from the real ones.

## Look

Both pages wear Yarden's skin (`skin.css`), modelled on his job flyer (job.yardenamir.com): EB Garamond at full size on a white, grained page, IBM Plex Mono only for small metadata and readouts, tape labels for sections, rows separated by hand-ruled lines instead of boxes, and the flyer's machine panel (ruler ticks, registration corners) for the controls: the layer scrubber, the set-up and result forms, and the send dialog. Status is a red LED for a problem and a warning-label yellow for a warning. Because these are tools, comfort comes first: tool-sized type, lining figures for numbers, straight hairlines in tables, a steady (not blinking) status dot, and light outlines on repeated forms. Its charcoal theme follows the system's dark setting. The skin changes only surfaces; add `?skin=off` to either address to see the pages without it.

## What it checks

Every check links to the source it comes from.

| Check | Basis |
|---|---|
| Extrusion outside the 270 × 270 mm plate, or taller than the build height | Snapmaker specs |
| Travel moves passing through plastic that's already printed (toolhead collisions) | Owner reports, including the prime tower's "No sparse layers" setting |
| File sliced for a different printer | Owner reports of tool changes knocking prints over |
| Number of tool swaps and time spent docking | Slicer's tool change time; Snapmaker quotes about 5 s |
| Swaps that pick up a head that wasn't preheated | U1 change G-code waits with M109 |
| Missing prime tower, high prime volume, tall tower on a narrow brim | Owner reports |
| PLA and PETG sharing a prime tower | Owner reports |
| TPU with a long tool-change retraction | 3D Print Wiki |
| Low bed temperature for PETG | Owner reports about the stock PETG profiles |
| Flow above the hotend's 32 mm³/s, speed above 500 mm/s, acceleration above 20,000 mm/s² | Snapmaker specs |
| Very low max volumetric speed in a filament profile | Owner reports |
| Very large files (scan timeouts after network upload) | Owner reports |
| Commands not in Snapmaker's published U1 firmware | [Snapmaker/u1-klipper](https://github.com/Snapmaker/u1-klipper) |
| Objects not labeled (can't cancel one object mid-print) | Klipper exclude-object |

A passing check doesn't guarantee a good print.

## How it works

- A Web Worker streams the file in 8 MB chunks and parses it byte by byte. A 74 MB file reads in a few seconds.
- It understands the comment tags Snapmaker Orca and OrcaSlicer write (`;LAYER_CHANGE`, `;TYPE:`, `;WIDTH:`, wipe-tower blocks, thumbnails, the config block), as well as Bambu-style tags. Files without layer tags fall back to detecting layers from Z.
- Extrusions are drawn as shaded instanced ribbons on the GPU. Nearly collinear segments are merged for drawing, so the move scrubber can step over several lines at once.
- The time estimate models Klipper-style junction speeds with the U1's limits (500 mm/s, accelerations from the file, 8 mm/s square-corner velocity from the firmware config) plus the slicer's tool-change time. It skips heat-up waits and the start routine.
- The collision check keeps a 1 mm height map of printed plastic and tests every travel move against it. The path to and from a dock is approximated, because the firmware controls that move.

## Limits

- Tested with generated files, U1 headers from Snapmaker Orca and OrcaSlicer, and files from public repositories. A complete real Snapmaker Orca U1 print file wasn't available for testing.
- Very large files can be slow to display on phones and low-power GPUs.

## Credits

- [three.js](https://threejs.org) (MIT) for rendering.
- U1 limits from [Snapmaker's specs](https://www.snapmaker.com/en-US/snapmaker-u1/specs) and the [U1 FAQ](https://forum.snapmaker.com/t/u1-faq-official-info-summary/39648). Dock positions and the firmware command list come from [Snapmaker/u1-klipper](https://github.com/Snapmaker/u1-klipper). G-code tags come from [Snapmaker/OrcaSlicer](https://github.com/Snapmaker/OrcaSlicer).
- The checks draw on problems U1 owners have reported on [r/snapmaker](https://www.reddit.com/r/snapmaker/) and the [3D Print Wiki](https://3dprint.wiki/printers/snapmaker/u1).

Not affiliated with or endorsed by Snapmaker.

## License

[MIT](LICENSE)

## Claude skill

`skill/open-u1-viewer` is the Claude skill that opens this viewer from a chat: it saves a G-code file into `Documents\U1 jobs` and opens `http://localhost:8765/?file=<name>` in the Claude desktop app's browser pane. To install or update it, upload `skill/open-u1-viewer.zip` in Claude under Settings, Capabilities, Skills.

`skill/u1-calibration` runs the calibration suite from a chat: it generates calibration prints, records results (always asking whether the hood was open or closed), and uses the calibrated values when making other G-code. Install `skill/u1-calibration.zip` the same way.
