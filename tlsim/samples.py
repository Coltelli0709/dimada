"""内置 TeleScan 风格样本（.tlscan）。

所有样本均为确定性构造，仅用于演示与测试：
    Realtek RTL8125 2.5GbE / Intel I225-V 2.5GbE / Samsung 980 NVMe SSD
"""

import struct

from .tlscan import SPACE_BAR_PROBE, SPACE_CONFIG, SPACE_MSIX, build_tlscan


def _pack(dwords):
    return struct.pack("<%dI" % len(dwords), *dwords)


def _realtek_rtl8125() -> bytes:
    dw = [0] * 64
    dw[0] = 0x812510EC          # 10EC:8125
    dw[1] = 0x00100006          # Status: 能力链表; Command: MEM + 总线主控
    dw[2] = 0x02000005          # Class 0x02 / Sub 0x00 / ProgIF 0x00 / Rev 0x05
    dw[4] = 0xFC300004          # BAR0: MEM64 @ 0xFC300000 (64 KB)
    dw[5] = 0x00000000
    dw[6] = 0xFC320004          # BAR2: MEM64 @ 0xFC320000 (16 KB, MSI-X 表)
    dw[7] = 0x00000000
    dw[8] = 0x0000E001          # BAR4: IO @ 0xE000 (256 B)
    dw[11] = 0x812510EC         # 子系统 10EC:8125
    dw[13] = 0x00000040         # 能力链表指针 0x40
    dw[15] = 0x00000100         # 中断引脚 INTA
    # 0x40 PM 能力 (next 0x50)
    dw[16] = 0x00035001
    # 0x50 MSI 能力 (next 0x60, 64 位)
    dw[20] = 0x00806005
    dw[21] = 0xFED00000
    # 0x60 MSI-X 能力 (next 0x70, 8 个向量)
    dw[24] = 0x00077011
    dw[25] = 0x00000002         # 表: BIR 2, 偏移 0
    dw[26] = 0x00002002         # PBA: BIR 2, 偏移 0x2000
    # 0x70 PCIe 能力 (next 0x00, 版本 2)
    dw[28] = 0x00020010
    dw[29] = 0x00008002         # DevCap: 最大负载 512B + Role-Based Error Reporting
    dw[31] = 0x00000012         # LinkCap: 5 GT/s (Gen2), x1
    dw[32] = 0x00120000         # LinkCtl 0 / LinkStatus: 当前 5 GT/s x1

    # 扩展配置空间：AER @0x100 (next 0x200)，DSN @0x200 (next 0)
    ext_aer = [0x20010001, 0x00000000, 0x00400000, 0x00400000,
               0x00000000, 0x00002000, 0x00000000, 0x00000000, 0x00000000]
    ext_dsn = [0x00010003, 0x12345678, 0x9ABCDEF0]

    entries = [
        {"space": SPACE_CONFIG, "offset": 0x000, "data": _pack(dw)},
        {"space": SPACE_CONFIG, "offset": 0x100, "data": _pack(ext_aer)},
        {"space": SPACE_CONFIG, "offset": 0x200, "data": _pack(ext_dsn)},
        {"space": SPACE_BAR_PROBE, "aux": 0, "data": struct.pack("<2I", 0xFFFF0004, 0xFFFFFFFF)},
        {"space": SPACE_BAR_PROBE, "aux": 2, "data": struct.pack("<2I", 0xFFFFC004, 0xFFFFFFFF)},
        {"space": SPACE_BAR_PROBE, "aux": 4, "data": struct.pack("<1I", 0xFFFFFF01)},
        {"space": SPACE_MSIX, "aux": 0, "data": b"\x00" * 128},
        {"space": SPACE_MSIX, "aux": 1, "data": struct.pack("<1I", 0)},
    ]
    return build_tlscan("Realtek RTL8125 2.5GbE", entries, captured_at=1768464000, flags=1)


