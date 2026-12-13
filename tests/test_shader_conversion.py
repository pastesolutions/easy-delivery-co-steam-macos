"""Small synthetic fixtures for the shader converter. No game files needed."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from assets import assets
from dxbc import instructions, parse
from metal import emit
from programs import entries, pack


def program(*tokens):
    code = pack(0, 2+len(tokens), *tokens)
    return b'DXBC' + bytes(20) + pack(44+len(code), 1, 36) + b'SHDR' + pack(len(code)) + code


class DecodeTests(unittest.TestCase):
    def test_instruction_size(self):
        self.assertEqual(list(instructions(program(1 << 24 | 62))), [(62, (1 << 24 | 62,))])
        for bad in [program(0, 0), program(53), program(2 << 24), program(1 << 24)[:-1]]:
            with self.assertRaises(ValueError):
                list(instructions(bad))

    def test_truncated_operand(self):
        with self.assertRaises(ValueError):
            parse((54, 1 << 20))
        with self.assertRaises(ValueError):
            parse((54, 4 << 12 | 2, 0, 0))

    def test_shader_table(self):
        self.assertEqual(list(entries([pack(1, 16, 2, 0)+b'ok'])), [b'ok'])
        for bad in [b'', pack(2), pack(1, 8, 1, 0), pack(1, 16, 2, 0), pack(1, 0, 0, 5)]:
            with self.assertRaises(ValueError):
                list(entries([bad]))

    def test_serialized_object(self):
        data = bytearray(144)
        struct.pack_into('>QQ', data, 24, 144, 128)
        struct.pack_into('<i?ii?h', data, 49, 2, False, 1, 48, False, -1)
        struct.pack_into('<i', data, 81, 1)
        for size, index in [(4, -1), (4, 1), (17, 0)]:
            struct.pack_into('<qQIi', data, 88, 1, 0, size, index)
            with self.assertRaises(ValueError):
                list(assets(data))


class MetalTests(unittest.TestCase):
    def translate(self, opcode, args):
        with patch('metal.parse', return_value=(args, [])):
            return emit(opcode, (opcode,), {'t0': 56}, 'return;')

    def test_last_float_of_structured_record(self):
        args = [(0,[1],'x',0), (0,[2],'xxxx',0), (4,[52],'',0), (7,[0],'xxxx',0)]
        result = self.translate(167, args)
        self.assertEqual(result.count('t0['), 1)
        self.assertIn('+0]', result)
        args[-1] = (7,[0],'yyyy',0)
        with self.assertRaises(ValueError):
            self.translate(167, args)

    def test_masked_swizzle(self):
        args = [(0,[1],'yz',0), (0,[2],'xxxx',0), (4,[44],'',0), (7,[0],'wzxw',0)]
        result = self.translate(167, args)
        self.assertEqual(result.count('t0['), 2)
        self.assertIn('+0]', result)
        self.assertIn('+2]', result)

    def test_integer_operations(self):
        args = [(0,[i],'xyzw',0) for i in range(4)]
        for op in (41,85):
            self.assertIn('&uint4(31u)', self.translate(op, args[:3]))
        div = self.translate(78,args)
        self.assertEqual(div.count('max('), 2)
        self.assertEqual(div.count('0xffffffffu'), 2)
