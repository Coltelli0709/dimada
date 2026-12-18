"""PCIe 配置空间解码：设备身份、BAR、能力链表、MSI / MSI-X / PCIe 能力，
以及 TL-SIM-WM-1 写掩码策略（见 SPEC.md 第 3、4 节）。
"""

import struct

CAPABILITY_NAMES = {
    0x01: "电源管理 (PM)",
    0x02: "AGP",
    0x03: "VPD",
    0x04: "插槽标识 (Slot ID)",
    0x05: "MSI",
    0x06: "热插拔 (Hot-Plug)",
    0x07: "PCI-X",
    0x08: "HyperTransport",
    0x09: "厂商自定义 (Vendor-Specific)",
    0x0A: "调试端口 (Debug Port)",
    0x0B: "CompactPCI (CCRC)",
    0x0C: "SHPC 热插拔控制器",
    0x0D: "PCI 桥子系统厂商 ID (SSVID)",
    0x0E: "AGP 8x",
    0x0F: "安全设备 (Secure Device)",
    0x10: "PCI Express (PCIe)",
    0x11: "MSI-X",
    0x12: "SATA AHCI",
    0x13: "PCIe 高级特性 (AF)",
    0x14: "增强型分配 (EA)",
    0x15: "FPB",
    0x1D: "下游端口遏制 (DPC)",
    0x1E: "L1 PM 子状态",
    0x1F: "精确时间测量 (PTM)",
}

CLASS_NAMES = {
    0x00: "未分类",
    0x01: "大容量存储控制器",
    0x02: "网络控制器",
    0x03: "显示控制器",
    0x04: "多媒体设备",
    0x05: "内存控制器",
    0x06: "桥接设备",
    0x07: "通信控制器",
    0x08: "系统外设",
    0x09: "输入设备",
    0x0A: "扩展坞",
    0x0B: "处理器",
    0x0C: "串行总线控制器",
    0x0D: "无线控制器",
    0x0E: "智能 IO 控制器",
    0x0F: "卫星通信控制器",
    0x10: "加密控制器",
    0x11: "信号处理控制器",
    0x12: "加速器",
    0x13: "非易失性存储器",
    0x40: "协处理器",
    0xFF: "未指定",
}

CLASS_SUBNAMES = {
    (0x01, 0x00): "SCSI 存储控制器",
    (0x01, 0x01): "IDE 控制器",
    (0x01, 0x05): "ATA 控制器",
    (0x01, 0x06): "SATA AHCI 控制器",
    (0x01, 0x08): "NVMe (NVM Express)",
    (0x02, 0x00): "以太网控制器",
    (0x02, 0x80): "其他网络控制器",
    (0x03, 0x00): "VGA 兼容控制器",
    (0x03, 0x80): "其他显示控制器",
    (0x04, 0x01): "音频设备",
    (0x04, 0x03): "音频设备",
    (0x06, 0x04): "PCIe 桥",
    (0x0C, 0x00): "USB UHCI 控制器",
    (0x0C, 0x03): "USB xHCI 控制器",
    (0x0C, 0x80): "其他串行总线控制器",
    (0x0D, 0x11): "蓝牙控制器",
}

VENDOR_NAMES = {
    0x8086: "Intel",
    0x10EC: "Realtek",
    0x144D: "Samsung",
    0x1B21: "ASMedia",
    0x1B36: "Red Hat / QEMU",
    0x1AF4: "Virtio",
    0x10DE: "NVIDIA",
    0x1002: "AMD / ATI",
    0x1022: "AMD",
    0x15B7: "SanDisk",
    0x1987: "Phison",
    0x1CC1: "ADATA",
    0x126F: "Silicon Motion",
    0x1E0F: "Kioxia",
    0x1179: "Toshiba",
    0x14E4: "Broadcom",
    0x1969: "Qualcomm Atheros",
    0x1D0F: "Amazon",
    0x1414: "Microsoft",
    0x1D6A: "Aquantia",
    0x1BB1: "Seagate",
    0x1C5C: "SK hynix",
    0x2646: "Kingston",
    0x8087: "Intel (无线)",
    0x1B4B: "Marvell",
}

