"""Regression tests for single-device XML .tlscan snapshots."""
import struct
import unittest

from tlsim.errors import TlscanFormatError
from tlsim.pipeline import analyze, convert_bytes, summary
from tlsim.simbin import parse_simbin, to_coe
from tlsim.tlscan import parse_tlscan


def device(data):
    return b"<device><config_space><bytes>" + data + b"</bytes></config_space></device>"


class TestXmlSnapshot(unittest.TestCase):
    def test_complete_snapshot(self):
        cfg = bytes.fromhex("ec 10 68 81") + bytes(252)
        ext = bytes(range(256)) * 15
        payload = (cfg + ext).hex(" ").encode().replace(b" ", b"\r\n ")
        xml = b"<devices>" + device(payload) + b"</devices>"
        result = summary(analyze(xml))
        self.assertEqual(result["device"]["sysid"], "10ec:8168")
        self.assertTrue(result["ext_config_complete"])
        self.assertEqual(result["tlscan"]["format"], "XML")
        self.assertIsNone(result["tlscan"]["entries"][0]["crc_ok"])
        image, name, _ = convert_bytes(xml, "demo.tlscan")
        self.assertEqual(name, "demo_sim.bin")
        parts = parse_simbin(image)["payloads"]
        self.assertEqual(parts["CFG0"] + parts["EXTC"], cfg + ext)
        self.assertNotIn("MSIX", parts)
        coe, name, _ = convert_bytes(xml, "demo.xml", "coe")
        self.assertEqual(name, "demo.coe")
        self.assertEqual(coe.decode(), to_coe(cfg))

    def test_device_root_and_bom(self):
        xml = b'\xef\xbb\xbf  <?xml version="1.0"?>\n' + device(b"00 " * 256)
        self.assertIsNone(analyze(xml)["parts"]["ext"])

    def test_telescan_export_layout(self):
        """TeleScan 导出形态：<devices> 包裹、device 带 bus/device/function 属性、
        32 字节/行、4096 字节配置空间，且 </bytes> 紧贴最后一个字节。"""
        cfg = bytearray(256)
        struct.pack_into("<HH", cfg, 0x00, 0x10EC, 0x8168)
        struct.pack_into("<I", cfg, 0x10, 0x00004F01)  # BAR0: IO，无探测条目 → size 0
        payload = bytes(cfg) + bytes(3840)
        hexstr = payload.hex()
        lines = [hexstr[i:i + 64] for i in range(0, len(hexstr), 64)]  # 32 字节/行
        text = ('<devices>\n'
                ' <device function="0x00" device="0x00" type="pciexpress" bus="0x05">\n'
                '  <config_space>\n'
                '   <bytes>\n ' + "\n ".join(lines) + '</bytes>\n'
                '  </config_space>\n'
                ' </device>\n'
                '</devices>\n')
        xml = text.encode("utf-8")

        s = summary(analyze(xml, "1218.tlscan"))
        self.assertEqual(s["device"]["sysid"], "10ec:8168")
        self.assertEqual(s["tlscan"]["format"], "XML")
        self.assertEqual(s["tlscan"]["label"], "PCIe XML 05:00.0")
        self.assertTrue(s["ext_config_present"])
        self.assertEqual(s["tlscan"]["entries"][0]["dwords"], 1024)
        self.assertEqual([b["size_text"] for b in s["bars"]], ["未探测"])

        image, name, _ = convert_bytes(xml, "1218.tlscan")
        self.assertEqual(name, "1218_sim.bin")
        info = parse_simbin(image)
        self.assertEqual([x["tag"] for x in info["sections"]],
                         ["CFG0", "EXTC", "MASK", "BARS", "IDNT"])
        self.assertEqual(info["payloads"]["CFG0"] + info["payloads"]["EXTC"], payload)
        self.assertEqual(info["device"]["vendor_id"], 0x10EC)
        self.assertEqual(info["device"]["device_id"], 0x8168)

    def test_invalid_xml(self):
        for xml in (b"<devices>", b"<other/>", b"<device/>", device(b"zz"),
                    device(b"00 " * 255), device(b"00 " * 4097),
                    b"<!DOCTYPE device>" + device(b"00 " * 256),
                    b"<devices>" + device(b"00 " * 256) * 2 + b"</devices>"):
            with self.subTest(xml=xml[:48]), self.assertRaises(TlscanFormatError):
                parse_tlscan(xml)
