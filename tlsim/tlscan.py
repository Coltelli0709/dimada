"""设备快照 XML 导入及 TLScan v1.0 二进制解析与构建。

TLScan 是 TeleScan 风格的 PCIe 设备配置空间快照：
    文件头(64B) + 条目表(20B x N) + 载荷区
完整规范见仓库根目录 SPEC.md 第 2 节。
"""

import struct
import zlib
from xml.etree import ElementTree
from dataclasses import dataclass, field
from typing import List, Optional

from .errors import TlscanFormatError

TLSCAN_MAGIC = b"TLSCAN1\x00"
TLSCAN_VERSION = 0x0100
TLSCAN_HEADER_SIZE = 64
TLSCAN_ENTRY_SIZE = 20
TLSCAN_MAX_ENTRIES = 4096
CFG_SPACE_MAX = 0x1000  # 4 KB 配置空间

SPACE_CONFIG = 0
SPACE_BAR = 1
SPACE_BAR_PROBE = 2
SPACE_MSIX = 3
SPACE_ROM = 4
SPACE_VENDOR = 5

SPACE_NAMES = {
    SPACE_CONFIG: "配置空间",
    SPACE_BAR: "BAR 镜像",
    SPACE_BAR_PROBE: "BAR 容量探测",
    SPACE_MSIX: "MSI-X 表",
    SPACE_ROM: "扩展 ROM",
    SPACE_VENDOR: "厂商自定义",
}

_HEADER_STRUCT = struct.Struct("<8sHHHHIQI32s")
_ENTRY_STRUCT = struct.Struct("<BBBBIIII")


@dataclass
class TlscanEntry:
    segment: int
    space: int
    aux: int
    flags: int
    offset: int
    dword_count: int
    data_offset: int
    crc32: int
    payload: bytes
    crc_ok: Optional[bool] = True

    @property
    def space_name(self) -> str:
        return SPACE_NAMES.get(self.space, "未知 (%d)" % self.space)


@dataclass
class TlscanFile:
    version: int
    flags: int
    captured_at: int
    label: str
    entries: List[TlscanEntry] = field(default_factory=list)
    size: int = 0
    source_format: str = "TLSCAN1"

    @property
    def has_ext_flag(self) -> bool:
        return bool(self.flags & 0x1)


def _parse_xml(data: bytes) -> TlscanFile:
    """将单设备 XML 的配置空间按原字节顺序交给现有解码流程。"""
    try:
        text = data.decode("utf-8-sig").lstrip()
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise TlscanFormatError("设备快照不支持 XML 文档类型或实体声明")
        root = ElementTree.fromstring(text)
    except UnicodeDecodeError as exc:
        raise TlscanFormatError("设备快照 XML 需要使用 UTF-8 编码") from exc
    except ElementTree.ParseError as exc:
        line, column = exc.position
        raise TlscanFormatError("XML 结构错误，请检查第 %d 行、第 %d 列" % (line, column + 1)) from exc

    devices = []
    if root.tag == "device":
        devices = [root]
    elif root.tag == "devices":
        devices = root.findall("device")
    if not devices:
        raise TlscanFormatError("XML 中未找到设备，请选择包含 <device> 的配置空间快照")
    if len(devices) > 1:
        raise TlscanFormatError("XML 中有 %d 个设备，请单独导出一个设备后再导入" % len(devices))
    nodes = devices[0].findall("config_space/bytes")
    if len(nodes) != 1 or len(nodes[0]) or not (nodes[0].text or "").strip():
        raise TlscanFormatError("设备 XML 需要一段非空的 config_space/bytes 十六进制数据")
    try:
        payload = bytes.fromhex(nodes[0].text)
    except ValueError as exc:
        raise TlscanFormatError("config_space/bytes 数据无效，每个字节应为两位十六进制数") from exc
    if len(payload) not in (256, CFG_SPACE_MAX):
        raise TlscanFormatError("XML 配置空间为 %d 字节，请导出完整的 256 或 4096 字节" % len(payload))
    entry = TlscanEntry(segment=0, space=SPACE_CONFIG, aux=0, flags=0, offset=0,
                        dword_count=len(payload) // 4, data_offset=0, crc32=0,
                        payload=payload, crc_ok=None)
    label = "PCIe XML"
    try:
        bus = int(devices[0].get("bus", ""), 16)
        devn = int(devices[0].get("device", ""), 16)
        func = int(devices[0].get("function", ""), 16)
        if 0 <= bus <= 0xFF and 0 <= devn <= 0x1F and 0 <= func <= 7:
            label = "PCIe XML %02x:%02x.%x" % (bus, devn, func)
    except (TypeError, ValueError):
        pass
    return TlscanFile(version=0, flags=int(len(payload) > 256), captured_at=0,
                      label=label, entries=[entry], size=len(data), source_format="XML")