HEADER_TYPE_NAMES = {
    0: "Endpoint (0x00)",
    1: "PCI-to-PCI 桥 (0x01)",
    2: "CardBus 桥 (0x02)",
}

INTERRUPT_PIN_NAMES = {0: "无", 1: "INTA", 2: "INTB", 3: "INTC", 4: "INTD"}

COMMAND_BITS = (
    (0, "IO 空间"),
    (1, "内存空间"),
    (2, "总线主控"),
    (3, "特殊周期"),
    (4, "内存写无效"),
    (5, "VGA 调色板侦听"),
    (6, "奇偶校验错误响应"),
    (8, "SERR 使能"),
    (10, "中断禁用"),
)

_SPEED_TABLE = {1: 2.5, 2: 5.0, 3: 8.0, 4: 16.0, 5: 32.0, 6: 64.0}


def _u8(b, off):
    return b[off] if 0 <= off < len(b) else 0


def _u16(b, off):
    if off < 0 or off + 2 > len(b):
        return 0
    return struct.unpack_from("<H", b, off)[0]


def _u32(b, off):
    if off < 0 or off + 4 > len(b):
        return 0
    return struct.unpack_from("<I", b, off)[0]


def link_speed_gt(enc: int) -> float:
    return _SPEED_TABLE.get(enc, 0.0)


def decode_config_space(cfg: bytes) -> dict:
    """解码 256 字节 type-0 配置空间，返回设备身份 + 能力链表详情。"""
    if len(cfg) < 256:
        raise ValueError("config space 至少需要 256 字节")
    cfg = bytes(cfg[:256])

    vendor_id = _u16(cfg, 0x00)
    device_id = _u16(cfg, 0x02)
    command = _u16(cfg, 0x04)
    status = _u16(cfg, 0x06)
    revision_id = _u8(cfg, 0x08)
    prog_if = _u8(cfg, 0x09)
    subclass = _u8(cfg, 0x0A)
    class_code = _u8(cfg, 0x0B)
    header_type = _u8(cfg, 0x0E) & 0x7F
    subsys_vendor = _u16(cfg, 0x2C)
    subsys_device = _u16(cfg, 0x2E)
    cap_ptr = _u8(cfg, 0x34)
    intr_line = _u8(cfg, 0x3C)
    intr_pin = _u8(cfg, 0x3D)

    class_name = CLASS_NAMES.get(class_code, "未知类别 (0x%02x)" % class_code)
    subname = CLASS_SUBNAMES.get((class_code, subclass))
    class_text = "%s / %s" % (class_name, subname) if subname else class_name

    caps = walk_capabilities(cfg, cap_ptr)

    return {
        "vendor_id": vendor_id,
        "device_id": device_id,
        "vendor_name": VENDOR_NAMES.get(vendor_id, ""),
        "subsystem_vendor_id": subsys_vendor,
        "subsystem_device_id": subsys_device,
        "command": command,
        "status": status,
        "revision_id": revision_id,
        "prog_if": prog_if,
        "subclass": subclass,
        "class_code": class_code,
        "class_text": class_text,
        "header_type": header_type,
        "interrupt_line": intr_line,
        "interrupt_pin": intr_pin,
        "capability_pointer": cap_ptr,
        "capabilities": caps,
    }


