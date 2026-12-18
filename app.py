#!/usr/bin/env python3
"""TL仿真工坊 (TLSim Workbench) 命令行入口。

用法示例:
    python app.py serve                      # 启动网页工作台 http://127.0.0.1:8760/
    python app.py convert Realtek0.tlscan    # 生成 Realtek0_sim.bin
    python app.py inspect Realtek0.tlscan    # 查看解析结果
    python app.py verify  Realtek0_sim.bin   # 校验仿真镜像
    python app.py sample  samples_out        # 生成内置样本
"""

import sys

from tlsim.cli import main

if __name__ == "__main__":
    sys.exit(main())
