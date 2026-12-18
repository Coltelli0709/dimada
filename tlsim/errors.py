"""TLSim 业务异常。"""


class TlsimError(Exception):
    """所有 TLSim 业务错误的基类。"""


class TlscanFormatError(TlsimError):
    """输入的 .tlscan 不符合 TLScan v1.0 规范。"""


class SimBinError(TlsimError):
    """仿真 .bin 镜像解析或校验失败。"""