def parse_tlscan(data) -> TlscanFile:
    """按文件内容识别 XML 或 TLScan v1.0 二进制。"""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TlscanFormatError("输入必须为字节流")
    data = bytes(data)
    if data.startswith(b"\xef\xbb\xbf") or data.lstrip().startswith(b"<"):
        return _parse_xml(data)
    if len(data) < TLSCAN_HEADER_SIZE:
        raise TlscanFormatError(
            "文件过短：%d 字节，TLScan 文件头需要 %d 字节" % (len(data), TLSCAN_HEADER_SIZE)
        )
    (magic, version, header_size, entry_size, entry_count, flags,
     captured_at, _reserved, label_raw) = _HEADER_STRUCT.unpack_from(data, 0)

    if magic != TLSCAN_MAGIC:
        raise TlscanFormatError("无法识别文件格式，请选择设备快照 XML 或 TLSCAN1 二进制文件")
    if ((version >> 8) & 0xFF) != 1:
        raise TlscanFormatError("不支持的 TLScan 版本 0x%04x（仅支持 1.x）" % version)
    if header_size < TLSCAN_HEADER_SIZE:
        raise TlscanFormatError("header_size 非法：%d（应 >= %d）" % (header_size, TLSCAN_HEADER_SIZE))
    if entry_size < TLSCAN_ENTRY_SIZE:
        raise TlscanFormatError("entry_size 非法：%d（应 >= %d）" % (entry_size, TLSCAN_ENTRY_SIZE))
    if entry_count < 1 or entry_count > TLSCAN_MAX_ENTRIES:
        raise TlscanFormatError(
            "entry_count 非法：%d（应在 1..%d）" % (entry_count, TLSCAN_MAX_ENTRIES)
        )
    table_end = header_size + entry_size * entry_count
    if table_end > len(data):
        raise TlscanFormatError("条目表越过文件末尾：文件被截断")

    entries: List[TlscanEntry] = []
    for i in range(entry_count):
        base = header_size + i * entry_size
        seg, space, aux, eflags, offset, dwords, data_off, crc = _ENTRY_STRUCT.unpack_from(data, base)
        if space not in SPACE_NAMES:
            raise TlscanFormatError("条目 #%d 的 space 类型非法：%d" % (i, space))
        if dwords == 0:
            raise TlscanFormatError("条目 #%d 的 dword_count 为 0" % i)
        payload_len = dwords * 4
        if data_off + payload_len > len(data):
            raise TlscanFormatError(
                "条目 #%d 载荷越界：data_offset=0x%x 长度=%d，文件长=%d"
                % (i, data_off, payload_len, len(data))
            )
        payload = data[data_off:data_off + payload_len]
        calc = zlib.crc32(payload) & 0xFFFFFFFF
        if crc != 0 and crc != calc:
            raise TlscanFormatError(
                "条目 #%d CRC32 校验失败：文件内 0x%08x，实际 0x%08x（space=%s，offset=0x%x）"
                % (i, crc, calc, SPACE_NAMES[space], offset)
            )
        entries.append(TlscanEntry(seg, space, aux, eflags, offset, dwords, data_off, crc,
                                   payload, crc_ok=(crc == 0 or crc == calc)))

    label = label_raw.split(b"\x00", 1)[0].decode("utf-8", "replace").strip()
    return TlscanFile(version=version, flags=flags, captured_at=captured_at, label=label,
                      entries=entries, size=len(data))


