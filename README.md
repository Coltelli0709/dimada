# TL仿真工坊 · TLSim Workbench

类 Vivado 的中文仿真固件工作台：读入 TeleScan 风格的 **`.tlscan`** 配置空间快照，解码 PCIe 设备模型，打包成带 CRC32 的 **仿真 `.bin`**（TLSIMBIN v1）。
后端只依赖 **Python 标准库**；前端是纯静态页面 + **GSAP** 动效（ScrollTrigger / Flip）。

支持直接拖入 **单设备 XML 快照**（`.tlscan` 或 `.xml`）。程序从 `devices/device/config_space/bytes` 或 `device/config_space/bytes` 读取 256 或 4096 字节十六进制数据。若文件包含多个设备，请先单独导出目标设备。XML 不含条目 CRC、BAR 容量探测或 MSI-X 表内容时，不推测这些数据。4096 字节快照的前 256 字节进入 CFG0，其余 3840 字节进入 EXTC。`.coe` 只导出前 256 字节。

内置样本采用项目自定义的 **TLSCAN1** 二进制格式，也可直接导入。输出采用项目自定义的 **TLSIMBIN v1** 仿真格式，完整字段表见 [`SPEC.md`](SPEC.md)。

## 目录结构

```
vivado/
├─ app.py                     # 统一入口：python app.py <子命令>
├─ SPEC.md                    # 格式规范（TLScan v1.0 / TLSIMBIN v1 / 写掩码策略）
├─ README.md
├─ tlsim/                     # Python 后端（仅标准库）
│  ├─ tlscan.py               #   TLScan v1.0 解析 / 切分 / 构建
│  ├─ pci.py                  #   PCIe 配置空间解码 + TL-SIM-WM-1 写掩码
│  ├─ simbin.py               #   TLSIMBIN v1 打包 / 解析 / 校验 / .coe 导出
│  ├─ pipeline.py             #   分析流水线 + JSON 摘要
│  ├─ samples.py              #   3 个内置确定性样本
│  ├─ server.py               #   本地 HTTP 服务（静态前端 + JSON API）
│  └─ cli.py                  #   argparse 子命令
├─ frontend/
│  ├─ index.html              # 中文暗色界面（类 Vivado 工作台）
│  ├─ css/style.css
│  └─ js/app.js               # GSAP 时间线 / ScrollTrigger / Flip 动效 + 交互
└─ tests/test_pipeline.py     # unittest 单元测试
```

## Windows 桌面版

双击 `dist/TL仿真工坊.exe` 即可离线运行（Windows x64）。首次运行会将 Electron、Python 和前端资源解压到 `%LOCALAPPDATA%\TLSim Workbench\runtime` 下的版本目录。每次打开会自动启动本地 Python 服务，端口由系统分配，关闭窗口后服务随之退出。无需单独安装 Python 或 Node.js。

- 顶栏「外观设置」提供三种配色，以及主标题、章节标题、小标题、描述和辅助说明的字体与像素字号。保存后设置保留在当前 Windows 用户的应用数据中。取消或按 Esc 撤销预览，恢复默认后点保存可重置。
- 在「生成镜像」区点击「生成仿真 .bin」或「导出 .coe」，在系统另存为窗口选择目录、修改文件名。取消不会写入文件。同次运行中会记住上次保存的目录。
- 桌面版沿用原有 TLSIMBIN v1 仿真镜像格式。它只适用于该格式的仿真工具，不能作为真实设备固件烧录。

### 本机重新打包

在根目录执行 `python -B desktop/build.py`。脚本使用本机 Anaconda Python 3.13 x64、Pillow、.NET Framework 的 C# 编译器和已有的 Electron、GSAP。可以用 `--electron` 和 `--gsap` 分别指定这两个包的 `dist` 目录。打包产物为 `dist/TL仿真工坊.exe`。

执行 `python -B desktop/build.py --test` 后运行 `.build/test-win-x64/TLSim.exe` 可做离屏测试。测试模拟另存为窗口的选择，实际写入两种导出文件。测试报告和截图保存在 `.build/smoke-*/`，测试入口不随正式版发布。

## 网页版和命令行快速开始

要求：Python 3.8+（无需 pip 安装任何包）。

```bash
# 1) 启动网页工作台（前端 + JSON API）
python app.py serve --open
#    打开 http://127.0.0.1:8760/  （默认自动载入 Realtek 内置样本）

# 2) 命令行：生成内置样本 .tlscan 及对应仿真 .bin
python app.py sample samples_out

# 3) 命令行：.tlscan → 仿真 .bin（默认 --board cap75t；--board none 不写板卡节）
python app.py convert samples_out/Realtek0.tlscan
#    → Realtek0_sim.bin

# 4) 查看解析结果 / 校验镜像 / 查看镜像头
python app.py inspect samples_out/Realtek0.tlscan
python app.py verify  samples_out/Realtek0_sim.bin
python app.py info    samples_out/Realtek0_sim.bin

# 5) 运行单元测试
python -m unittest discover -s tests -v
```

其它导出格式：`python app.py convert x.tlscan --format coe`（Vivado 初始化文件）或 `--format raw`（256 字节配置空间）。

## 离线单文件转换页（无需后端，file:// 可用）

直接双击打开 `frontend/offline.html`（不需要 `python app.py serve`，不依赖任何外部脚本或网络）：

1. 拖入或选择 `.tlscan` / 设备 XML 快照（如 TeleScan 导出的 `1218.tlscan`）；
2. 页面在浏览器内存里完成与后端一致的解析、PCIe 解码、写掩码与 TLSIMBIN v1 打包（CRC32 在本地计算）；
3. 点「下载仿真 .bin」得到 `*_sim.bin`（另有「下载 .coe」）。

