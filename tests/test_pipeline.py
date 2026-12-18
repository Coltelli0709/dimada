"""TL仿真工坊单元测试（仅用标准库 unittest）。

运行：
    python -m unittest discover -s tests -v
"""

import os
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tlsim import cli  # noqa: E402
from tlsim.boards import BOARDS, DEFAULT_BOARD, board_list, get_board  # noqa: E402
from tlsim.errors import SimBinError, TlsimError, TlscanFormatError  # noqa: E402
from tlsim.pipeline import analyze, build_image, convert_bytes, summary  # noqa: E402
from tlsim.samples import SAMPLES, get_sample  # noqa: E402
from tlsim.simbin import (FLAG_BARS, FLAG_BOARD, FLAG_EXTC, FLAG_IDNT,  # noqa: E402
                          FLAG_MASK, FLAG_MSIX, build_simbin, parse_simbin,
                          to_coe, verify_simbin)
from tlsim.tlscan import build_tlscan, parse_tlscan, split_tlscan  # noqa: E402


class SampleBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.realtek_name, cls.realtek_bytes = get_sample("realtek-rtl8125")
        cls.intel_name, cls.intel_bytes = get_sample("intel-i225")
        cls.nvme_name, cls.nvme_bytes = get_sample("samsung-980")


class TestTlscanParse(SampleBase):
    def test_magic_and_meta(self):
        tf = parse_tlscan(self.realtek_bytes)
        self.assertEqual(tf.label, "Realtek RTL8125 2.5GbE")
        self.assertEqual(tf.captured_at, 1768464000)
        self.assertEqual(tf.flags, 1)
        self.assertEqual(len(tf.entries), 8)
        self.assertEqual(tf.entries[0].space, 0)
        self.assertEqual(tf.entries[0].dword_count, 64)

    def test_split_cfg_and_ext(self):
        tf = parse_tlscan(self.realtek_bytes)
        parts = split_tlscan(tf)
        self.assertEqual(len(parts["cfg"]), 256)
        self.assertIsNotNone(parts["ext"])
        self.assertEqual(len(parts["ext"]), 3840)
        # vendor/device
        self.assertEqual(struct.unpack_from("<HH", parts["cfg"], 0), (0x10EC, 0x8125))
        # 扩展配置空间 AER 的 extended cap id = 0x0001
        self.assertEqual(struct.unpack_from("<I", parts["ext"], 0)[0] & 0xFFFF, 0x0001)
        self.assertIn(0, parts["bar_probes"])
        self.assertIn(2, parts["bar_probes"])
        self.assertIsNotNone(parts["msix_table"])
        self.assertEqual(len(parts["msix_table"]), 128)

    def test_bad_magic(self):
        with self.assertRaises(TlscanFormatError):
            parse_tlscan(b"NOTATLSCAN" + b"\x00" * 100)

    def test_too_short(self):
        with self.assertRaises(TlscanFormatError):
            parse_tlscan(b"TLSCAN1\x00")

    def test_truncated(self):
        with self.assertRaises(TlscanFormatError):
            parse_tlscan(self.realtek_bytes[:-10])

    def test_bad_entry_crc(self):
        data = bytearray(self.realtek_bytes)
        # 破坏第一个条目的载荷（配置空间 dw0），CRC 不变 → 应被条目级 CRC 抓到
        tf = parse_tlscan(self.realtek_bytes)
        e0 = tf.entries[0]
        data[e0.data_offset] ^= 0xFF
        with self.assertRaises(TlscanFormatError) as cm:
            parse_tlscan(bytes(data))
        self.assertIn("CRC32", str(cm.exception))

    def test_missing_config_space(self):
        # 只有 BAR 探测条目、没有 0x00–0xFF 配置空间 → 拒绝
        raw = build_tlscan("空样本", [
            {"space": 2, "aux": 0, "data": struct.pack("<1I", 0xFFFF0000)},
        ])
        tf = parse_tlscan(raw)
        with self.assertRaises(TlscanFormatError):
            split_tlscan(tf)

    def test_build_roundtrip(self):
        label = "往返测试"
        dw = [0x12345678] * 64
        raw = build_tlscan(label, [{"space": 0, "offset": 0, "data": struct.pack("<64I", *dw)}],
                           captured_at=42, flags=0)
        tf = parse_tlscan(raw)
        self.assertEqual(tf.label, label)
        self.assertEqual(tf.captured_at, 42)
        parts = split_tlscan(tf)
        self.assertEqual(struct.unpack("<64I", parts["cfg"])[0], 0x12345678)
        self.assertIsNone(parts["ext"])


