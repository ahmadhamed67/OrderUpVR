# The game, decompiled (BLES01470, 2026-12-01)

Order Up!! runs its game logic in scripts: **Game Toolworks CSL V0.9.1** ("CSL V0.9.1 Copyright (c) 2004-2010 Game
Toolworks"), compiled to bytecode and stored in Chef.wad. The EBOOT is the engine (rendering, physics, the script VM and
838 native functions the scripts call). Everything below was read from the player's own files; nothing of the game is
in this repository (decompiled output stays in a private research folder next to it).

## Tools (tools/re)

| Tool | What it does |
|---|---|
| `extract_all.py <out>` | walks Chef.wad (nested `0DAW` WADs) and writes every script (978) to `<out>/scripts` |
| `csl_ops.py` | the bytecode: opcodes, operands, extra bytes (from the game's own disassembler, below) |
| `csl_file.py` | the image format (`FITG` / `MLSC`) |
| `csl_decompile.py <scripts> <src>` | every script to readable C-like source: 967 of 978 (the 11 left are scene scripts in a different wrapper) |
| `ui_catalog.py <src> <json>` | every UI element the scripts create (2138, with parent, type, image, script, function) |
| `ui_roles.py <json> <inl>` | the VR place of each element: generates `OrderUpVR_uicatalog.inl` (name hashes and categories only) |

Regenerate: `python tools/re/extract_all.py R`, `python tools/re/csl_decompile.py R/scripts R/src`,
`python tools/re/ui_catalog.py R/src R/ui_catalog.json`, `python tools/re/ui_roles.py R/ui_catalog.json rpcs3-src/rpcs3/Emu/Io/OrderUpVR_uicatalog.inl`.

## The bytecode (found in the EBOOT)

- The game ships CSL's own disassembler (0x2deb5c) and its opcode tables: 88 plain opcodes at 0x33d95c and 28 operand
  opcodes at 0x33e388 (20-byte entries: name, stack picture, pops, pushes, net).
- Byte `< 0x80`: plain opcode. Byte `>= 0x80`: operand opcode `b & 0x1f`; operand 1 byte (`0x80`), 2 (`0xa0`), 3
  (`0xc0`) or 4 (`0xe0`), big-endian, signed. Some opcodes carry one more byte (local index, flags, property kind).
- Image: every table and header field is a self-relative offset. +0x24 idents, +0x28 strings, +0x2c / +0x30 32- and
  64-bit constants, +0x34 source path, +0x38 functions, +0x3c module globals. Function: +4 name ident, +0x20 locals,
  +0x30 size of a block, then the code length and the code.
- Branch operands count from the next instruction. `ref` / `load_slot` carry a reference kind (member, key, value,
  module, local, param, self) and flags (test `?`, private, `->slot`).

## What the scripts are

- **UI**: every screen is built by `menu:MenuNewElement{name, parent, type, pos, dims, just, image, events}`.
  The kitchen HUD is `kitchen_ui.csl` (create_kitchen_ui: the top bar `ui_kitchen_top0` holds the oven, the food
  processor and the order wheel; create_drag_ingredient_ui: the plate and the trash; create_cooking_meters,
  create_utensil_tips, create_assistant_chefs). Tickets: `ticket_reel.csl` (`order_reel`, the big recipe ticket
  `orderbig_ticket`). Heads-up texts, meal reveal, subtitles: `level_ui.csl`. PS Move calibration: `controller_ui.csl`.
  Message boxes: `messagebox.csl`. Menus: one script each (worldmapmenu, restaurantfrontmenu, pausemenu, ...).
- **Platforms**: the same scripts serve PS3, Wii-style pointer, iPhone, 3DS and 360 (`config:GetPlatform()`); the
  touch-screen arrows and buttons exist only on iPhone / 3DS.
- **Gestures**: `cursor_gesture_defs_move.csl` (screen-space movements in pixels: flip, swipes, dredge, pepper chops),
  `gesture_defs_move.csl`.
- **Cooking**: one state machine script per food and tool (`fsm/fsm_*.csl`: steak, lettuce, tomato, pan, fryer, oven,
  processor, plate...). Restaurants: `restaurant_defs*.csl` (stations are the layout's `group_hotspots` nodes; trash can
  and bell are UI map objects), recipes `recipe_*_defs.csl`.
- **No script uses the PS Move SELECT button**: SELECT only opens the engine's calibration screen.

## What the mod uses from this

- **The VR HUD** (0.23.0): each game UI element's VR place comes from the catalogue of the scripts (`ui_roles.py`), by
  the script and the tree that creates it, not from words in its name. The game's 2D cursor, the dark bands behind its
  bars, split-screen dividers and touch arrows are not drawn; heads-up texts, grades and subtitles go over the food;
  calibration, message boxes and every menu go whole onto the menu panel.
- **SELECT** reaches the game only in its menus (recentre clicks opened the calibration screen mid-cooking).

## Next

- The 11 scene scripts (NodeProps: cameras, seats, paths per restaurant) use another wrapper inside the restaurant
  packages; reading them gives every station camera's exact pose.
- Grabbing: the game's pointer lines up with the food on screen in every grab, but the mod's "food at your hand" check
  found it 1.0-1.5 m away; 0.23.0 logs the hand, eye and food positions per grab to find out why.
- Natives (838, `natives.json` in the research folder): station change, item selection and the kitchen view are script
  functions calling natives (`ui:MoveStationLeft`, `ui:SelectIngredient`, `ui:SelectPlate`, `ui:SelectTrash`).