def walk_capabilities(cfg: bytes, cap_ptr: int):
    """遍历能力链表，返回 [{id, name, offset, next, details}, ...]。"""
    caps = []
    seen = set()
    ptr = cap_ptr & 0xFC
    while ptr and ptr not in seen and len(caps) < 48:
        if ptr < 0x40 or ptr + 2 > 256:
            break
        seen.add(ptr)
        cid = _u8(cfg, ptr)
        nxt = _u8(cfg, ptr + 1)
        entry = {
            "id": cid,
            "name": CAPABILITY_NAMES.get(cid, "未知能力 (0x%02x)" % cid),
            "offset": ptr,
            "next": nxt & 0xFC,
            "details": {},
        }
        if cid == 0x01:  # PM
            entry["details"] = {"pmc": _u16(cfg, ptr + 2), "pmcsr": _u16(cfg, ptr + 4)}
        elif cid == 0x05:  # MSI
            ctrl = _u16(cfg, ptr + 2)
            is64 = bool(ctrl & 0x0080)
            addr = _u32(cfg, ptr + 4)
            if is64:
                addr |= _u32(cfg, ptr + 8) << 32
            entry["details"] = {
                "msg_ctrl": ctrl,
                "enable": bool(ctrl & 0x0001),
                "multi_msg_cap": (ctrl >> 1) & 0x7,
                "is_64bit": is64,
                "per_vector_masking": bool(ctrl & 0x0100),
                "addr": addr,
                "data": _u16(cfg, ptr + (12 if is64 else 8)),
            }
        elif cid == 0x11:  # MSI-X
            ctrl = _u16(cfg, ptr + 2)
            table = _u32(cfg, ptr + 4)
            pba = _u32(cfg, ptr + 8)
            entry["details"] = {
                "msg_ctrl": ctrl,
                "table_size": (ctrl & 0x7FF) + 1,
                "enable": bool(ctrl & 0x8000),
                "mask_all": bool(ctrl & 0x4000),
                "table_bir": table & 0x7,
                "table_offset": table & ~0x7,
                "pba_bir": pba & 0x7,
                "pba_offset": pba & ~0x7,
            }
        elif cid == 0x10:  # PCIe
            capreg = _u16(cfg, ptr + 2)
            devcap = _u32(cfg, ptr + 4)
            devctl = _u16(cfg, ptr + 8)
            devsta = _u16(cfg, ptr + 0x0A)
            linkcap = _u32(cfg, ptr + 0x0C)
            linkctl = _u16(cfg, ptr + 0x10)
            linksta = _u16(cfg, ptr + 0x12)
            entry["details"] = {
                "version": capreg & 0x0F,
                "device_type": (capreg >> 4) & 0xF,
                "devcap": devcap,
                "devctl": devctl,
                "devstatus": devsta,
                "linkcap": linkcap,
                "linkctl": linkctl,
                "linkstatus": linksta,
                "max_payload_bytes": 128 << (devcap & 0x7),
                "mps_selected_bytes": 128 << ((devctl >> 5) & 0x7),
                "link_speed_gt": link_speed_gt(linkcap & 0xF),
                "max_link_width": (linkcap >> 4) & 0x3F,
                "cur_link_speed_gt": link_speed_gt(linksta & 0xF),
                "cur_link_width": (linksta >> 4) & 0x3F,
            }
        else:
            entry["details"] = {"first_dword": "0x%08x" % _u32(cfg, ptr)}
        caps.append(entry)
        ptr = nxt & 0xFC
    return caps


def _probe_size(probe, is_io: bool) -> int:
    if not probe:
        return 0
    low = probe[0] & 0xFFFFFFFF
    mask = low & (0xFFFFFFFC if is_io else 0xFFFFFFF0)
    if mask == 0:
        return 0
    return ((~mask) + 1) & 0xFFFFFFFF


def decode_bars(cfg: bytes, probes: dict):
    """按 SPEC 3.1 解码 BAR0–BAR5，返回 [{index, kind, kind_name, prefetchable, base, size}]。

    判定：bit0 = 1 → IO；否则 bits[2:1]：00 → MEM32，10 → MEM64，01/11 保留（按未使用处理）。
    """
    bars = []
    i = 0
    while i < 6:
        raw = _u32(cfg, 0x10 + i * 4)
        if raw == 0:
            i += 1
            continue
        if raw & 0x1:  # IO
            bars.append({
                "index": i, "kind": 1, "kind_name": "IO",
                "prefetchable": 0,
                "base": raw & 0xFFFFFFFC,
                "size": _probe_size(probes.get(i), is_io=True),
            })
            i += 1
            continue
        btype = (raw >> 1) & 0x3
        if btype == 0:  # MEM32
            bars.append({
                "index": i, "kind": 2, "kind_name": "MEM32",
                "prefetchable": (raw >> 3) & 1,
                "base": raw & 0xFFFFFFF0,
                "size": _probe_size(probes.get(i), is_io=False),
            })
            i += 1
        elif btype == 2:  # MEM64
            high = _u32(cfg, 0x10 + (i + 1) * 4) if i + 1 < 6 else 0
            pr = probes.get(i) or []
            if len(pr) >= 2:
                mask64 = (pr[0] & 0xFFFFFFF0) | ((pr[1] & 0xFFFFFFFF) << 32)
                size = ((~mask64) + 1) & 0xFFFFFFFFFFFFFFFF
            elif len(pr) == 1:
                mask32 = pr[0] & 0xFFFFFFF0
                size = ((~mask32) + 1) & 0xFFFFFFFF
            else:
                size = 0
            bars.append({
                "index": i, "kind": 3, "kind_name": "MEM64",
                "prefetchable": (raw >> 3) & 1,
                "base": (raw & 0xFFFFFFF0) | ((high & 0xFFFFFFFF) << 32),
                "size": size,
            })
            i += 2
        else:
            # btype == 1 或 3：保留类型，按未使用处理
            i += 1
    return bars


