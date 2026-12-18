"""分析流水线：.tlscan → 解码结论 → 仿真 .bin 镜像，以及 JSON 摘要构建。"""

import datetime
import hashlib
import struct
import zlib

from . import __version__
from .boards import resolve_board
from .errors import TlsimError
from .pci import (COMMAND_BITS, HEADER_TYPE_NAMES, INTERRUPT_PIN_NAMES,
                  compute_writemask, decode_bars, decode_config_space)
from .simbin import build_simbin, parse_simbin, to_coe
from .tlscan import parse_tlscan, split_tlscan


def _utc_text(ts: int) -> str:
    try:
        return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except (OverflowError, OSError, ValueError):
        return "时间戳 %d" % ts


def human_size(n: int) -> str:
    if n <= 0:
        return "0 B"
    for unit, size in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= size and n % size == 0:
            return "%d %s" % (n // size, unit)
    if n >= (1 << 20):
        return "%.1f MB" % (n / (1 << 20))
    if n >= (1 << 10):
        return "%.1f KB" % (n / (1 << 10))
    return "%d B" % n


def analyze(data: bytes, source_name: str = "upload.tlscan") -> dict:
    """解析 .tlscan 并完成全部解码（不生成镜像字节）。"""
    tf = parse_tlscan(data)
    parts = split_tlscan(tf)
    dev = decode_config_space(parts["cfg"])
    bars = decode_bars(parts["cfg"], parts["bar_probes"])
    mask = compute_writemask(parts["cfg"], dev["capabilities"], bars)
    return {
        "source": {
            "name": source_name,
            "size": len(data),
            "crc32": zlib.crc32(bytes(data)) & 0xFFFFFFFF,
        },
        "tf": tf,
        "parts": parts,
        "device": dev,
        "bars": bars,
        "writemask": mask,
    }


def build_image(analysis: dict, timestamp=None, board=None) -> bytes:
    """根据分析结果打包 TLSIMBIN v1 仿真固件镜像。

    board: 开发板 key（如 "cap75t"）、板卡档案 dict 或 None（不写 BRD0 节）。
    """
    tf = analysis["tf"]
    parts = analysis["parts"]
    dev = analysis["device"]
    ts = tf.captured_at if timestamp is None else int(timestamp)
    bd = resolve_board(board)

    ident = {
        "label": tf.label,
        "source": analysis["source"]["name"],
        "source_crc32": "0x%08x" % analysis["source"]["crc32"],
        "captured_at": tf.captured_at,
        "generator": "tlsim %s" % __version__,
        "spec": "TLSIMBIN v1",
    }
    bars = [b for b in analysis["bars"] if b["kind"] in (1, 2, 3)]
    return build_simbin(
        device=dev,
        cfg=parts["cfg"],
        ext=parts["ext"],
        mask=analysis["writemask"],
        bars=bars,
        msix_table=parts["msix_table"],
        msix_pba_present=parts["msix_pba"] is not None,
        ident=ident,
        timestamp=ts,
        board=bd,
    )


def _board_json(bd):
    if bd is None:
        return None
    return {
        "key": bd["key"], "name": bd["name"], "code": bd["code"], "num": bd["num"],
        "fpga": bd["fpga"], "package": bd["package"], "pcie": bd["pcie"],
        "flash_size": bd["flash_size"], "flash_page": bd["flash_page"],
        "flash_sector": bd["flash_sector"], "flash_offset": bd["flash_offset"],
        "description": bd.get("description", ""),
    }


def image_meta(image: bytes) -> dict:
    """镜像的元数据摘要（供前端预览与校验）。"""
    info = parse_simbin(image)
    return {
        "size": info["image_size"],
        "crc32": "0x%08x" % info["crc32"],
        "sha256": hashlib.sha256(image).hexdigest(),
        "flags": info["flags"],
        "timestamp": info["timestamp"],
        "sections": [
            {"tag": s["tag"], "offset": s["offset"], "size": s["size"],
             "crc32": "0x%08x" % s["crc32"]}
            for s in info["sections"]
        ],
    }


def _find_cap(caps, cid):
    for c in caps:
        if c["id"] == cid:
            return c
    return None


def summary(analysis: dict, board=None) -> dict:
    """构建前端 / JSON 接口使用的完整摘要。board 同 build_image。"""
    tf = analysis["tf"]
    dev = analysis["device"]
    parts = analysis["parts"]
    bd = resolve_board(board)
    image = build_image(analysis, board=bd)
    meta = image_meta(image)

    msi = _find_cap(dev["capabilities"], 0x05)
    msix = _find_cap(dev["capabilities"], 0x11)
    pcie = _find_cap(dev["capabilities"], 0x10)

    def cap_details(c):
        return {
            "id": "0x%02x" % c["id"], "id_num": c["id"], "name": c["name"],
            "offset": "0x%02x" % c["offset"], "next": "0x%02x" % c["next"],
            "details": c["details"],
        }

    msi_json = None
    if msi is not None:
        d = msi["details"]
        msi_json = {
            "enabled": d["enable"], "is_64bit": d["is_64bit"],
            "per_vector_masking": d["per_vector_masking"],
            "multi_msg_cap": d["multi_msg_cap"],
            "addr": "0x%x" % d["addr"], "data": "0x%04x" % d["data"],
            "offset": "0x%02x" % msi["offset"],
        }

    msix_json = None
    if msix is not None:
        d = msix["details"]
        table = parts.get("msix_table")
        msix_json = {
            "enabled": d["enable"], "mask_all": d["mask_all"],
            "table_size": d["table_size"],
            "table_bir": d["table_bir"], "table_offset": "0x%x" % d["table_offset"],
            "pba_bir": d["pba_bir"], "pba_offset": "0x%x" % d["pba_offset"],
            "table_entries_present": (len(table) // 16) if table else 0,
            "pba_present": parts.get("msix_pba") is not None,
            "offset": "0x%02x" % msix["offset"],
        }

    pcie_json = None
    if pcie is not None:
        d = pcie["details"]
        pcie_json = {
            "version": d["version"], "device_type": d["device_type"],
            "max_payload_bytes": d["max_payload_bytes"],
            "mps_selected_bytes": d["mps_selected_bytes"],
            "link_speed_gt": d["link_speed_gt"], "max_link_width": d["max_link_width"],
            "cur_link_speed_gt": d["cur_link_speed_gt"], "cur_link_width": d["cur_link_width"],
            "devcap": "0x%08x" % d["devcap"], "devctl": "0x%04x" % d["devctl"],
            "linkcap": "0x%08x" % d["linkcap"], "linkctl": "0x%04x" % d["linkctl"],
            "offset": "0x%02x" % pcie["offset"],
        }

    cfg = parts["cfg"]
    dwords = struct.unpack("<64I", cfg)

    is_xml = tf.source_format == "XML"
    if is_xml:
        checks = [
            {"name": "XML 设备快照", "ok": True, "detail": "已读取单个设备的 config_space/bytes"},
            {"name": "十六进制数据", "ok": True,
             "detail": "%d 字节 · XML 未提供条目 CRC32" % len(tf.entries[0].payload)},
        ]
    else:
        checks = [
            {"name": "TLScan 魔数与版本", "ok": True, "detail": "TLSCAN1 v1.0"},
            {"name": "条目 CRC32", "ok": True,
             "detail": "%d 个条目全部通过校验" % len(tf.entries)},
        ]
    checks += [
        {"name": "常规配置空间", "ok": True, "detail": "0x00–0xFF 共 256 字节完整"},
        {"name": "扩展配置空间", "ok": True,
         "detail": ("已包含 0x100–0xFFF" if parts["ext"] is not None else "未包含（不强制）")},
    ]
    if bd is not None:
        checks.append({"name": "适配开发板", "ok": True,
                       "detail": "%s（%s）· %s" % (bd["name"], bd["fpga"], bd.get("pcie", ""))})
    checks.append({"name": "仿真镜像预生成", "ok": True,
                   "detail": "%d 字节 · %d 个节 · CRC32 %s" % (meta["size"], len(meta["sections"]), meta["crc32"])})

    return {
        "ok": True,
        "tool": "tlsim %s" % __version__,
        "source": {
            "name": analysis["source"]["name"],
            "size": analysis["source"]["size"],
            "crc32": "0x%08x" % analysis["source"]["crc32"],
        },
        "board": _board_json(bd),
        "tlscan": {
            "format": tf.source_format,
            "version": None if is_xml else "1.0",
            "label": tf.label,
            "captured_at": tf.captured_at,
            "captured_at_text": "未提供" if is_xml else _utc_text(tf.captured_at),
            "flags": tf.flags,
            "has_ext_cfg": bool(tf.flags & 1),
            "entries": [
                {"i": i, "space": e.space, "space_name": e.space_name, "aux": e.aux,
                 "offset": "0x%03x" % e.offset, "dwords": e.dword_count,
                 "bytes": e.dword_count * 4, "crc32": None if is_xml else "0x%08x" % e.crc32,
                 "crc_ok": e.crc_ok}
                for i, e in enumerate(tf.entries)
            ],
        },
        "device": {
            "sysid": "%04x:%04x" % (dev["vendor_id"], dev["device_id"]),
            "vendor_id": "0x%04x" % dev["vendor_id"],
            "vendor_name": dev["vendor_name"],
            "device_id": "0x%04x" % dev["device_id"],
            "subsystem_vendor_id": "0x%04x" % dev["subsystem_vendor_id"],
            "subsystem_device_id": "0x%04x" % dev["subsystem_device_id"],
            "subsystem": "%04x:%04x" % (dev["subsystem_vendor_id"], dev["subsystem_device_id"]),
            "revision_id": "0x%02x" % dev["revision_id"],
            "prog_if": "0x%02x" % dev["prog_if"],
            "subclass": "0x%02x" % dev["subclass"],
            "class_code": "0x%02x" % dev["class_code"],
            "class_text": dev["class_text"],
            "header_type": "0x%02x" % dev["header_type"],
            "header_type_text": HEADER_TYPE_NAMES.get(dev["header_type"], "未知 (0x%02x)" % dev["header_type"]),
            "interrupt_pin": INTERRUPT_PIN_NAMES.get(dev["interrupt_pin"], str(dev["interrupt_pin"])),
            "interrupt_line": dev["interrupt_line"],
            "command": "0x%04x" % dev["command"],
            "status": "0x%04x" % dev["status"],
            "command_bits": [
                {"bit": b, "name": n, "on": bool(dev["command"] & (1 << b))} for b, n in COMMAND_BITS
            ],
        },
        "bars": [
            {"index": b["index"], "kind": b["kind"], "kind_name": b["kind_name"],
             "prefetchable": bool(b["prefetchable"]),
             "base": "0x%x" % b["base"], "size": b["size"],
             "size_text": "未探测" if is_xml else human_size(b["size"])}
            for b in analysis["bars"]
        ],
        "capabilities": [cap_details(c) for c in dev["capabilities"]],
        "msi": msi_json,
        "msix": msix_json,
        "pcie": pcie_json,
        "config_space": {
            "hex": cfg.hex(),
            "dwords": ["0x%08x" % w for w in dwords],
        },
        "ext_config_present": parts["ext"] is not None,
        "ext_config_complete": parts.get("ext_complete", True),
        "writemask": ["0x%08x" % w for w in analysis["writemask"]],
        "checks": checks,
        "image_preview": meta,
    }


def convert_bytes(data: bytes, source_name: str = "upload.tlscan", fmt: str = "simbin",
                  timestamp=None, board=None):
    """一站式转换，返回 (输出字节, 输出文件名, MIME 类型)。board 同 build_image。"""
    analysis = analyze(data, source_name)
    bd = resolve_board(board)

    stem = source_name.replace("\\", "/").rsplit("/", 1)[-1]
    if stem.lower().endswith((".tlscan", ".xml")):
        stem = stem.rsplit(".", 1)[0]
    if not stem:
        stem = "output"

    if fmt == "simbin":
        image = build_image(analysis, timestamp, board=bd)
        return image, "%s_sim.bin" % stem, "application/octet-stream"
    if fmt == "coe":
        text = to_coe(analysis["parts"]["cfg"])
        return text.encode("utf-8"), "%s.coe" % stem, "text/plain; charset=utf-8"
    if fmt == "raw":
        return analysis["parts"]["cfg"], "%s_cfgspace.bin" % stem, "application/octet-stream"
    raise TlsimError("未知的输出格式：%s" % fmt)