生成后页面会重新解析镜像并显示节表与自检结果。输出与 `python app.py convert` 完全一致。

## 开发板适配（MVP：`cap75t`）

生成镜像时可以选择适配的开发板，MVP 先开放 `cap75t`（Captain 75T，Xilinx Artix-7 XC7A75T，PCIe x1）：

- 网页工作台「生成仿真 .bin」区有「适配开发板」下拉框；`frontend/offline.html` 同样提供。
- 选择结果写入镜像的 **`BRD0`** 节（32 字节：板卡代号 `CAP75T`、编号 0x75、Flash 16 MB / 页 256 B / 扇区 4 KB / 烧录偏移 0，见 SPEC.md 5.3）。
- 命令行：`--board cap75t`（默认）；`--board none` 不写板卡节（通用镜像）。
- HTTP API：`/api/boards` 列出板卡；`/api/inspect`、`/api/convert` 接受 `board=cap75t|none`。

### 常见问题：页面提示「解析失败：Failed to fetch」

`Failed to fetch` 是浏览器 `fetch()` 在**网络层**失败的报错——请求没有到达后端，不是 `.tlscan` 校验失败。按顺序排查：

1. **不要直接双击 `frontend/index.html`**（`file://` 协议下 `/api/inspect` 会变成 `file:///api/inspect`，必然失败）。先 `python app.py serve`，再打开 `http://127.0.0.1:8760/`；或者改用上面的 `frontend/offline.html` 离线转换页。
2. 确认 `python app.py serve` 仍在运行（终端没有关掉、没有报错退出），且浏览器地址栏端口与启动输出一致（默认 8760）。
3. 如果 frontend 是由别的静态服务器（如 VS Code Live Server）托管的，`/api/*` 并不在它上面——请改用 `python app.py serve`，或在那个服务器上把 `/api` 反向代理到 `127.0.0.1:8760`。
4. 系统代理 / VPN 可能把 `127.0.0.1` 的请求代理走：试试 `http://localhost:8760/`，或给本地地址加代理例外（`no_proxy=127.0.0.1,localhost`）。

判断依据：顶栏右侧连接状态若显示「后端未连接…」即属上述 1/2/4 类；F12 → Network 里看 `/api/inspect` 是否失败。

## 网页工作台

- **拖拽 / 点选 / 内置样本** 三种入口（上限 8 MB，不上传云端）。
- 解码面板：设备身份卡片（VID / DID / 分类 / 版本 / 中断 / 命令位）、BAR 空间、能力链表（PM / MSI / MSI-X / PCIe）、256 字节配置空间彩色十六进制网格（支持 **字节 ⇄ DWORD** 视图切换）、写掩码网格、校验清单。
- 生成区「适配开发板」下拉框（MVP：cap75t）决定镜像里的 `BRD0` 节。
- 「生成仿真 .bin」：后端 `/api/convert` 返回 base64，浏览器直接下载 `*_sim.bin`；另可导出 `.coe`。
- 前端动效全部使用 GSAP（CDN 引入；离线时功能不受影响，只降级动画）：
  - `gsap.timeline()` 入场序列（带 label 与位置参数）；
  - `ScrollTrigger.batch()` 滚动显现、整页进度条（scrub）、背景光晕视差；
  - `Flip`：载入文件后拖拽卡片折叠过渡；
  - `gsap.utils` 风格的数值计数、`autoAlpha` / `x` / `y` / `scale` 等 transform 属性动画；
  - `prefers-reduced-motion` 时动画时长自动归零。

### HTTP API（`serve` 模式）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/samples` | 内置样本清单 |
| GET | `/api/sample/<key>` | 取内置样本 `.tlscan` 原始字节 |
| POST | `/api/inspect?name=<文件名>` | 请求体为 `.tlscan` 字节，返回解析摘要 JSON |
| POST | `/api/convert?format=simbin\|coe\|raw&name=<文件名>` | 返回 `{ok, filename, size, crc32, sha256, b64, meta}` |

## 内置样本

| key | 文件 | 说明 |
|---|---|---|
| `realtek-rtl8125` | `Realtek0.tlscan` | 64 位 BAR + MSI/MSI-X + 扩展配置空间 (AER / DSN) |
| `intel-i225` | `IntelI225.tlscan` | 32 位 BAR + MSI / MSI-X，PCIe Gen3 x1 |
| `samsung-980` | `Samsung980.tlscan` | 64 位可预取 BAR + MSI/MSI-X，PCIe Gen4 x4 |

## 镜像结构一眼看

```
TLSIMBIN v1
├─ 头部 64B：magic "TLSIMBIN" / 版本 / flags(bit0–4) / 节数 / 总长 / 整镜像 CRC32 / timestamp / 设备身份
├─ 节表 16B×N：tag(4) / offset / length / 载荷 CRC32
└─ 载荷（4 字节对齐）
   CFG0  256B   常规配置空间（必有）
   EXTC  3840B  扩展配置空间 0x100–0xFFF（flags.bit0）
   MASK  256B   64 个 u32 写掩码（flags.bit1）
   BARS  24B×n  BAR 编号 / 类型 / 基址 / 容量（flags.bit2）
   MSIX  8B+16B×n  MSI-X 表（flags.bit3）
   IDNT  4B+JSON  标签 / 来源 / 生成器（flags.bit4）
   BRD0  32B   开发板档案：CAP75T / Flash 16MB·页 256B·扇区 4KB·偏移 0（flags.bit5）
```

详见 [`SPEC.md`](SPEC.md)。
#   d i m a d a  
 