def _or_dword(wm, byte_off: int, mask: int) -> None:
    idx = byte_off // 4
    if idx < 0 or idx >= 64:
        return
    shift = (byte_off % 4) * 8
    wm[idx] = (wm[idx] | ((mask << shift) & 0xFFFFFFFF)) & 0xFFFFFFFF


def compute_writemask(cfg: bytes, caps, bars):
    """TL-SIM-WM-1 写掩码：返回 64 个 u32（1 = 该位可写）。"""
    wm = [0] * 64
    cfg = bytes(cfg[:256])
    header_type = _u8(cfg, 0x0E) & 0x7F

    if header_type == 0:
        wm[1] = 0xF8080547          # Command / Status (W1C)
        wm[3] = 0x0000FFFF          # Cache Line / Latency Timer
        wm[15] = 0x000000FF         # Interrupt Line
        for bar in bars:
            idx = 4 + bar["index"]
            size = bar["size"]
            if size <= 0 or idx >= 64:
                continue
            mask64 = (~(size - 1)) & 0xFFFFFFFFFFFFFFFF
            if bar["kind"] == 1:      # IO
                wm[idx] = mask64 & 0xFFFFFFFC
            elif bar["kind"] == 2:    # MEM32
                wm[idx] = (mask64 & 0xFFFFFFF0) & 0xFFFFFFFF
            elif bar["kind"] == 3:    # MEM64
                wm[idx] = (mask64 & 0xFFFFFFF0) & 0xFFFFFFFF
                if idx + 1 < 64:
                    wm[idx + 1] = (mask64 >> 32) & 0xFFFFFFFF

    for cap in caps:
        cid = cap["id"]
        off = cap["offset"]
        if cid == 0x01:  # PM
            _or_dword(wm, off + 4, 0x00000003)
        elif cid == 0x05:  # MSI
            ctrl = _u16(cfg, off + 2)
            is64 = bool(ctrl & 0x0080)
            pvm = bool(ctrl & 0x0100)
            _or_dword(wm, off + 4, 0xFFFFFFFC)  # Message Address Low
            if is64:
                _or_dword(wm, off + 8, 0xFFFFFFFF)    # Address High
                _or_dword(wm, off + 12, 0x0000FFFF)   # Message Data
                if pvm:
                    _or_dword(wm, off + 16, 0xFFFFFFFF)  # Mask bits
            else:
                _or_dword(wm, off + 8, 0x0000FFFF)    # Message Data
                if pvm:
                    _or_dword(wm, off + 12, 0xFFFFFFFF)  # Mask bits
        elif cid == 0x11:  # MSI-X
            _or_dword(wm, off, 0xC0000000)
        elif cid == 0x10:  # PCIe
            _or_dword(wm, off + 0x08, 0x0000FFFF)  # Device Control
            _or_dword(wm, off + 0x0A, 0x001F)      # Device Status W1C (bits 0-4)
            _or_dword(wm, off + 0x10, 0x0000FFFF)  # Link Control
            version = _u8(cfg, off + 2) & 0x0F
            if version >= 2:
                _or_dword(wm, off + 0x28, 0x0000FFFF)  # Device Control 2
                _or_dword(wm, off + 0x2A, 0xFFFF)      # Device Status 2 (W1C)
                _or_dword(wm, off + 0x30, 0x0000FFFF)  # Link Control 2
    return wm