def split_tlscan(tf: TlscanFile) -> dict:
    """把条目表切分为配置空间 / 扩展配置空间 / BAR 探测 / MSI-X 表等部件。"""
    cfg = bytearray(256)
    cfg_seen = bytearray(64)
    ext_needed = bool(tf.flags & 0x1)
    ext = bytearray(CFG_SPACE_MAX - 0x100)  # 3840 字节
    ext_seen = bytearray(len(ext) // 4)  # 每个 DWORD 对应一个标记

    bar_probes = {}
    bar_images = {}
    msix_table: Optional[bytes] = None
    msix_pba: Optional[bytes] = None
    rom: Optional[bytes] = None
    vendor = []

    for idx, e in enumerate(tf.entries):
        if e.space == SPACE_CONFIG:
            for k in range(e.dword_count):
                off = e.offset + k * 4
                if off >= CFG_SPACE_MAX:
                    raise TlscanFormatError("条目 #%d 的配置空间偏移越界：0x%x" % (idx, off))
                word = e.payload[k * 4:k * 4 + 4]
                if off < 0x100:
                    cfg[off:off + 4] = word
                    cfg_seen[off // 4] = 1
                else:
                    ext_needed = True
                    ext[off - 0x100:off - 0x100 + 4] = word
                    ext_seen[(off - 0x100) // 4] = 1
        elif e.space == SPACE_BAR_PROBE:
            if e.aux > 5:
                raise TlscanFormatError("条目 #%d 的 BAR 探测 aux 非法：%d" % (idx, e.aux))
            bar_probes[e.aux] = list(struct.unpack("<%dI" % e.dword_count, e.payload))
        elif e.space == SPACE_MSIX:
            if e.aux == 0:
                msix_table = e.payload
            elif e.aux == 1:
                msix_pba = e.payload
            else:
                raise TlscanFormatError(
                    "条目 #%d 的 MSI-X aux 非法：%d（0=表 / 1=PBA）" % (idx, e.aux)
                )
        elif e.space == SPACE_BAR:
            bar_images[e.aux] = e.payload
        elif e.space == SPACE_ROM:
            rom = e.payload
        elif e.space == SPACE_VENDOR:
            vendor.append(e.payload)

    if 0 in cfg_seen:
        raise TlscanFormatError(
            "缺少完整的 0x00–0xFF 常规配置空间（需要覆盖 offset=0 起 64 个 DWORD 的配置空间条目）"
        )

    return {
        "cfg": bytes(cfg),
        "ext": bytes(ext) if ext_needed else None,
        "ext_complete": (0 not in ext_seen) if ext_needed else True,
        "bar_probes": bar_probes,
        "bar_images": bar_images,
        "msix_table": msix_table,
        "msix_pba": msix_pba,
        "rom": rom,
        "vendor": vendor,
    }


def build_tlscan(label: str, entries, captured_at: int = 0, flags: int = 0) -> bytes:
    """按 TLScan v1.0 规范把条目字典列表打包成字节流（用于样本与测试）。

    每个条目: {"space": int, "aux": int, "offset": int, "data": bytes, "seg": int}
    其中 aux/offset/seg 可省略，data 长度必须是 4 的正整数倍。
    """
    n = len(entries)
    if n < 1 or n > TLSCAN_MAX_ENTRIES:
        raise ValueError("entry_count 必须在 1..%d" % TLSCAN_MAX_ENTRIES)

    header_size = TLSCAN_HEADER_SIZE
    table_end = header_size + TLSCAN_ENTRY_SIZE * n
    cursor = (table_end + 3) & ~3

    rows = []
    chunks = []
    for ent in entries:
        payload = bytes(ent["data"])
        if len(payload) == 0 or len(payload) % 4 != 0:
            raise ValueError("条目载荷长度必须是正数且为 4 的倍数")
        cursor = (cursor + 3) & ~3
        rows.append((
            int(ent.get("seg", 0)) & 0xFF,
            int(ent.get("space", 0)) & 0xFF,
            int(ent.get("aux", 0)) & 0xFF,
            int(ent.get("flags", 0)) & 0xFF,
            int(ent.get("offset", 0)) & 0xFFFFFFFF,
            len(payload) // 4,
            cursor,
            zlib.crc32(payload) & 0xFFFFFFFF,
        ))
        chunks.append((cursor, payload))
        cursor += len(payload)

    total = cursor
    buf = bytearray(total)
    label_raw = label.encode("utf-8")[:32]
    label_raw = label_raw + b"\x00" * (32 - len(label_raw))
    _HEADER_STRUCT.pack_into(buf, 0, TLSCAN_MAGIC, TLSCAN_VERSION, header_size,
                             TLSCAN_ENTRY_SIZE, n, flags & 0xFFFFFFFF, captured_at & 0xFFFFFFFFFFFFFFFF,
                             0, label_raw)
    for i, row in enumerate(rows):
        _ENTRY_STRUCT.pack_into(buf, header_size + i * TLSCAN_ENTRY_SIZE, *row)
    for off, payload in chunks:
        buf[off:off + len(payload)] = payload
    return bytes(buf)
