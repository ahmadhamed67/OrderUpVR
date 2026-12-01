"""Where each of the game's UI elements goes in VR, from the catalogue of the decompiled scripts (ui_catalog.py).

    python tools/re/ui_roles.py <ui_catalog.json> <out .inl> [report.txt]

Writes OrderUpVR_uicatalog.inl: the name hash (~crc32 of the element's name, as the game stores it at element+0x14c)
of every element the scripts create, with its VR category. Only hashes and categories go into the mod (no names, no
game text). An element missing from the table takes its parent's category at runtime (uitree.walk).

The rules are by script and by the element's place in the script's own tree (its parent chain), never by words in a
name: kitchen_ui.csl create_kitchen_ui builds the kitchen HUD (ui_kitchen_top0 holds the oven, the food processor and
the order wheel), ticket_reel.csl the tickets and the big recipe ticket, level_ui.csl the heads-up texts, and so on.
"""
import json
import sys
import zlib

# must match uitree::category in OrderUpVR_uitree.inl
C = {'none': 0, 'plate': 1, 'trash': 2, 'oven': 3, 'proc': 4, 'tickets': 5, 'meter': 6, 'left': 7, 'right': 8,
     'menu': 9, 'recipe': 10, 'hide': 11, 'food': 12}

# whole scripts that build menus and dialogs: everything they create is on the menu panel
MENU_SCRIPTS = {
    'worldmapmenu', 'worldmapmenu_ui', 'restaurantfrontmenu', 'restaurantfrontmenu_ui', 'restaurantnewspaper',
    'restaurantnewspaper_ui', 'restaurant_endofday', 'restaurant_endofday_ui', 'pausemenu', 'pausemenu_ui',
    'optionsmenu', 'gameoptionsmenu', 'soundoptionsmenu', 'videooptionsmenu', 'saveloadmenu', 'saveloadmenu_ui',
    'mainmenu', 'mainmenu_ui', 'restaurantpayphone', 'restaurantpayphone_ui', 'marketdistrictmenu',
    'marketdistrictmenu_ui', 'restaurantmenuboard', 'fortifiedchefmenu', 'chef_select', 'credits',
    'selectdifficultydialog', 'messagebox', 'controller_ui', 'tutorial_ui', 'tip_box', 'navigation', 'startup',
    'loadscreen', 'diningroom_ui', 'recipe_rack', 'delivery_truck_ui',
}

# kitchen_ui.csl: the cooking HUD (create_kitchen_ui, create_utensil_tips, create_assistant_chefs,
# create_drag_ingredient_ui, create_cooking_meters, InitializeCookingUI)
KITCHEN = {
    # the game's 2D cursor: in VR your hands are the pointer
    'pointer': 'hide', 'pointer_right': 'hide', 'pointer_down': 'hide',
    # split-screen dividers and the dark bands behind the top and bottom bars (they would hang in the kitchen as sheets)
    'vertical_screen_divider': 'hide', 'horizontal_screen_divider': 'hide', 'ui_darken_panel': 'hide',
    'ui_kitchen_top0': 'hide', 'ui_kitchen_top1': 'hide', 'ui_kitchen_bottom': 'hide',
    # the top bar's own things (they override the hidden bar they sit in)
    'order_reel_image': 'tickets', 'spice_toggle': 'right', 'oven': 'oven', 'food_processor': 'proc',
    # touch-screen controls (iPhone / 3DS / 360 builds) and station arrows: turning your head changes station in VR
    'plate_trash_toggle': 'hide', 'ui_kitchen_arrow_left': 'hide', 'ui_kitchen_arrow_right': 'hide',
    'ui_exit_peak_patron_view': 'hide', 'ui_exit_kitchen_view': 'hide', 'ui_leave_cooking_mode': 'hide',
    # texts and grades the game shows over the food
    'floaty_text': 'food', 'prep_value': 'food', 'ingredient_grade': 'food',
    # the doneness meters
    'meter_bg': 'meter', 'meter_bg1': 'meter', 'meter_bg2': 'meter', 'meter_background_': 'meter',
    'top_meter_': 'meter', 'bottom_meter_': 'meter', 'top_meter_1_pan': 'meter', 'top_meter_1_spoon': 'meter',
    'top_meter_2_pan': 'meter', 'top_meter_2_spoon': 'meter',
    # the utensil tips and the gesture icon of the station: on the right
    'gesture_icon_': 'right', 'utensil_text_': 'right',
    # the assistant chefs: on the left
    'AsstChef1': 'left', 'AsstChef2': 'left',
    # dragging an ingredient: the plate and the trash at their spots, the dragged picture over the food
    'drag_panel_': 'none', 'ui_trash': 'trash', 'ui_plate': 'plate',
    'selected_ingredient': 'food', 'selected_ingredient_ghost': 'food',
}

# level_ui.csl: the level's own HUD and its heads-up texts
LEVEL = {
    'bg': 'none', 'bg_top': 'none', 'pause_panel': 'hide', 'ui_darken_panel': 'hide', 'trap_panel': 'hide',
    'player_join_text': 'food', 'ui_text': 'food', 'HappyIcon0': 'food', 'HappyIcon1': 'food',
    'heads_up_text': 'food', 'heads_up_parent': 'food', 'player_panel_0': 'food', 'player_panel_1': 'food',
    'heads_up_text0': 'food', 'heads_up_text1': 'food', 'heads_up_text_blue': 'food',
    'meal_reveal_badge': 'food', 'meal_reveal_badge0': 'food', 'meal_reveal_badge1': 'food',
    'meal_reveal_hat': 'food', 'meal_reveal_hat0': 'food', 'meal_reveal_hat1': 'food',
    'healthinspector_name': 'food', 'healthinspector_title': 'food', 'foodcritic_name': 'food',
    'foodcritic_title': 'food', 'ingredient_countdown': 'food', 'flair_gesture': 'food', 'saved_text': 'food',
    'vo_subtitle': 'food',
    # choosing a table in the dining room: a menu
    'patron_view_panel': 'menu', 'patron_table_': 'menu',
}

