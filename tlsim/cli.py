"""tlsim 命令行：convert / inspect / verify / info / sample / serve。"""

import argparse
import json
import os
import sys
import zlib

from . import __version__
from .boards import BOARDS, DEFAULT_BOARD
from .errors import TlsimError
from .pipeline import analyze, convert_bytes, summary
from .samples import get_sample, sample_list
from .simbin import parse_simbin, verify_simbin

_BOARD_CHOICES = tuple([b["key"] for b in BOARDS] + ["none"])
_BOARD_HELP = "适配开发板：%s（默认 %s）；none = 不写板卡信息（BRD0 节）" % (
    "、".join(b["key"] for b in BOARDS), DEFAULT_BOARD)


# --------------------------------------------------------------------------- 工具

def _read_file(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as exc:
        raise TlsimError("无法读取文件 %s：%s" % (path, exc))


def _write_file(path, data):
    try:
        with open(path, "wb") as f:
            f.write(data)
    except OSError as exc:
        raise TlsimError("无法写入文件 %s：%s" % (path, exc))


# --------------------------------------------------------------------------- 子命令

def _cmd_inspect(args):
    data = _read_file(args.input)
    analysis = analyze(data, source_name=os.path.basename(args.input))
    board_arg = getattr(args, "board", DEFAULT_BOARD)
    board = None if board_arg == "none" else board_arg
    s = summary(analysis, board=board)

    if args.json:
        print(json.dumps(s, ensure_ascii=False, indent=2))
        return 0

    tf = analysis["tf"]
    dev = s["device"]
    print("[文件] %s  %d 字节  CRC32 %s" % (s["source"]["name"], s["source"]["size"], s["source"]["crc32"]))
    print("[标签] %s  |  采集时间 %s  |  flags=0x%04x" % (
        s["tlscan"]["label"] or "(无)", s["tlscan"]["captured_at_text"], tf.flags))
    print("[条目] 共 %d 个" % len(tf.entries))
    for e in s["tlscan"]["entries"]:
        print("   #%-2d %-8s aux=%d offset=%s dwords=%d (%dB) crc=%s" % (
            e["i"], e["space_name"], e["aux"], e["offset"], e["dwords"], e["bytes"], e["crc32"] or "未提供"))
    print("[设备] %s  (%s)  %s  版本 %s" % (
        dev["sysid"], dev["vendor_name"] or "未知厂商", dev["class_text"], dev["revision_id"]))
    print("       头类型 %s  中断引脚 %s  子系统 %s" % (
        dev["header_type_text"], dev["interrupt_pin"], dev["subsystem"]))
    print("[命令] command=%s  status=%s" % (dev["command"], dev["status"]))
    for b in s["bars"]:
        extra = "  可预取" if b["prefetchable"] else ""
        print("[BAR%d] %-5s 基址 %-12s 大小 %-8s%s" % (
            b["index"], b["kind_name"], b["base"], b["size_text"], extra))
    if s["capabilities"]:
        print("[能力] " + ", ".join("%s@%s" % (c["name"], c["offset"]) for c in s["capabilities"]))
    else:
        print("[能力] (无)")
    if s["msi"]:
        m = s["msi"]
        print("[MSI  ] %s 位  地址 %s 数据 %s%s%s" % (
            "64" if m["is_64bit"] else "32", m["addr"], m["data"],
            "  已使能" if m["enabled"] else "  未使能",
            "  每向量屏蔽" if m["per_vector_masking"] else ""))
    if s["msix"]:
        m = s["msix"]
        print("[MSI-X] %d 个向量  表 BIR%d@%s  PBA BIR%d@%s" % (
            m["table_size"], m["table_bir"], m["table_offset"], m["pba_bir"], m["pba_offset"]))
    if s["pcie"]:
        p = s["pcie"]
        print("[PCIe ] 能力版本 %d  最大链路 %s GT/s x%d（当前 %s GT/s x%d） 最大负载 %dB" % (
            p["version"], p["link_speed_gt"], p["max_link_width"],
            p["cur_link_speed_gt"], p["cur_link_width"], p["max_payload_bytes"]))
    nz = sum(1 for w in analysis["writemask"] if w)
    print("[写掩码] 64 个 DWORD（非零 %d 个）" % nz)
    print("[镜像预览] 仿真 .bin %d 字节, CRC32 %s, 节: %s" % (
        s["image_preview"]["size"], s["image_preview"]["crc32"],
        ", ".join(sec["tag"] for sec in s["image_preview"]["sections"])))
    return 0


def _cmd_convert(args):
    data = _read_file(args.input)
    name = os.path.basename(args.input)
    board_arg = getattr(args, "board", DEFAULT_BOARD)
    board = None if (board_arg == "none" or args.format != "simbin") else board_arg
    out_data, out_name, _mime = convert_bytes(data, source_name=name, fmt=args.format,
                                              timestamp=args.timestamp, board=board)
    out_path = args.output or out_name
    _write_file(out_path, out_data)
    out_dir = os.path.dirname(os.path.abspath(out_path))

    if args.json:
        print(json.dumps({
            "ok": True, "input": args.input, "output": out_path, "format": args.format,
            "board": board_arg if args.format == "simbin" else None,
            "size": len(out_data), "crc32": "0x%08x" % (zlib.crc32(out_data) & 0xFFFFFFFF),
        }, ensure_ascii=False))
        return 0

    print("[完成] %s → %s  (%d 字节, CRC32 0x%08x)" % (
        args.input, out_path, len(out_data), zlib.crc32(out_data) & 0xFFFFFFFF))
    if args.format == "simbin":
        info = parse_simbin(out_data)
        print("       镜像 TLSIMBIN v%d，%d 个节: %s" % (
            info["version"], info["section_count"],
            ", ".join("%s(%d)" % (sec["tag"], sec["size"]) for sec in info["sections"])))
        if "BRD0" in info["payloads"]:
            code = info["payloads"]["BRD0"][:8].split(b"\x00", 1)[0].decode("ascii", "replace")
            print("       适配开发板: %s (%s)" % (board_arg, code))
    print("       输出目录: %s" % out_dir)
    return 0


def _cmd_verify(args):
    data = _read_file(args.input)
    report = verify_simbin(data)
    if args.json:
        out = {k: v for k, v in report.items() if k != "payloads"}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    print("[通过] %s 是合法的 TLSIMBIN v%d 仿真镜像" % (args.input, report["version"]))
    print("       大小 %d 字节  CRC32 0x%08x  节数 %d  flags=0x%02x" % (
        report["image_size"], report["crc32"], report["section_count"], report["flags"]))
    for s in report["sections"]:
        print("       - %-4s offset=0x%04x  size=%-5d crc32=0x%08x" % (
            s["tag"], s["offset"], s["size"], s["crc32"]))
    for note in report.get("checks", []):
        print("       [OK] " + note)
    return 0


def _cmd_info(args):
    data = _read_file(args.input)
    info = parse_simbin(data)
    if args.json:
        out = dict(info)
        out.pop("payloads", None)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    dev = info["device"]
    print("[镜像] TLSIMBIN v%d  %d 字节  CRC32 0x%08x  flags=0x%02x" % (
        info["version"], info["image_size"], info["crc32"], info["flags"]))
    print("[设备] %04x:%04x  子系统 %04x:%04x  类 0x%02x%02x%02x  版本 0x%02x" % (
        dev["vendor_id"], dev["device_id"], dev["subsystem_vendor_id"], dev["subsystem_device_id"],
        dev["class_code"], dev["subclass"], dev["prog_if"], dev["revision_id"]))
    print("[时间] %d" % info["timestamp"])
    print("[节]   %d 个" % info["section_count"])
    for s in info["sections"]:
        print("       - %-4s offset=0x%04x  size=%-5d crc32=0x%08x" % (
            s["tag"], s["offset"], s["size"], s["crc32"]))
    return 0


def _cmd_sample(args):
    outdir = args.outdir
    try:
        os.makedirs(outdir, exist_ok=True)
    except OSError as exc:
        raise TlsimError("无法创建目录 %s：%s" % (outdir, exc))
    for meta in sample_list():
        filename, data = get_sample(meta["key"])
        tl_path = os.path.join(outdir, filename)
        _write_file(tl_path, data)
        print("[样本] %s  (%d 字节)" % (tl_path, len(data)))
        image, image_name, _mime = convert_bytes(data, source_name=filename, fmt="simbin",
                                                 board=DEFAULT_BOARD)
        bin_path = os.path.join(outdir, image_name)
        _write_file(bin_path, image)
        print("[镜像] %s  (%d 字节, CRC32 0x%08x)" % (
            bin_path, len(image), zlib.crc32(image) & 0xFFFFFFFF))
    return 0


def _cmd_serve(args):
    from .server import serve
    try:
        serve(host=args.host, port=args.port, open_browser=args.open)
    except OSError as exc:
        raise TlsimError("无法在 %s:%d 启动服务：%s" % (args.host, args.port, exc))
    return 0


# --------------------------------------------------------------------------- 入口

def build_parser():
    p = argparse.ArgumentParser(
        prog="tlsim",
        description="TL仿真工坊：把 .tlscan 配置空间快照转换为仿真 .bin 固件镜像",
    )
    p.add_argument("--version", action="version", version="tlsim %s" % __version__)
    sub = p.add_subparsers(dest="command")

    c = sub.add_parser("convert", help="转换 .tlscan → 仿真 .bin（或 .coe / raw）")
    c.add_argument("input", help="输入 .tlscan 文件")
    c.add_argument("-o", "--output", help="输出文件路径（默认按输入文件名推导）")
    c.add_argument("--format", choices=("simbin", "coe", "raw"), default="simbin",
                   help="输出格式：simbin=仿真 .bin（默认），coe=Vivado 初始化文件，raw=256 字节配置空间")
    c.add_argument("--timestamp", type=int, default=None,
                   help="覆盖镜像时间戳（默认取 .tlscan 的 captured_at）")
    c.add_argument("--board", choices=_BOARD_CHOICES, default=DEFAULT_BOARD, help=_BOARD_HELP)
    c.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    c.set_defaults(func=_cmd_convert)

    i = sub.add_parser("inspect", help="解析并展示 .tlscan 内容")
    i.add_argument("input")
    i.add_argument("--board", choices=_BOARD_CHOICES, default=DEFAULT_BOARD, help=_BOARD_HELP)
    i.add_argument("--json", action="store_true")
    i.set_defaults(func=_cmd_inspect)

    v = sub.add_parser("verify", help="校验仿真 .bin 镜像")
    v.add_argument("input")
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=_cmd_verify)

    n = sub.add_parser("info", help="显示仿真 .bin 头部与设备信息")
    n.add_argument("input")
    n.add_argument("--json", action="store_true")
    n.set_defaults(func=_cmd_info)

    s = sub.add_parser("sample", help="在指定目录生成内置样本 .tlscan 及其仿真 .bin")
    s.add_argument("outdir", nargs="?", default="samples_out")
    s.set_defaults(func=_cmd_sample)

    sv = sub.add_parser("serve", help="启动本地网页工作台（前端 + JSON API）")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8760)
    sv.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    sv.set_defaults(func=_cmd_serve)
    return p


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return args.func(args) or 0
    except TlsimError as exc:
        print("错误: %s" % exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已取消。")
        return 130
