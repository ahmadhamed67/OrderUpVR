"""CSL image ('FITG' / 'MLSC') reader. Every table entry and header field is a self-relative 32-bit offset."""
import struct


class Image:
    def __init__(self, b):
        self.b = b
        assert b[:4] == b'FITG' and b[8:12] == b'MLSC', 'not a CSL image'
        self.idents = [self.s(x) for x in self.tab(self.rel(0x24))]
        self.strings = [self.s(x) for x in self.tab(self.rel(0x28))]
        self.d32_at = self.rel(0x2c)
        self.d64_at = self.rel(0x30)
        self.path = self.s(self.rel(0x34))
        self.func_at = self.tab(self.rel(0x38))
        self.data_at = self.tab(self.rel(0x3c))

    def w(self, o): return struct.unpack_from('<i', self.b, o)[0]
    def u(self, o): return struct.unpack_from('<I', self.b, o)[0]
    def rel(self, o): return o + self.w(o)
    def tab(self, o):
        n = self.w(o)
        return [o + 4 + 4 * i + self.w(o + 4 + 4 * i) for i in range(n)]
    def s(self, o): return self.b[o:self.b.index(b'\0', o)].decode('latin1')

    @property
    def name(self):
        p = self.path.replace(chr(92), '/')
        i = p.find('/scripts/')
        return p[i + 9:] if i >= 0 else p.split('/')[-1]
