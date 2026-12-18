"""TLSIMBIN v1 仿真固件镜像：打包、解析、校验，以及 .coe / raw 导出。
规范见 SPEC.md 第 5、6 节。
"""

import json
import struct
import zlib

from .errors import SimBinError

SIMBIN_MAGIC = b"TLSIMBIN"
SIMBIN_VERSION = 1
SIMBIN_HEADER_SIZE = 64
SECTION_ENTRY_SIZE = 16

FLAG_EXTC = 1 << 0
FLAG_MASK = 1 << 1
FLAG_BARS = 1 << 2
FLAG_MSIX = 1 << 3
FLAG_IDNT = 1 << 4
FLAG_BOARD = 1 << 5

SECTION_TAGS = ("CFG0", "EXTC", "MASK", "BARS", "MSIX", "IDNT", "BRD0")

_HDR = struct.Struct("<8sHHIIIIIQHHHHBBBB12s")
_SEC = struct.Struct("<4sIII")

_BAR_REC = struct.Struct("<BBBBQQI")
_BOARD_REC = struct.Struct("<8sHHIIIII")


def _align4(n: int) -> int:
    return (n + 3) & ~3


def build_simbin(*, device, cfg, ext=None, mask=None, bars=None,
                 msix_table=None, msix_pba_present=False, ident=None, timestamp=0,
                 board=None) -> bytes:
    """打包 TLSIMBIN v1 仿真固件镜像。

    device: dict，含 vendor_id / device_id / subsystem_vendor_id / subsystem_device_id /
            revision_id / prog_if / subclass / class_code
    cfg:    256 字节常规配置空间
    ext:    3840 字节扩展配置空间（0x100–0xFFF）或 None
    mask:   64 个 u32 写掩码或 None
    bars:   [{index, kind, prefetchable, base, size}] 或空
    msix_table: MSI-X 表字节（16 的倍数）或 None
    ident:  dict，写入 IDNT 节的 JSON 元数据
    board:  板卡档案 dict（如 tlsim.boards.BOARD_CAP75T），写入 BRD0 节；None 不写
    """
    if len(cfg) != 256:
        raise SimBinError("常规配置空间必须为 256 字节")

    sections = []  # (tag bytes4, payload bytes)
    flags = 0

    sections.append((b"CFG0", bytes(cfg)))

    if ext is not None:
        if len(ext) != 0xF00:
            raise SimBinError("扩展配置空间必须为 3840 字节 (0x100–0xFFF)")
        flags |= FLAG_EXTC
        sections.append((b"EXTC", bytes(ext)))

    if mask is not None:
        if len(mask) != 64:
            raise SimBinError("写掩码必须为 64 个 DWORD")
        flags |= FLAG_MASK
        sections.append((b"MASK", struct.pack("<64I", *[int(m) & 0xFFFFFFFF for m in mask])))

    if bars:
        flags |= FLAG_BARS
        blob = b"".join(
            _BAR_REC.pack(
                int(b["index"]) & 0xFF, int(b["kind"]) & 0xFF,
                1 if b.get("prefetchable") else 0, 0,
                int(b["base"]) & 0xFFFFFFFFFFFFFFFF,
                int(b["size"]) & 0xFFFFFFFFFFFFFFFF, 0,
            )
            for b in bars
        )
        sections.append((b"BARS", blob))

    if msix_table is not None:
        if len(msix_table) % 16 != 0:
            raise SimBinError("MSI-X 表长度必须是 16 的倍数")
        count = len(msix_table) // 16
        flags |= FLAG_MSIX
        sections.append((b"MSIX", struct.pack("<HHI", count, 1 if msix_pba_present else 0, 0)
                         + bytes(msix_table)))

    if ident is not None:
        payload = json.dumps(ident, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        flags |= FLAG_IDNT
        sections.append((b"IDNT", struct.pack("<I", len(payload)) + payload))

    if board is not None:
        flags |= FLAG_BOARD
        code = str(board.get("code", "BOARD")).encode("ascii", "replace")[:8].ljust(8, b"\x00")
        rec = _BOARD_REC.pack(
            code,
            int(board.get("num", 0)) & 0xFFFF, 0,
            int(board.get("flash_size", 0)) & 0xFFFFFFFF,
            int(board.get("flash_page", 0)) & 0xFFFFFFFF,
            int(board.get("flash_sector", 0)) & 0xFFFFFFFF,
            int(board.get("flash_offset", 0)) & 0xFFFFFFFF,
            0,
        )
        sections.append((b"BRD0", rec))

    n = len(sections)
    table_off = SIMBIN_HEADER_SIZE
    cursor = table_off + n * SECTION_ENTRY_SIZE
    table = bytearray()
    chunks = []
    for tag, payload in sections:
        cursor = _align4(cursor)
        table += _SEC.pack(tag, cursor, len(payload), zlib.crc32(payload) & 0xFFFFFFFF)
        chunks.append((cursor, payload))
        cursor += len(payload)
    image_size = cursor

    header = _HDR.pack(
        SIMBIN_MAGIC, SIMBIN_VERSION, SIMBIN_HEADER_SIZE, flags, n, image_size, 0, table_off,
        int(timestamp) & 0xFFFFFFFFFFFFFFFF,
        int(device.get("vendor_id", 0)) & 0xFFFF,
        int(device.get("device_id", 0)) & 0xFFFF,
        int(device.get("subsystem_vendor_id", 0)) & 0xFFFF,
        int(device.get("subsystem_device_id", 0)) & 0xFFFF,
        int(device.get("revision_id", 0)) & 0xFF,
        int(device.get("prog_if", 0)) & 0xFF,
        int(device.get("subclass", 0)) & 0xFF,
        int(device.get("class_code", 0)) & 0xFF,
        b"\x00" * 12,
    )

    buf = bytearray(image_size)
    buf[:SIMBIN_HEADER_SIZE] = header
    buf[table_off:table_off + len(table)] = table
    for off, payload in chunks:
        buf[off:off + len(payload)] = payload

    # 整镜像 CRC32：覆盖 [0x1C, image_size)（从 section_table_offset 起到末尾，不含本字段）
    crc = zlib.crc32(bytes(buf[28:])) & 0xFFFFFFFF
    struct.pack_into("<I", buf, 24, crc)
    return bytes(buf)


def parse_simbin(data: bytes) -> dict:
    """解析并校验 TLSIMBIN v1 镜像；失败抛出 SimBinError。"""
    data = bytes(data)
    if len(data) < SIMBIN_HEADER_SIZE:
        raise SimBinError("镜像过短：%d 字节（头部需要 %d 字节）" % (len(data), SIMBIN_HEADER_SIZE))

    (magic, version, header_size, flags, section_count, image_size, crc32, table_off,
     timestamp, vid, did, svid, sdid, rev, pif, sub, cls, _res) = _HDR.unpack_from(data, 0)

    if magic != SIMBIN_MAGIC:
        raise SimBinError("魔数不匹配：不是 TLSIMBIN 镜像")
    if version != SIMBIN_VERSION:
        raise SimBinError("不支持的镜像版本：%d" % version)
    if header_size != SIMBIN_HEADER_SIZE:
        raise SimBinError("header_size 非法：%d" % header_size)
    if image_size != len(data):
        raise SimBinError(
            "文件长度 %d 与头部记录 image_size=%d 不一致（文件可能被截断或拼接）"
            % (len(data), image_size)
        )
    calc = zlib.crc32(data[28:]) & 0xFFFFFFFF
    if calc != crc32:
        raise SimBinError("整镜像 CRC32 校验失败：头部 0x%08x，实际 0x%08x" % (crc32, calc))
    if section_count < 1 or section_count > 64:
        raise SimBinError("节数量非法：%d" % section_count)
    if table_off + section_count * SECTION_ENTRY_SIZE > len(data):
        raise SimBinError("节表越过文件末尾")

    sections = []
    by_tag = {}
    for i in range(section_count):
        tag, off, length, scrc = _SEC.unpack_from(data, table_off + i * SECTION_ENTRY_SIZE)
        tag_s = tag.decode("ascii", "replace").rstrip("\x00")
        if off + length > len(data):
            raise SimBinError("节 %s 越过文件末尾" % tag_s)
        payload = data[off:off + length]
        c2 = zlib.crc32(payload) & 0xFFFFFFFF
        if c2 != scrc:
            raise SimBinError("节 %s CRC32 校验失败：表中 0x%08x，实际 0x%08x" % (tag_s, scrc, c2))
        sections.append({"tag": tag_s, "offset": off, "size": length, "crc32": scrc})
        by_tag[tag_s] = payload

    return {
        "version": version,
        "flags": flags,
        "section_count": section_count,
        "image_size": image_size,
        "crc32": crc32,
        "timestamp": timestamp,
        "device": {
            "vendor_id": vid, "device_id": did,
            "subsystem_vendor_id": svid, "subsystem_device_id": sdid,
            "revision_id": rev, "prog_if": pif, "subclass": sub, "class_code": cls,
        },
        "sections": sections,
        "payloads": by_tag,
    }


def verify_simbin(data: bytes) -> dict:
    """在 parse_simbin 基础上做语义级校验（节长度、标志一致性、身份一致性）。"""
    info = parse_simbin(data)
    p = info["payloads"]
    checks = []

    cfg = p.get("CFG0")
    if cfg is None:
        raise SimBinError("缺少 CFG0 节")
    if len(cfg) != 256:
        raise SimBinError("CFG0 节长度应为 256，实际 %d" % len(cfg))
    checks.append("CFG0 节 256 字节（0x00–0xFF 常规配置空间）")

    vid, did = struct.unpack_from("<HH", cfg, 0)
    dev = info["device"]
    if (vid, did) != (dev["vendor_id"], dev["device_id"]):
        raise SimBinError("头部 vendor/device ID 与 CFG0 配置空间不一致")
    checks.append("头部身份与配置空间一致（%04x:%04x）" % (vid, did))

    flags = info["flags"]
    for flag, tag in ((FLAG_EXTC, "EXTC"), (FLAG_MASK, "MASK"), (FLAG_BARS, "BARS"),
                      (FLAG_MSIX, "MSIX"), (FLAG_IDNT, "IDNT"), (FLAG_BOARD, "BRD0")):
        if bool(flags & flag) != (tag in p):
            raise SimBinError("%s 标志与节的存在性不一致" % tag)

    if "EXTC" in p and len(p["EXTC"]) != 0xF00:
        raise SimBinError("EXTC 节长度应为 3840 字节")
    if "MASK" in p and len(p["MASK"]) != 256:
        raise SimBinError("MASK 节长度应为 256 字节")
    if "BARS" in p and len(p["BARS"]) % 24 != 0:
        raise SimBinError("BARS 节长度应为 24 的倍数")
    if "BRD0" in p and len(p["BRD0"]) != 32:
        raise SimBinError("BRD0 节长度应为 32 字节")
    if "MSIX" in p:
        blob = p["MSIX"]
        if len(blob) < 8 or (len(blob) - 8) % 16 != 0:
            raise SimBinError("MSIX 节长度非法")
        count = struct.unpack_from("<H", blob, 0)[0]
        if 8 + count * 16 > len(blob):
            raise SimBinError("MSIX 节向量数与长度不一致")
    if "IDNT" in p:
        try:
            json.loads(p["IDNT"][4:].decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise SimBinError("IDNT 节不是合法 JSON")
    checks.append("各节与标志位一致")

    info["checks"] = checks
    return info


def to_coe(cfg: bytes) -> str:
    """把 256 字节配置空间导出为 Vivado .coe 文本。"""
    if len(cfg) != 256:
        raise SimBinError("coe 导出需要 256 字节配置空间")
    dwords = struct.unpack("<64I", bytes(cfg))
    lines = ["memory_initialization_radix=16;", "memory_initialization_vector="]
    for i, w in enumerate(dwords):
        suffix = ";" if i == len(dwords) - 1 else ","
        lines.append("%08x%s" % (w, suffix))
    return "\n".join(lines) + "\n"