class TestPciDecode(SampleBase):
    def test_realtek_device(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        dev = a["device"]
        self.assertEqual((dev["vendor_id"], dev["device_id"]), (0x10EC, 0x8125))
        self.assertEqual(dev["vendor_name"], "Realtek")
        self.assertEqual(dev["revision_id"], 0x05)
        self.assertEqual(dev["class_code"], 0x02)
        self.assertIn("以太网", dev["class_text"])
        self.assertEqual(dev["header_type"], 0)
        self.assertEqual(dev["interrupt_pin"], 1)
        self.assertEqual(dev["subsystem_vendor_id"], 0x10EC)
        ids = [c["id"] for c in dev["capabilities"]]
        self.assertEqual(ids, [0x01, 0x05, 0x11, 0x10])
        self.assertEqual([c["offset"] for c in dev["capabilities"]], [0x40, 0x50, 0x60, 0x70])

    def test_realtek_caps(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        caps = {c["id"]: c["details"] for c in a["device"]["capabilities"]}
        self.assertTrue(caps[0x05]["is_64bit"])
        self.assertEqual(caps[0x05]["addr"], 0xFED00000)
        self.assertEqual(caps[0x05]["data"], 0)
        self.assertEqual(caps[0x11]["table_size"], 8)
        self.assertEqual(caps[0x11]["table_bir"], 2)
        self.assertEqual(caps[0x11]["pba_bir"], 2)
        self.assertEqual(caps[0x11]["pba_offset"], 0x2000)
        p = caps[0x10]
        self.assertEqual(p["version"], 2)
        self.assertEqual(p["max_payload_bytes"], 512)
        self.assertEqual(p["link_speed_gt"], 5.0)
        self.assertEqual(p["max_link_width"], 1)
        self.assertEqual(p["cur_link_speed_gt"], 5.0)
        self.assertEqual(p["cur_link_width"], 1)

    def test_realtek_bars(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        bars = {b["index"]: b for b in a["bars"]}
        self.assertEqual(bars[0]["kind"], 3)          # MEM64
        self.assertEqual(bars[0]["base"], 0xFC300000)
        self.assertEqual(bars[0]["size"], 0x10000)
        self.assertEqual(bars[2]["kind"], 3)
        self.assertEqual(bars[2]["base"], 0xFC320000)
        self.assertEqual(bars[2]["size"], 0x4000)
        self.assertEqual(bars[4]["kind"], 1)          # IO
        self.assertEqual(bars[4]["size"], 0x100)
        self.assertEqual(len(bars), 3)

    def test_realtek_writemask(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        wm = a["writemask"]
        self.assertEqual(len(wm), 64)
        self.assertEqual(wm[0], 0)                    # VID/DID 只读
        self.assertEqual(wm[1], 0xF8080547)           # Command / Status W1C
        self.assertEqual(wm[3], 0x0000FFFF)           # Cache Line / Latency
        self.assertEqual(wm[4], 0xFFFF0000)           # BAR0 低 DWORD
        self.assertEqual(wm[5], 0xFFFFFFFF)           # BAR0 高 DWORD
        self.assertEqual(wm[6], 0xFFFFC000)           # BAR2 低 DWORD
        self.assertEqual(wm[8], 0xFFFFFF00)           # BAR4 IO
        self.assertEqual(wm[17], 0x00000003)          # PMCSR
        self.assertEqual(wm[21], 0xFFFFFFFC)          # MSI 地址低
        self.assertEqual(wm[22], 0xFFFFFFFF)          # MSI 地址高
        self.assertEqual(wm[23], 0x0000FFFF)          # MSI 数据
        self.assertEqual(wm[24], 0xC0000000)          # MSI-X 控制
        self.assertEqual(wm[30], 0x001FFFFF)          # DevCtl + DevSta W1C
        self.assertEqual(wm[32], 0x0000FFFF)          # LinkCtl
        self.assertEqual(wm[38], 0xFFFFFFFF)          # DevCtl2 + DevSta2
        self.assertEqual(wm[40], 0x0000FFFF)          # LinkCtl2

    def test_intel_device(self):
        a = analyze(self.intel_bytes, self.intel_name)
        dev = a["device"]
        self.assertEqual((dev["vendor_id"], dev["device_id"]), (0x8086, 0x15F3))
        caps = {c["id"]: c["details"] for c in dev["capabilities"]}
        self.assertFalse(caps[0x05]["is_64bit"])
        self.assertEqual(caps[0x11]["table_size"], 4)
        self.assertEqual(caps[0x10]["link_speed_gt"], 8.0)
        self.assertEqual(caps[0x10]["max_payload_bytes"], 256)
        bars = {b["index"]: b for b in a["bars"]}
        self.assertEqual(bars[0]["kind"], 2)          # MEM32
        self.assertEqual(bars[0]["size"], 0x200000)
        self.assertEqual(bars[3]["kind"], 3)          # MEM64
        self.assertEqual(bars[3]["size"], 0x4000)
        # 32 位 MSI 的写掩码：数据在 +8（0x58）
        wm = a["writemask"]
        self.assertEqual(wm[22], 0x0000FFFF)

    def test_nvme_device(self):
        a = analyze(self.nvme_bytes, self.nvme_name)
        dev = a["device"]
        self.assertEqual((dev["vendor_id"], dev["device_id"]), (0x144D, 0xA809))
        self.assertIn("NVMe", dev["class_text"])
        caps = {c["id"]: c["details"] for c in dev["capabilities"]}
        self.assertEqual(caps[0x10]["link_speed_gt"], 16.0)
        self.assertEqual(caps[0x10]["max_link_width"], 4)
        bars = {b["index"]: b for b in a["bars"]}
        self.assertTrue(bars[0]["prefetchable"])
        self.assertEqual(bars[0]["size"], 0x4000)


class TestSimBin(SampleBase):
    def test_build_and_parse(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        image = build_image(a)
        info = parse_simbin(image)
        self.assertEqual(info["version"], 1)
        self.assertEqual(info["image_size"], len(image))
        self.assertEqual(info["timestamp"], 1768464000)
        self.assertEqual(info["device"]["vendor_id"], 0x10EC)
        self.assertEqual(info["device"]["device_id"], 0x8125)
        tags = [s["tag"] for s in info["sections"]]
        self.assertEqual(tags, ["CFG0", "EXTC", "MASK", "BARS", "MSIX", "IDNT"])
        flags = info["flags"]
        for f in (FLAG_EXTC, FLAG_MASK, FLAG_BARS, FLAG_MSIX, FLAG_IDNT):
            self.assertTrue(flags & f)
        self.assertEqual(len(info["payloads"]["CFG0"]), 256)
        self.assertEqual(info["payloads"]["CFG0"], a["parts"]["cfg"])
        self.assertEqual(len(info["payloads"]["EXTC"]), 3840)
        self.assertEqual(len(info["payloads"]["MASK"]), 256)
        self.assertEqual(len(info["payloads"]["BARS"]), 3 * 24)
        self.assertEqual(len(info["payloads"]["MSIX"]), 8 + 128)
        cnt, pba = struct.unpack_from("<HH", info["payloads"]["MSIX"], 0)
        self.assertEqual((cnt, pba), (8, 1))

    def test_verify_ok(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        rep = verify_simbin(build_image(a))
        self.assertEqual(rep["checks"][0], "CFG0 节 256 字节（0x00–0xFF 常规配置空间）")
        self.assertGreaterEqual(len(rep["checks"]), 3)

    def test_tamper_detected(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        image = bytearray(build_image(a))
        image[-1] ^= 0x01
        with self.assertRaises(SimBinError):
            parse_simbin(bytes(image))

    def test_bad_magic(self):
        with self.assertRaises(SimBinError):
            parse_simbin(b"NOTASIMBIN" + b"\x00" * 100)

    def test_truncated_image(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        image = build_image(a)
        with self.assertRaises(SimBinError):
            parse_simbin(image[:-1])

    def test_timestamp_override(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        info = parse_simbin(build_image(a, timestamp=12345))
        self.assertEqual(info["timestamp"], 12345)

    def test_deterministic(self):
        a1 = analyze(self.realtek_bytes, self.realtek_name)
        a2 = analyze(self.realtek_bytes, self.realtek_name)
        self.assertEqual(build_image(a1), build_image(a2))

    def test_no_ext_sample(self):
        # 无扩展配置空间的样本：不应出现 EXTC 节，但仍带 MSIX 节（4 个向量）
        a = analyze(self.intel_bytes, self.intel_name)
        image = build_image(a)
        info = parse_simbin(image)
        tags = [s["tag"] for s in info["sections"]]
        self.assertNotIn("EXTC", tags)
        self.assertIn("MSIX", tags)
        self.assertEqual(struct.unpack_from("<H", info["payloads"]["MSIX"], 0)[0], 4)

    def test_coe(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        text = to_coe(a["parts"]["cfg"])
        lines = text.strip().splitlines()
        self.assertEqual(lines[0], "memory_initialization_radix=16;")
        self.assertEqual(lines[1], "memory_initialization_vector=")
        self.assertEqual(len(lines), 66)
        self.assertEqual(lines[2], "812510ec,")
        self.assertTrue(lines[-1].endswith(";"))
        self.assertEqual(lines[-1], "00000000;")

    def test_build_simbin_minimal(self):
        # CFG0 的 dw0 必须与头部身份一致（0x5678:0x1234），其余全 0
        cfg = struct.pack("<64I", *([0x56781234] + [0] * 63))
        img = build_simbin(device={"vendor_id": 0x1234, "device_id": 0x5678}, cfg=cfg)
        info = parse_simbin(img)
        self.assertEqual([s["tag"] for s in info["sections"]], ["CFG0"])
        self.assertEqual(info["flags"], 0)
        self.assertEqual(verify_simbin(img)["checks"][-1], "各节与标志位一致")
        # 头部身份与 CFG0 不一致时必须被 verify 拒绝
        bad = build_simbin(device={"vendor_id": 0x9999, "device_id": 0x5678}, cfg=cfg)
        with self.assertRaises(SimBinError):
            verify_simbin(bad)


class TestPipelineAndCli(SampleBase):
    def test_summary_shape(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        s = summary(a)
        self.assertTrue(s["ok"])
        self.assertEqual(s["device"]["sysid"], "10ec:8125")
        self.assertEqual(len(s["config_space"]["hex"]), 512)
        self.assertEqual(len(s["config_space"]["dwords"]), 64)
        self.assertEqual(len(s["writemask"]), 64)
        self.assertEqual(len(s["capabilities"]), 4)
        self.assertEqual(s["msix"]["table_size"], 8)
        self.assertEqual(s["pcie"]["link_speed_gt"], 5.0)
        self.assertEqual(s["bars"][0]["size_text"], "64 KB")
        self.assertTrue(s["ext_config_present"])
        self.assertEqual(s["image_preview"]["sections"][0]["tag"], "CFG0")

    def test_convert_formats(self):
        img, name, mime = convert_bytes(self.realtek_bytes, "Realtek0.tlscan", "simbin")
        self.assertEqual(name, "Realtek0_sim.bin")
        self.assertEqual(mime, "application/octet-stream")
        parse_simbin(img)
        coe, cname, _ = convert_bytes(self.realtek_bytes, "Realtek0.tlscan", "coe")
        self.assertEqual(cname, "Realtek0.coe")
        self.assertIn(b"memory_initialization_vector", coe)
        raw, rname, _ = convert_bytes(self.realtek_bytes, "Realtek0.tlscan", "raw")
        self.assertEqual(rname, "Realtek0_cfgspace.bin")
        self.assertEqual(len(raw), 256)

    def test_cli_convert_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            tl = os.path.join(td, "Realtek0.tlscan")
            out = os.path.join(td, "out.bin")
            with open(tl, "wb") as f:
                f.write(self.realtek_bytes)
            rc = cli.main(["convert", tl, "-o", out], )
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(out))
            with open(out, "rb") as f:
                image = f.read()
            verify_simbin(image)
            rc = cli.main(["verify", out])
            self.assertEqual(rc, 0)
            rc = cli.main(["inspect", tl])
            self.assertEqual(rc, 0)

    def test_cli_bad_file_returns_1(self):
        with tempfile.TemporaryDirectory() as td:
            bad = os.path.join(td, "bad.tlscan")
            with open(bad, "wb") as f:
                f.write(b"not a tlscan")
            rc = cli.main(["inspect", bad])
            self.assertEqual(rc, 1)

    def test_cli_sample(self):
        with tempfile.TemporaryDirectory() as td:
            rc = cli.main(["sample", td])
            self.assertEqual(rc, 0)
            names = os.listdir(td)
            self.assertIn("Realtek0.tlscan", names)
            self.assertIn("Realtek0_sim.bin", names)
            self.assertIn("IntelI225.tlscan", names)
            self.assertIn("Samsung980.tlscan", names)

    def test_samples_list(self):
        self.assertEqual(len(SAMPLES), 3)
        for s in SAMPLES:
            fn, raw = get_sample(s["key"])
            self.assertTrue(fn.endswith(".tlscan"))
            parse_tlscan(raw)

    def test_crc32_recompute(self):
        # 头部整镜像 CRC32 必须等于 zlib.crc32(image[28:])
        a = analyze(self.nvme_bytes, self.nvme_name)
        image = build_image(a)
        stored = struct.unpack_from("<I", image, 24)[0]
        self.assertEqual(stored, zlib.crc32(image[28:]) & 0xFFFFFFFF)


class TestBoard(SampleBase):
    def test_board_list(self):
        keys = [b["key"] for b in board_list()]
        self.assertIn("cap75t", keys)
        self.assertEqual(DEFAULT_BOARD, "cap75t")
        b = get_board("cap75t")
        self.assertIsNotNone(b)
        self.assertEqual(b["code"], "CAP75T")
        self.assertEqual(b["flash_size"], 16 * 1024 * 1024)
        self.assertEqual(len(BOARDS[0]["code"]), 6)

    def test_cap75t_section(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        image = build_image(a, board="cap75t")
        info = parse_simbin(image)
        tags = [s["tag"] for s in info["sections"]]
        self.assertEqual(tags[-1], "BRD0")
        self.assertTrue(info["flags"] & FLAG_BOARD)
        rec = info["payloads"]["BRD0"]
        self.assertEqual(len(rec), 32)
        self.assertEqual(rec[:8], b"CAP75T\x00\x00")
        self.assertEqual(struct.unpack_from("<H", rec, 8)[0], 0x75)
        self.assertEqual(struct.unpack_from("<I", rec, 12)[0], 16 * 1024 * 1024)
        self.assertEqual(struct.unpack_from("<I", rec, 16)[0], 256)
        self.assertEqual(struct.unpack_from("<I", rec, 20)[0], 4096)
        self.assertEqual(struct.unpack_from("<I", rec, 24)[0], 0)
        verify_simbin(image)

    def test_no_board_by_default(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        info = parse_simbin(build_image(a))
        self.assertNotIn("BRD0", [s["tag"] for s in info["sections"]])
        self.assertEqual(info["flags"] & FLAG_BOARD, 0)

    def test_unknown_board(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        with self.assertRaises(TlsimError):
            build_image(a, board="no-such-board")

    def test_summary_with_board(self):
        a = analyze(self.realtek_bytes, self.realtek_name)
        s = summary(a, board="cap75t")
        self.assertEqual(s["board"]["key"], "cap75t")
        self.assertEqual(s["board"]["name"], "Captain 75T")
        self.assertIn("BRD0", [x["tag"] for x in s["image_preview"]["sections"]])
        s0 = summary(a)
        self.assertIsNone(s0["board"])
        self.assertNotIn("BRD0", [x["tag"] for x in s0["image_preview"]["sections"]])

    def test_cli_board(self):
        with tempfile.TemporaryDirectory() as td:
            tl = os.path.join(td, "Realtek0.tlscan")
            out1 = os.path.join(td, "with_board.bin")
            out2 = os.path.join(td, "no_board.bin")
            with open(tl, "wb") as f:
                f.write(self.realtek_bytes)
            self.assertEqual(cli.main(["convert", tl, "-o", out1]), 0)
            self.assertEqual(cli.main(["convert", tl, "-o", out2, "--board", "none"]), 0)
            with open(out1, "rb") as f:
                info1 = parse_simbin(f.read())
            with open(out2, "rb") as f:
                info2 = parse_simbin(f.read())
            self.assertIn("BRD0", [s["tag"] for s in info1["sections"]])
            self.assertTrue(info1["flags"] & FLAG_BOARD)
            self.assertNotIn("BRD0", [s["tag"] for s in info2["sections"]])


if __name__ == "__main__":
    unittest.main()
