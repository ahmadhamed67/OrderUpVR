# The game's own state (BLES01470 EBOOT, found 2026-11-30)

Script natives: a binding table in the data segment of (name string, OPD, 0) entries; 838 of them
(scratchpad natives.json). The ones the mod uses or will use:

| Native | Code | What it does |
|---|---|---|
| IsMaleChef / GetIsMaleChef | 0xca900 / 0x5f62c | store key 0xd2033970 ("Is_Male_Chef"), byte, non-zero = male |
| ForceMaleChef | 0xca988 | sets that byte to 1 (the competition) |
| CompetitionMode / SetCompetitionMode | 0xc6dcc / 0xc6db4 | byte World+0x459 |
| GetCurrentRestaurantName | 0x36d68 | char* at World+0x30 |
| IsRestaurantLocked | 0xc8064 | patched by the unlock mod (0xc00a4) |
| UnLockRestaurants / UnlockRestaurant / PurchaseRestaurant | 0x3eee0 / 0xc81a4 / 0xc83dc | the game's own unlock (better than the patch, next) |
| SelectIngredient | 0x7e5d8 | takes script tables; 5 KB; not callable from the mod yet |
| MoveStationLeft / MoveStationRight | 0x7b790 / 0x7b8e0 | station change |

- Key/value store: `*(0x36acb8)` is a circular list: node +0 next, +4 item. Item +0xc key hash, +0x14 inline flag,
  value at item+0x15 (inline) or `*(item+0x18)`. Lookup 0x30b4fc(store, key).
- World: `W = *(*(0x36b430) + 0xc)`. The same global is read by the kitchen start code (0x9e068).
- Kitchen start crash (arena, 0x92fd0): 0x9e638 finds an item by id in a list, null when missing; guarded at 0x9e068
  and by the zero page under the program (0.19.1).

Next to find: the held item and the item list with world positions (for two-handed cooking without the pointer), and
calling natives from the game's main thread (cellGem's per-frame call runs there: ppu_thread fast_call).
