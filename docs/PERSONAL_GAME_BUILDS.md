# Personal game builds

The same Android host and Java sources build each game. The porter takes a game
profile and a user-supplied dump; no game data, keys, saves or generated shader
bundles belong in this repository. An additional local profile directory can be
supplied through `DM_GAMES_DIR` when a game has no upstream profile.

The common host supports precise visibility queries when a profile selects
`DM_VK_OCCLUSION=1`. It requires driver support and is disabled when multithreaded
replay is enabled. Existing titles without that setting keep the default path.

For a fixed external presentation canvas, put a single `WIDTHxHEIGHT` line in
`external_canvas.txt` in that application's external files directory. Without
the file, the presentation uses the normal display-sized surface. This changes
the output buffer, not the game's internal rendering resolution or display mode.
Only apply a setting verified for that particular game and display.

Before replacing an installed port, back up the installed APK, configuration and
saves. The game resources for upstream's default layout belong in the app's
external files directory; saves remain private to the app. A path migration must
copy and verify the existing files before changing the configuration or deleting
anything. Build and test each game independently, including external displays,
controller assignment and Android Auto where applicable.
