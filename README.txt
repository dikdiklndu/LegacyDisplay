LEGACY DISPLAY V1.0 - DESKTOP EDITION / ENGINE GUIDE
====================================
Based on the working v3.3.1 CCD build. Windows + MikeTheTech VDD, private LAN.

UPDATING FROM DEVELOPMENT BUILDS
Stop the old server. You can copy the files from this folder over your old
V4.1 folder (back it up first), keeping .venv, access_token.txt and the existing
portrait display_profiles.json. The saved rotated CCD source is now accepted
when paired with a 90/270-degree rotation. If using a fresh folder, copy the
V4.1 portrait profile and token (not the older V4 landscape profile).
If a different resolution mismatch is reported, use CHECK_DISPLAYS.bat.

BEFORE FIRST START
1. Stop V4 (or v3.3.1) with Ctrl+C. Back up its folder. Disable its autostart if used.
2. Configure MikeTheTech Virtual Display Driver for exactly two virtual targets.
3. Extend BOTH virtual monitors in Windows Display settings once. The tested
   user's mapping is VDD UID256 = iPad (1024x768), UID257 = iPhone (856x1852),
   iPad landscape and iPhone portrait, 60 Hz. Physical monitors stay active. If needed, use the
   driver control panel to select these modes; V4.1 does not edit driver config.
   In Windows Settings > System > Display, select the iPhone VDD, extend it,
   set Display orientation to Portrait, and verify 856x1852. Keep changes.
   Enable the iPad VDD at 1024x768 landscape as well.
   Do NOT copy the V4 landscape display_profiles.json; record fresh modes if migrating from landscape.
4. Copy the old access_token.txt into this new folder before starting. Do not
   share the token. If omitted, a new token is generated on first run.
5. Double-click START.bat, choose Y for shared Windows mouse touch control.
   Python dependencies are the same as v3.3.1 (mss + Pillow).

USAGE
Server prints /<token>/ipad/ and /<token>/iphone/ private URLs on port 8080.
The previous /<token>/ bookmark still opens the iPad viewer. A page's info or
frame request activates its own virtual display. After 15 seconds without
viewer activity, only that target is removed. Open Safari again to reconnect.
With both pages open, each can stream its own virtual monitor. Windows has one
mouse pointer, so touch is shared, not two independent cursors. Keep server open.

IPHONE ENGINE
Uses JPEG delta with modern createImageBitmap decode where supported, falling
back to ordinary image decoding. Capture cap 856x1852 (portrait); adjustable 30/45/60 FPS
(target only), default 30 FPS, JPEG quality 65 and scale 100%. Fast preset sets
60 FPS, quality 45, scale 75%. Actual update rate depends on Wi-Fi, capture,
JPEG encoding, decoding and screen activity. WebRTC/H.264/NVENC are NOT included.
The iPad viewer retains the V3.3.1 legacy image transport and compatibility.

MONITOR SAFETY
Uses Windows CCD with validate-then-apply, not DisplaySwitch.exe or disabling
an entire driver. Only known MTT target paths UID256 and UID257 are managed.
Refuses unknown/cloned layouts and virtual primary monitors. The saved profile
contains each VDD mode, position and source preference, not authentication data.
It uses freshly enumerated adapter/target IDs after each startup. If a saved
position is no longer adjacent to a physical monitor, it tries a free edge.
Windows may still rearrange displays or reject the exact topology. If it does,
use Windows Display Settings to extend/rearrange the affected virtual monitor.
If one or both saved profiles are stale after a driver update, stop the server,
extend BOTH virtual monitors with correct resolutions, delete display_profiles.json,
and restart. A reboot or hardware removal can change source/target identities.

TEST PLAN ON YOUR PC
A. Start server with both virtual displays active. Both should go inactive;
   physical monitors should stay active.
B. Open iPad URL. Only UID256 should activate. Then open iPhone URL; both active.
C. Close iPad Safari or turn off its Wi-Fi. After ~15s only UID256 should turn off.
D. Reopen iPad; then close iPhone. Only UID257 should turn off.
E. Close both, Ctrl+C, start again. Test iPhone first, then iPad.
F. Verify actual FPS with the viewer's Updates/s metric. Static delta scenes
   intentionally show fewer updates. Benchmark with moving content.
G. If a failure occurs, copy the console log and run CHECK_DISPLAYS.bat.

BACKUP / MANUAL MODE
START_MANUAL.bat selects a single active display, using the legacy viewer;
no auto-monitor changes. To revert to stable v3.3.1 auto mode, stop V4, reduce
VDD monitor count to one, enable 1024x768 VDD in Windows, and start v3.3.1.
This first numbered release retains the development V4.2 desktop features.
Simulated CCD and local HTTP tests passed; the desktop UI, tray, autostart
and target FPS need native Windows testing. See README.md for desktop usage.
