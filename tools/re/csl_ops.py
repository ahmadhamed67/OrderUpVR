"""Game Toolworks CSL V0.9.1 bytecode (Order Up!! scripts), decoded from the game's own disassembler (EBOOT 0x2deb5c)
and its opcode tables (0x33d95c plain ops, 0x33e388 operand ops: name, stack picture, pops, pushes, net)."""
PLAIN = ['break', 'bnot', 'bind', 'concat', 'not', 'and', 'or', 'neg', 'sleep', 'make_const', 'return', 'dup', 'drop',
         'import', 'call_p', 'call', 'init_array', 'push_nil', 'push_false', 'push_true', 'push_local', 'push_param',
         'push_self', 'test', 'new_struct', 'new_array', 'new_table', 'sub', 'div', 'mul', 'mod', 'lshift', 'rshift',
         'band', 'bor', 'bxor', 'sub_a', 'div_a', 'mul_a', 'mod_a', 'lshift_a', 'rshift_a', 'band_a', 'bor_a', 'bxor_a',
         'sub_pa', 'div_pa', 'mul_pa', 'mod_pa', 'lshift_pa', 'rshift_pa', 'band_pa', 'bor_pa', 'bxor_pa', 'add',
         'add_a', 'add_i', 'add_ia', 'add_r', 'add_ra', 'add_ri', 'add_ria', 'add_p', 'add_pa', 'add_pi', 'add_pia',
         'add_pr', 'add_pra', 'add_pri', 'add_pria', 'cmp_e', 'cmp_ne', 'cmp_lt', 'cmp_lte', 'cmp_gt', 'cmp_gte',
         'get_prop', 'assign', 'assign_p', 'assign_c', 'add_entry', 'end_locals', 'local_slot', 'param_slot',
         'load_slot', 'ref', 'push_module', 'make_weak']
OPER = ['dot', 'dot_p', 'dot_s', 'dot_sp', 'bra', 'bfa', 'btr', 'bbfa', 'bbtr', 'bnref', 'foreach_start',
        'foreach_next', 'for_start', 'for_next', 'push_child_func', 'init_local_func', 'init_local', 'declare',
        'declare_class', 'push_ident', 'push_str', 'push_data', 'push_int', 'push_int_i', 'push_num', 'push_num_i',
        'push_enum', 'push_enum_i']
# plain ops followed by one extra byte (from the disassembler's operand printing)
PLAIN_BYTE = {0x14, 0x15, 0x4c, 0x50, 0x51, 0x52, 0x53, 0x55, 0x57}
# operand ops followed by one extra byte
OPER_BYTE = {0x0a, 0x0b, 0x0c, 0x0d, 0x0f, 0x10, 0x11, 0x12}
BRANCH = {0x04, 0x05, 0x06, 0x07, 0x08, 0x0a, 0x0b, 0x0c, 0x0d}  # operand = signed offset from the next instruction


def decode(code, start=0, end=None):
    """yield (pc, name, operand, extra, next_pc)"""
    pc = start
    end = len(code) if end is None else end
    while pc < end:
        b = code[pc]
        if b < 0x80:
            name = PLAIN[b] if b < len(PLAIN) else 'op%02x' % b
            pc2 = pc + 1
            extra = None
            if b in PLAIN_BYTE:
                extra = code[pc2]; pc2 += 1
            yield pc, name, None, extra, pc2
            pc = pc2
            continue
        idx = b & 0x1f
        n = 1 + ((b >> 5) & 1) + 2 * ((b >> 6) & 1)
        v = code[pc + 1]
        v = v - 256 if v & 0x80 else v
        for k in range(1, n):
            v = (v << 8) | code[pc + 1 + k]
        pc2 = pc + 1 + n
        extra = None
        if idx in OPER_BYTE:
            extra = code[pc2]; pc2 += 1
        name = OPER[idx] if idx < len(OPER) else 'xop%02x' % idx
        yield pc, name, v, extra, pc2
        pc = pc2
