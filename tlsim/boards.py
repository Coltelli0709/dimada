"""开发板档案（MVP：cap75t）。

生成仿真镜像时可选择适配开发板；板卡信息写入 TLSIMBIN v1 的 BRD0 节
（见 SPEC.md 第 5.3 节），烧录工具可按板卡参数（Flash 布局 / 烧录偏移）使用。
"""

from .errors import TlsimError

BOARD_CAP75T = {
    "key": "cap75t",
    "name": "Captain 75T",
    "code": "CAP75T",          # 写入 BRD0 的 8 字节 ASCII 板卡代号
    "num": 0x0075,             # u16 板卡编号
    "fpga": "Xilinx Artix-7 XC7A75T",
    "package": "FGG484",
    "pcie": "PCIe x1 Gen2",
    "flash_size": 16 * 1024 * 1024,   # 16 MB QSPI Flash
    "flash_page": 256,                # 页大小
    "flash_sector": 4096,             # 扇区大小
    "flash_offset": 0,                # 镜像在 Flash 中的烧录偏移
    "description": "Captain 75T 开发板（Artix-7 XC7A75T，PCIe x1）",
}

BOARDS = [BOARD_CAP75T]
DEFAULT_BOARD = "cap75t"


def board_list():
    """供 API / CLI 展示的板卡清单。"""
    return [
        {
            "key": b["key"], "name": b["name"], "code": b["code"], "fpga": b["fpga"],
            "package": b["package"], "pcie": b["pcie"], "flash_size": b["flash_size"],
            "flash_page": b["flash_page"], "flash_sector": b["flash_sector"],
            "flash_offset": b["flash_offset"], "description": b["description"],
        }
        for b in BOARDS
    ]


def get_board(key):
    """按 key 取板卡档案；不存在返回 None。"""
    for b in BOARDS:
        if b["key"] == key:
            return b
    return None


def resolve_board(board):
    """把 key / dict / None 归一化为板卡档案 dict；未知 key 抛 TlsimError。"""
    if board is None:
        return None
    if isinstance(board, dict):
        return board
    if board in ("", "none"):
        return None
    bd = get_board(board)
    if bd is None:
        raise TlsimError("未知的开发板：%s（MVP 可用：%s，或 none）" % (
            board, "、".join(b["key"] for b in BOARDS)))
    return bd