def _intel_i225() -> bytes:
    dw = [0] * 64
    dw[0] = 0x15F38086          # 8086:15F3
    dw[1] = 0x00100006
    dw[2] = 0x02000003          # 以太网, Rev 0x03
    dw[4] = 0xFEBC0000          # BAR0: MEM32 @ 0xFEBC0000 (2 MB)
    dw[7] = 0xFE800004          # BAR3: MEM64 @ 0xFE800000 (16 KB, MSI-X 表)
    dw[8] = 0x00000000
    dw[11] = 0x15F38086         # 子系统 8086:15F3
    dw[13] = 0x00000040
    dw[15] = 0x00000100
    # 0x40 PM (next 0x50)
    dw[16] = 0x00035001
    # 0x50 MSI (next 0x60, 32 位)
    dw[20] = 0x00006005
    dw[21] = 0xFEE00000
    # 0x60 MSI-X (next 0x70, 4 个向量)
    dw[24] = 0x00037011
    dw[25] = 0x00000003         # 表: BIR 3, 偏移 0
    dw[26] = 0x00002003         # PBA: BIR 3, 偏移 0x2000
    # 0x70 PCIe (next 0x00, 版本 2)
    dw[28] = 0x00020010
    dw[29] = 0x00008001         # 最大负载 256B
    dw[31] = 0x00000013         # LinkCap: 8 GT/s (Gen3), x1
    dw[32] = 0x00130000         # LinkStatus: 当前 8 GT/s x1

    entries = [
        {"space": SPACE_CONFIG, "offset": 0x000, "data": _pack(dw)},
        {"space": SPACE_BAR_PROBE, "aux": 0, "data": struct.pack("<1I", 0xFFE00000)},
        {"space": SPACE_BAR_PROBE, "aux": 3, "data": struct.pack("<2I", 0xFFFFC004, 0xFFFFFFFF)},
        {"space": SPACE_MSIX, "aux": 0, "data": b"\x00" * 64},
        {"space": SPACE_MSIX, "aux": 1, "data": struct.pack("<1I", 0)},
    ]
    return build_tlscan("Intel I225-V 2.5GbE", entries, captured_at=1768550400, flags=0)


def _samsung_980() -> bytes:
    dw = [0] * 64
    dw[0] = 0xA809144D          # 144D:A809
    dw[1] = 0x00100006
    dw[2] = 0x01080201          # NVMe (Class 0x01 / Sub 0x08 / ProgIF 0x02), Rev 0x01
    dw[4] = 0xFBE0000C          # BAR0: MEM64 可预取 @ 0xFBE00000 (16 KB)
    dw[5] = 0x00000000
    dw[11] = 0xA809144D         # 子系统 144D:A809
    dw[13] = 0x00000040
    dw[15] = 0x00000100
    # 0x40 PM (next 0x50)
    dw[16] = 0x00035001
    # 0x50 MSI-X (next 0x60, 8 个向量)
    dw[20] = 0x00076011
    dw[21] = 0x00002000         # 表: BIR 0, 偏移 0x2000
    dw[22] = 0x00003000         # PBA: BIR 0, 偏移 0x3000
    # 0x60 MSI (next 0x70, 64 位)
    dw[24] = 0x00807005
    dw[25] = 0xFEE00000
    # 0x70 PCIe (next 0x00, 版本 2)
    dw[28] = 0x00020010
    dw[29] = 0x00008002         # 最大负载 512B
    dw[31] = 0x00000044         # LinkCap: 16 GT/s (Gen4), x4
    dw[32] = 0x00440000         # LinkStatus: 当前 16 GT/s x4

    entries = [
        {"space": SPACE_CONFIG, "offset": 0x000, "data": _pack(dw)},
        {"space": SPACE_BAR_PROBE, "aux": 0, "data": struct.pack("<2I", 0xFFFFC00C, 0xFFFFFFFF)},
        {"space": SPACE_MSIX, "aux": 0, "data": b"\x00" * 128},
        {"space": SPACE_MSIX, "aux": 1, "data": struct.pack("<1I", 0)},
    ]
    return build_tlscan("Samsung 980 NVMe SSD", entries, captured_at=1768636800, flags=0)


SAMPLES = [
    {
        "key": "realtek-rtl8125",
        "filename": "Realtek0.tlscan",
        "label": "Realtek RTL8125 2.5GbE",
        "description": "2.5GbE 网卡：64 位 BAR + MSI/MSI-X + 扩展配置空间 (AER / DSN)",
        "build": _realtek_rtl8125,
    },
    {
        "key": "intel-i225",
        "filename": "IntelI225.tlscan",
        "label": "Intel I225-V 2.5GbE",
        "description": "Intel 2.5GbE：32 位 BAR + MSI / MSI-X，PCIe Gen3 x1",
        "build": _intel_i225,
    },
    {
        "key": "samsung-980",
        "filename": "Samsung980.tlscan",
        "label": "Samsung 980 NVMe SSD",
        "description": "NVMe 固态硬盘：64 位可预取 BAR + MSI/MSI-X，PCIe Gen4 x4",
        "build": _samsung_980,
    },
]


def sample_list():
    return [
        {"key": s["key"], "filename": s["filename"], "label": s["label"],
         "description": s["description"], "size": len(s["build"]())}
        for s in SAMPLES
    ]


def get_sample(key: str):
    """按 key 取样本：返回 (filename, bytes)；不存在返回 None。"""
    for s in SAMPLES:
        if s["key"] == key:
            return s["filename"], s["build"]()
    return None
