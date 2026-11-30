# How Order Up VR is developed from now on (2026-11-30)

## Why progress was slow (what the project showed)

- 64 releases in 13 days, most of them one guess each. Loop: change, release (51 MB), tester plays in the headset on
  another PC, I read the live stream, guess again. The 0.18.9 crash fix was a wrong guess, found only by the next
  headset session.
- The mod infers the game's state from what it draws: the camera from matrices, menus from a UI-tree heuristic, the chef
  from textures in video memory, the kitchen from the nearest station line. Each heuristic breaks somewhere new (the
  arena, the competition, the theatre), and each break costs a headset session.
- Cooking is a structural problem, not tuning: the game only knows ONE 2D pointer. Hands are projected onto it. The plan
  from 0.12 (VR_AUDIT.md, "real grabbing and placing": call the game's own pick/drop with each hand) was never done.
- What cost the most credits: reading the live stream (60-150 KB per query, images) and guessing. Builds and local runs
  cost almost nothing when their output is a few lines.
- 10.8k lines in one file, and every change rebuilds RPCS3 (about 6 min).

## The method

1. Ground truth instead of guesses: reverse engineer the game's own state and calls (offline, from the EBOOT and the
   compiled scripts, no game runs): game mode, restaurant id, station, the ingredient list with positions, the held
   item, pick up / drop on station, the profile's chef. The mod reads and calls these instead of inferring them.
2. Real cooking: each hand calls the game's own pick-up / drop (3D hand to the game's item), as planned in VR_AUDIT.md.
3. Headset sessions are recorded, not just streamed: head and hand poses, buttons, 30 per second, plus which
   restaurant. Here they are replayed through the simulator in the same restaurant (from a savestate). One headset
   session gives many local tests with real human motion.
4. Checks without the game where possible: placement, height and reach are tested for every kitchen in the game files
   at once, by a small console test over the parsed layouts, in seconds.
5. Compact data: one summary per session (crash address and registers, per-kitchen placement numbers, grabs that
   reached food, menu presses), a few KB, instead of searching raw logs.
6. Releases are batched: Experimental only when the local checks pass; the tester gets a short list of what to try.

## Order

1. Reverse engineer pick-up / drop and the game-state values (offline).
2. Session recorder on the VR PC + replay here.
3. Per-kitchen placement test over the game files.
4. Session summary event.
5. Hands call the game's pick-up / drop; one release with all of it.

Local game runs (tools\Test.ps1, savestates in testinstall\states) are for crashes and checks at a saved moment; their
report is the only thing read unless a check fails.
