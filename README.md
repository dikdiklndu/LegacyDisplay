# Legacy Display v1.0 — Desktop Edition

Use an iPad 2 and an iPhone 14 Plus as independent extended Windows displays over your trusted local network. No iOS app required. This is the first numbered release for GitHub, based on the development build V4.2. It retains the JPEG streaming engine, local Windows control panel and notification-area icon.

## Requirements

- Windows 10/11, Python with Tkinter and pip; the tested original setup uses Python on Windows.
- MikeTheTech Virtual Display Driver, configured for two virtual displays. Obtain the driver separately from [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver).
- iPad target MTT UID256, 1024 × 768 landscape; iPhone target MTT UID257, 856 × 1852 portrait. These assignments are specific to the original setup. Other driver layouts are not yet supported automatically.
- Both devices and the PC must be on the same trusted LAN. Reserve the PC address in the router for a stable bookmark.

## Installation / upgrade from development builds

1. Stop the old server (Ctrl+C); back up your working project.
2. Merge the contents of this release into the existing project folder. Keep `.venv`, `access_token.txt` and `display_profiles.json` from the working version. Do not replace the `.git` directory.
3. Double-click `START_DESKTOP.bat`. The first run installs the additional tray dependency. Subsequent starts launch without a persistent CMD window.
4. Select the correct LAN address in the control panel and copy each private viewer URL. Keep the default port 8080 to preserve existing bookmarks. Enable shared mouse control explicitly if needed and click Apply / restart.
5. Close the panel to hide it to the tray; right-click the tray icon to open it, start/stop the server or exit. Use Exit for clean display detachment.
6. Optional: enable “Start silently when I sign in to Windows”. This adds a reversible per-user Windows Run entry. Keep the project in the same folder. Disable any older Legacy Display startup launcher to avoid port conflicts. Use `DISABLE_DESKTOP_AUTOSTART.bat` to remove the entry manually.

For a fresh install, enable both VDD displays with the correct resolutions once before starting so the server can save their CCD profiles. The console `START.bat`, `START_MANUAL.bat`, and `CHECK_DISPLAYS.bat` remain available. Do not run the console and desktop launchers together.

## Features

- Local dark control panel, per-device connection state, private link copying and LAN address selection.
- Start / stop / restart service, persistent port, idle timeout (10–300 seconds) and touch opt-in.
- Independent auto-monitor management and portrait reconnect from V4.1.1; physical monitors are preserved by existing CCD safeguards.
- Silent login autostart, rotating local diagnostic log (`desktop.log`).
- FPS, JPEG quality, scale and adaptive frame rate are still controlled in each Safari viewer. Target 60 FPS on iPhone is not a measured guarantee.

## Security

This server sends display contents and optional mouse input over plain HTTP on your LAN. Do not expose port 8080 to the internet or use on untrusted/public Wi-Fi. Keep the access token and bookmarks secret. Touch is off by default in the desktop panel. Stop the service before switching to an untrusted network. Do not commit access tokens, saved monitor profiles, logs, virtual environments or private screenshots; see `.gitignore`.

## Tests and limitations

`python -m unittest -v test_v4 test_desktop` runs the simulated CCD, HTTP and desktop service tests. Native Windows GUI, tray, registry autostart and hardware streaming require testing on a real Windows PC. WebRTC, H.264/NVENC, universal monitor mapping and standalone EXE are not part of this release.

See `README.txt` for the original engine documentation.

## Standalone Windows executable

To build from source on Windows x64, install Python 3.13 with Tkinter and the Python launcher, then run `BUILD_EXE.bat`. It creates `dist/LegacyDisplay.exe` and copies the executable to the project root. Close any running Legacy Display instance before rebuilding. The executable includes Python, dependencies and both HTML viewers; the MikeTheTech Virtual Display Driver is still a separate prerequisite.

Run the executable in a writable folder. It keeps `access_token.txt`, `display_profiles.json`, `desktop_settings.json` and logs beside the EXE, not in its temporary extraction directory. Keep those private. To preserve existing bookmarks and profiles, put the EXE next to your existing local files. If switching to a different executable location, re-enable silent autostart in its control panel. Do not run the Python and EXE versions simultaneously.

The build is unsigned. Verify it on your own Windows machine before publishing. The EXE is a release asset, not a source file.