TICKETS = {'order_reel': 'tickets', 'orderbig_ticket': 'recipe'}
SPICE = {'spice_rack': 'right', 'ingredient_spices': 'right', 'purchasebox_darken_panel': 'hide',
         'purchasebox_panel': 'menu'}


def crc_name(s):
    return (zlib.crc32(s.encode('latin1')) ^ 0xffffffff) & 0xffffffff


def variants(name, kind):
    """runtime names: 'x_' + i.ident -> 'x_0'...; gauge and player counters give two digits"""
    if kind != 'prefix':
        return [name]
    out = [name]
    out += [name + str(i) for i in range(10)]
    return out


def main():
    rows = json.load(open(sys.argv[1]))
    out_path = sys.argv[2]
    report = open(sys.argv[3], 'w') if len(sys.argv) > 3 else None
    table = {}       # hash -> (cat, name, script)
    conflicts = []
    by_script = {}
    for r in rows:
        by_script.setdefault(r['script'], []).append(r)
    for script, rs in sorted(by_script.items()):
        base = script
        for suffix in ('_3ds', '_iph'):
            if base.endswith(suffix):
                base = base[:-len(suffix)]
        if base == 'kitchen_ui':
            rules = KITCHEN
        elif base == 'level_ui':
            rules = LEVEL
        elif base == 'ticket_reel':
            rules = TICKETS
        elif base == 'spice_rack':
            rules = SPICE
        elif base in MENU_SCRIPTS or base.endswith('minigame_ui') or base.endswith('menu') or base.endswith('menu_ui'):
            rules = None
        else:
            continue
        names = {r['name'] for r in rs if r['name_kind'] != 'expr'}
        parent_of = {r['name']: r['parent'] for r in rs}

        def role(n, depth=0):
            if rules is None:
                return 'menu'
            if n in rules:
                return rules[n]
            p = parent_of.get(n)
            if p and p in names and depth < 20 and p != n:
                return role(p, depth + 1)
            return None

        for r in rs:
            if r['name_kind'] == 'expr' or not r['name']:
                continue
            ro = role(r['name'])
            if ro is None:
                continue
            for v in variants(r['name'], r['name_kind']):
                h = crc_name(v)
                cat = C[ro]
                if h in table and table[h][0] != cat:
                    # a name shared by two scripts with different places: the explicit rule wins, else the first
                    old = table[h]
                    conflicts.append((v, old[2], script, old[0], cat))
                    if rules is not None and r['name'] in rules:
                        table[h] = (cat, v, script)
                    continue
                table.setdefault(h, (cat, v, script))
    # full-screen fade layers stay on the screen (transparent) the whole game: as a menu they would keep a menu open in the
    # kitchen for good (the renderer leaves full-screen flat layers out anyway)
    for n in ('fadescreen', 'fadescreen_top'):
        table[crc_name(n)] = (C['hide'], n, 'global')
    with open(out_path, 'w', newline='\n') as f:
        f.write('// Order Up VR: the VR place of every UI element the game\'s scripts create (generated by\n')
        f.write('// tools/re/ui_roles.py from the decompiled scripts; do not edit). Name hash (~crc32 of the element\'s name)\n')
        f.write('// -> uitree::category. Sorted by hash for a binary search.\n')
        f.write('// Included inside namespace uitree.\n\n')
        f.write('struct cat_entry { u32 hash; u8 cat; };\n')
        f.write('inline constexpr cat_entry ui_catalog[] = {\n')
        items = sorted(table.items())
        for i in range(0, len(items), 6):
            f.write('\t' + ' '.join('{0x%08x, %d},' % (h, v[0]) for h, v in items[i:i + 6]) + '\n')
        f.write('};\n\n')
        f.write('inline u8 catalog_category(u32 hash)\n{\n')
        f.write('\tconst auto* b = std::begin(ui_catalog);\n\tconst auto* e = std::end(ui_catalog);\n')
        f.write('\tconst auto* it = std::lower_bound(b, e, hash, [](const cat_entry& x, u32 h) { return x.hash < h; });\n')
        f.write('\treturn it != e && it->hash == hash ? static_cast<u8>(it->cat + 1) : 0;   // 0: not in the catalogue, else category + 1\n}\n')
    counts = {}
    for h, (cat, v, s) in table.items():
        counts[cat] = counts.get(cat, 0) + 1
    inv = {v: k for k, v in C.items()}
    print(len(table), 'entries;', ', '.join('%s %d' % (inv[k], n) for k, n in sorted(counts.items())), ';',
          len(conflicts), 'conflicts')
    if report:
        for h, (cat, v, s) in sorted(table.items(), key=lambda kv: (kv[1][2], kv[1][1])):
            if not v[-1:].isdigit() or v.endswith(('0', '1', '2')):
                report.write('%-28s %-34s %s\n' % (s, v, inv[cat]))
        for c in conflicts:
            report.write('CONFLICT %s: %s(%s) vs %s(%s)\n' % (c[0], c[1], inv[c[3]], c[2], inv[c[4]]))


if __name__ == '__main__':
    main()
