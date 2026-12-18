# TL仿真工坊 · 格式规范

本文档定义 **TL仿真工坊（TLSim Workbench）** 从零实现的两种文件格式与全部推导规则：

| 角色 | 格式 | 版本 |
|---|---|---|
| 输入 | `.tlscan` 或 `.xml` 单设备配置空间快照 | XML，见下文 |
| 输入 | `.tlscan` 项目自定义二进制样本 | TLScan v1.0 |
| 输出 | 仿真固件镜像 `.bin` | TLSIMBIN v1 |
| 可选导出 | Vivado `.coe` 初始化文件 / 256 字节 raw 配置空间 | 见第 6 节 |

> 说明（按 REA 的「观察 / 推断 / 未知」原则标注）：
> - **观察**：`.tlscan` 在公开资料中是 TeleScan PE 导出的 PCIe 配置空间数据，社区脚本把它转成 256 字节配置空间的 64 个 DWORD 再导出 `.coe`。
> - **推断**：配置空间前 0x100 字节的布局遵循 PCI/PCIe 规范（本规范第 3 节完整实现）。
> - **兼容范围**：下文 TLScan v1.0 指项目自定义的二进制布局。XML 使用单独的导入规则，不要求 TLSCAN1 文件头。

### XML 快照导入

根节点为 `devices`（仅一个 `device` 子节点）或 `device`。从设备节点的 `config_space/bytes` 读取 UTF-8 文本表示的十六进制字节，允许空格和换行。总长度须为 256 或 4096 字节。按出现顺序原样读入，前 256 字节作为 CFG0，剩余部分作为 EXTC。若 `device` 节点带 `bus` / `device` / `function` 属性（十六进制，如 TeleScan 导出的 `bus="0x05" device="0x00" function="0x00"`），标签记为 `PCIe XML BB:DD.F`（例：`PCIe XML 05:00.0`）。无采集时间和 BAR 探测值时，镜像中对应数值以 0 表示未知。未提供的 MSI-X 表不写入镜像。XML 输入没有二进制条目 CRC，输出仍执行镜像格式规定的 CRC32 计算。

所有多字节整数均为 **小端序（little-endian）**。

---

## 1. 总览

```
.tlscan ──► 校验文件头/条目/CRC32 ──► 切分配置空间、BAR 探测、MSI-X 表
        ──► PCIe 解码（身份 / BAR / 能力链表 / MSI / MSI-X / PCIe Cap）
        ──► 计算写掩码 TL-SIM-WM-1
        ──► 打包 TLSIMBIN v1 仿真 .bin
```

---

## 2. TLScan v1.0（输入 `.tlscan`）

文件 = 文件头（64 B） + 条目表（20 B × N） + 载荷区。

### 2.1 文件头（64 字节，偏移 0x00）

| 偏移 | 大小 | 字段 | 类型 | 说明 |
|---|---|---|---|---|
| 0x00 | 8 | magic | char[8] | ASCII `TLSCAN1\0`（`54 4C 53 43 41 4E 31 00`） |
| 0x08 | 2 | version | u16 | `0x0100` 表示 v1.0（仅支持 1.x） |
| 0x0A | 2 | header_size | u16 | 必须 ≥ 64 |
| 0x0C | 2 | entry_size | u16 | 必须 ≥ 20 |
| 0x0E | 2 | entry_count | u16 | 条目数，1..4096 |
| 0x10 | 4 | flags | u32 | bit0 = 包含扩展配置空间（0x100–0xFFF）；其余位保留为 0 |
| 0x14 | 8 | captured_at | u64 | 采集时间（UTC unix 秒） |
| 0x1C | 4 | reserved | u32 | 0 |
| 0x20 | 32 | device_label | char[32] | 设备标签（UTF-8，不足补 0） |

### 2.2 条目（20 字节，从 `header_size` 开始，连续 `entry_count` 个）

| 偏移 | 大小 | 字段 | 类型 | 说明 |
|---|---|---|---|---|
| 0x00 | 1 | segment | u8 | PCI 段组 |
| 0x01 | 1 | space | u8 | 空间类型，见下表 |
| 0x02 | 1 | aux | u8 | 辅助参数：BAR 编号 / MSI-X 子类型 |
| 0x03 | 1 | flags | u8 | 保留 0 |
| 0x04 | 4 | offset | u32 | 空间内字节偏移（配置空间条目：相对 0x000 的偏移） |
| 0x08 | 4 | dword_count | u32 | 载荷 DWORD 数（必须 ≥ 1） |
| 0x0C | 4 | data_offset | u32 | 载荷在文件内的绝对偏移，4 字节对齐 |
| 0x10 | 4 | crc32 | u32 | 载荷 CRC-32（IEEE/zlib）。0 表示「未提供」，跳过校验 |

`space` 取值：

| 值 | 含义 | `aux` | 载荷 |
|---|---|---|---|
| 0 | 配置空间 | 0 | `dword_count` 个小端 DWORD。先覆盖 0x000–0x0FF 得常规配置空间；偏移 ≥ 0x100 的进入扩展配置空间（上限 0xFFF） |
| 1 | BAR 镜像 | BAR 编号 0–5 | BAR 空间内容（保留，不回写镜像） |
| 2 | BAR 容量探测 | 起始 BAR 编号 0–5 | 写全 1 后读回的掩码：32 位/IO BAR 1 个 DWORD；64 位 BAR 2 个 DWORD（低、高） |
| 3 | MSI-X | 0 = 表；1 = PBA | MSI-X 表（16 B/向量）或 PBA |
| 4 | 扩展 ROM | 0 | ROM 内容（保留） |
| 5 | 厂商自定义 | — | 保留 |

### 2.3 校验规则（不满足即拒绝）

1. `magic` 必须为 `TLSCAN1\0`，`version` 主版本必须为 1，`header_size ≥ 64`，`entry_size ≥ 20`，`1 ≤ entry_count ≤ 4096`，条目表不得越过文件末尾。
2. 每个条目：`space` 必须是上表 0–5；`dword_count ≥ 1`；`data_offset + dword_count*4 ≤ 文件长度`；`crc32 != 0` 时必须等于载荷 CRC-32。
3. 配置空间条目：偏移必须落在 0x000–0xFFF；**必须**存在覆盖 0x000–0x0FF 全部 64 个 DWORD 的常规配置空间（可来自多条条目拼接）。
4. `space=2` 的 `aux` 必须 0–5；`space=3` 的 `aux` 必须 0 或 1。
5. 同一字节范围重复出现时**后出现的条目覆盖先出现的**。

### 2.4 配置空间切分结果

解析后得到：

- `cfg`：256 字节常规配置空间（0x000–0x0FF）
- `ext`：3840 字节扩展配置空间（0x100–0xFFF），仅当 `flags.bit0 = 1` 或存在偏移 ≥ 0x100 的条目时存在
- `bar_probes`：{BAR 编号 → 探测 DWORD 列表}
- `msix_table` / `msix_pba`：MSI-X 表 / PBA 原始字节
- `bar_images` / `rom` / `vendor`：保留

---

## 3. PCIe 配置空间解码规则

常规配置空间（type 0 头）：

| 偏移 | 字段 |
|---|---|
| 0x00 | Vendor ID (u16) / Device ID (u16) |
| 0x04 | Command (u16) / Status (u16) |
| 0x08 | Revision ID (u8) / Prog IF (u8) / Subclass (u8) / Class Code (u8) |
| 0x0C | Cache Line / Latency Timer / Header Type (u8) / BIST |
| 0x10–0x27 | BAR0–BAR5（每项 u32） |
| 0x2C | Subsystem Vendor ID (u16) / Subsystem Device ID (u16) |
| 0x34 | Capabilities Pointer (u8，低 2 位清零后使用；有效范围 0x40–0xFC) |
| 0x3C | Interrupt Line (u8) / Interrupt Pin (u8) |

### 3.1 BAR 解码

对 `i = 0..5` 读取 BAR 原始 DWORD（全 0 视为未使用）：

- `raw & 1 == 1` → **IO**：基址 = `raw & 0xFFFFFFFC`
- 否则看 `(raw >> 1) & 3`：
  - `0` → **MEM32**：基址 = `raw & 0xFFFFFFF0`
  - `2` → **MEM64**：基址 = `(raw & 0xFFFFFFF0) | (BAR[i+1] << 32)`，并跳过 `i+1`
  - `1` / `3` → 保留（按未使用处理）
- 预取位 = `(raw >> 3) & 1`（IO 不适用）
- 容量：取自 `space=2` 探测条目：
  - IO：`mask = probe & 0xFFFFFFFC`，`size = (~mask + 1) mod 2^32`
  - MEM32：`mask = probe & 0xFFFFFFF0`，`size = (~mask + 1) mod 2^32`
  - MEM64：`mask64 = (probe_lo & 0xFFFFFFF0) | (probe_hi << 32)`，`size = (~mask64 + 1) mod 2^64`
  - 没有探测条目 → `size = 0`（未知，写掩码按只读处理）

### 3.2 能力链表遍历

从 `Capabilities Pointer & 0xFC` 开始：`id = cfg[p]`，`next = cfg[p+1] & 0xFC`，`p = next`，直到 `p == 0`；记录已访问偏移防环，最多 48 个节点，要求 `0x40 ≤ p < 0x100` 且 `p + 2 ≤ 256`。常见 `id`：`0x01` PM、`0x05` MSI、`0x10` PCI Express、`0x11` MSI-X。

- **PM (0x01)**：PMCSR = u16 @ `cap+4`
- **MSI (0x05)**：Message Control = u16 @ `cap+2`（bit0 使能、bit3:1 多消息数、bit7 64 位、bit8 每向量屏蔽）；地址 = u32 @ `cap+4`（64 位时 | u32 @ `cap+8` << 32）；数据 = u16 @ `cap+12`（64 位）或 `cap+8`（32 位）
- **MSI-X (0x11)**：Message Control = u16 @ `cap+2`（bit10:0 表大小-1、bit14 全屏蔽、bit15 使能）；表 = u32 @ `cap+4`（bit2:0 BIR，bit31:3 偏移）；PBA = u32 @ `cap+8`
- **PCIe (0x10)**：PCIe Cap = u16 @ `cap+2`（bit3:0 版本、bit7:4 设备类型）；DevCap u32 @ `cap+4`；DevCtl u16 @ `cap+8`；DevSta u16 @ `cap+0x0A`；LinkCap u32 @ `cap+0x0C`；LinkCtl u16 @ `cap+0x10`；LinkSta u16 @ `cap+0x12`
  - 最大负载 `MPS = 128 << (DevCap & 7)` 字节；已选负载 `128 << ((DevCtl>>5) & 7)`
  - 最大/当前链路速率编码：1→2.5、2→5.0、3→8.0、4→16.0、5→32.0、6→64.0 GT/s
  - 最大/当前链路宽度：LinkCap/LinkSta 的 bit9:4

---

## 4. 写掩码策略 TL-SIM-WM-1

输出 64 个 u32 掩码 `wm[0..63]`，`wm[i]` 的某位为 1 表示该 DWORD 的该位允许被外部写入；初始全 0（只读）。

**Type-0 头固定项**

| 字段 | 偏移 | 掩码 |
|---|---|---|
| Command/Status | 0x04 | `0xF8080547`（Command 可写位 0,1,2,6,8,10 = 0x547；Status 的 W1C 位 27–31 = 0xF8000000 与 bit19 = 0x00080000） |
| Cache Line / Latency Timer | 0x0C | `0x0000FFFF` |
| Interrupt Line | 0x3C | `0x000000FF` |

**BAR 掩码**（由 `size` 推导，`mask64 = ~(size-1)` 取 64 位）：

| kind | 对应 DWORD 掩码 |
|---|---|
| IO | `mask64 & 0xFFFFFFFC` |
| MEM32 | `mask64 & 0xFFFFFFF0` |
| MEM64 低 DWORD | `(mask64 & 0xFFFFFFF0) & 0xFFFFFFFF` |
| MEM64 高 DWORD | `(mask64 >> 32) & 0xFFFFFFFF` |

`size = 0`（无探测数据）时该 BAR 掩码保持 0。

**能力结构掩码**（按字节偏移 OR 进对应 DWORD）

| 能力 | 偏移（相对 cap） | 掩码 | 含义 |
|---|---|---|---|
| PM | +4 | `0x00000003` | PMCSR 电源状态字节 bit1:0 |
| MSI | +4 | `0xFFFFFFFC` | Message Address Low |
| MSI | +8 | 64 位：`0xFFFFFFFF`；32 位：`0x0000FFFF` | Address High（64 位时）/ Message Data（32 位时） |
| MSI | +12 | 64 位：`0x0000FFFF`；32 位且每向量屏蔽：`0xFFFFFFFF` | Message Data（64 位时）/ 屏蔽位（32 位时） |
| MSI | +16 | 64 位且每向量屏蔽：`0xFFFFFFFF` | 屏蔽位（64 位时） |
| MSI-X | +0 | `0xC0000000` | Message Control 的 bit14 全屏蔽、bit15 使能 |
| PCIe | +0x08 | `0x0000FFFF` | Device Control 低 16 位 |
| PCIe | +0x0A | `0x001F`（等效 `0x001F0000`） | Device Status 的 W1C 位 0–4 |
| PCIe | +0x10 | `0x0000FFFF` | Link Control 低 16 位 |
| PCIe（版本 ≥ 2） | +0x28 | `0x0000FFFF` | Device Control 2 低 16 位 |
| PCIe（版本 ≥ 2） | +0x2A | `0xFFFF`（等效 `0xFFFF0000`） | Device Status 2（按 W1C 处理） |
| PCIe（版本 ≥ 2） | +0x30 | `0x0000FFFF` | Link Control 2 低 16 位 |

其余字节保持 0（只读）。掩码越界（DWORD 序号 ≥ 64）自动忽略。

---

## 5. TLSIMBIN v1（输出「仿真 .bin」）

### 5.1 文件头（64 字节）

| 偏移 | 大小 | 字段 | 类型 | 说明 |
|---|---|---|---|---|
| 0x00 | 8 | magic | char[8] | ASCII `TLSIMBIN` |
| 0x08 | 2 | version | u16 | 1 |
| 0x0A | 2 | header_size | u16 | 64 |
| 0x0C | 4 | flags | u32 | bit0 EXTC、bit1 MASK、bit2 BARS、bit3 MSIX、bit4 IDNT、bit5 BOARD（BRD0，适配开发板）（bit6+ 保留） |
| 0x10 | 4 | section_count | u32 | 节数 |
| 0x14 | 4 | image_size | u32 | 整个镜像字节数（必须等于文件长度） |
| 0x18 | 4 | crc32 | u32 | 整镜像 CRC-32，覆盖 `[0x1C, image_size)` 的全部字节（不含本字段） |
| 0x1C | 4 | section_table_offset | u32 | 节表起点，固定 64 |
| 0x20 | 8 | timestamp | u64 | 镜像时间戳（UTC unix 秒）。默认取 `.tlscan` 的 `captured_at`，可用 `--timestamp` 覆盖 |
| 0x28 | 2 | vendor_id | u16 | |
| 0x2A | 2 | device_id | u16 | |
| 0x2C | 2 | subsys_vendor_id | u16 | |
| 0x2E | 2 | subsys_device_id | u16 | |
| 0x30 | 1 | revision_id | u8 | |
| 0x31 | 1 | prog_if | u8 | |
| 0x32 | 1 | subclass | u8 | |
| 0x33 | 1 | class_code | u8 | |
| 0x34 | 12 | reserved | — | 全 0 |

### 5.2 节表（16 字节 × section_count，紧跟头部 @0x40）

| 偏移 | 大小 | 字段 | 类型 |
|---|---|---|---|
| 0x00 | 4 | tag | char[4] ASCII |
| 0x04 | 4 | offset | u32 绝对文件偏移（4 字节对齐） |
| 0x08 | 4 | length | u32 载荷字节数 |
| 0x0C | 4 | crc32 | u32 载荷 CRC-32（zlib） |

载荷区紧跟节表之后，各节载荷 4 字节对齐，节间空位补 `0x00`。

### 5.3 节定义

**`CFG0`**（必有，256 字节）：常规配置空间原样字节（0x000–0x0FF）。

**`EXTC`**（flags.bit0，3840 字节）：扩展配置空间 0x100–0xFFF 原样字节。

**`MASK`**（flags.bit1，256 字节）：64 个小端 u32 写掩码（第 4 节结果）。

**`BARS`**（flags.bit2，n × 24 字节，n = 已使用 BAR 数）：

| 偏移 | 大小 | 字段 | 类型 |
|---|---|---|---|
| 0 | 1 | index | u8，BAR 编号 0–5 |
| 1 | 1 | kind | u8：1 = IO，2 = MEM32，3 = MEM64 |
| 2 | 1 | prefetchable | u8，0/1 |
| 3 | 1 | reserved | u8 = 0 |
| 4 | 8 | base | u64，基址 |
| 12 | 8 | size | u64，容量字节数 |
| 20 | 4 | reserved | u32 = 0 |

**`MSIX`**（flags.bit3，8 + count×16 字节；存在 `space=3, aux=0` 的 TLScan 条目时生成）：

| 偏移 | 大小 | 字段 |
|---|---|---|
| 0 | 2 | entry_count（u16）= 表载荷长度 / 16 |
| 2 | 2 | pba_present（u16）= TLScan 中是否存在 PBA 条目 |
| 4 | 4 | reserved = 0 |
| 8 | count×16 | MSI-X 表原始字节：每向量 `addr_lo u32, addr_hi u32, data u32, vector_ctrl u32` |

**`IDNT`**（flags.bit4，4 + L 字节）：`json_len u32` + UTF-8 JSON：

```json
{"label":"...", "source":"Realtek0.tlscan", "source_crc32":"0x........", "captured_at":0, "generator":"tlsim 1.0.0", "spec":"TLSIMBIN v1"}
```

**`BRD0`**（flags.bit5，32 字节；指定适配开发板时生成）：板卡档案记录，烧录工具按此匹配开发板与 Flash 布局。

| 偏移 | 大小 | 字段 | 类型 | 说明 |
|---|---|---|---|---|
| 0 | 8 | board_code | char[8] | ASCII 板卡代号，不足补 0（cap75t → `CAP75T`） |
| 8 | 2 | board_num | u16 | 板卡编号（cap75t → `0x0075`） |
| 10 | 2 | reserved | u16 | 0 |
| 12 | 4 | flash_size | u32 | Flash 容量字节数（cap75t → `0x01000000` = 16 MB） |
| 16 | 4 | flash_page | u32 | Flash 页大小（cap75t → 256） |
| 20 | 4 | flash_sector | u32 | Flash 扇区大小（cap75t → 4096） |
| 24 | 4 | flash_offset | u32 | 镜像在 Flash 中的烧录偏移（cap75t → 0） |
| 28 | 4 | reserved | u32 | 0 |

**开发板档案（MVP：`cap75t`）**

| key | 名称 | 板卡代号 | FPGA | 封装 | 链路 | Flash |
|---|---|---|---|---|---|---|
| `cap75t` | Captain 75T | `CAP75T` | Xilinx Artix-7 XC7A75T | FGG484 | PCIe x1 Gen2 | 16 MB · 页 256 B · 扇区 4 KB |

默认 `--board cap75t`；`--board none`（或 API `board=none`）不写 `BRD0` 节（通用镜像）。

### 5.4 校验规则（`tlsim verify`）

1. magic / version / header_size / image_size 与文件长度一致。
2. 整镜像 CRC-32 与头部一致。
3. 节表不越界；每节 `offset+length ≤ image_size` 且载荷 CRC-32 与节表一致。
4. `CFG0` 存在且 256 字节；头部 vendor/device 与 `CFG0` 前 4 字节一致。
5. `flags` 与节的存在性一致：EXTC↔EXTC、MASK↔MASK、BARS↔BARS、MSIX↔MSIX、IDNT↔IDNT、BRD0↔BRD0。
6. `EXTC` 长度 3840；`MASK` 长度 256；`BARS` 长度为 24 的倍数；`MSIX` 长度 ≥ 8 且 (长度-8) 为 16 的倍数、向量数与长度一致；`IDNT` 是合法 JSON；`BRD0` 长度 32。

---

## 6. 可选导出

- **`.coe`**（Vivado `memory_initialization_*.coe`）：256 字节配置空间 → 64 个 DWORD（小端），每行一个小写 8 位十六进制，`,` 分隔，最后一个以 `;` 结尾：

  ```
  memory_initialization_radix=16;
  memory_initialization_vector=
  812510ec,
  ...
  00000000;
  ```

- **raw**：直接输出 256 字节常规配置空间。

---

## 7. 命令行与接口速查

```
python app.py convert <in.tlscan> [-o out.bin] [--format simbin|coe|raw] [--board cap75t|none] [--timestamp N] [--json]
python app.py inspect <in.tlscan> [--board cap75t|none] [--json]
python app.py verify  <file.bin>  [--json]
python app.py info    <file.bin>  [--json]
python app.py sample  <outdir>
python app.py serve   [--host 127.0.0.1] [--port 8760] [--open]
```

HTTP API（`serve` 模式）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/boards` | 开发板清单与默认板卡（MVP：cap75t） |
| GET | `/api/samples` | 内置样本清单 |
| GET | `/api/sample/<key>` | 取内置样本 `.tlscan` 原始字节 |
| POST | `/api/inspect?name=<文件名>&board=<板卡>` | 请求体为 `.tlscan` 原始字节，返回解析摘要 JSON（含 `board` 与带 BRD0 的预览） |
| POST | `/api/convert?format=simbin\|coe\|raw&name=<文件名>&board=<板卡>` | 返回 `{ok, filename, size, crc32, sha256, b64, board, meta}` |

`board` 缺省或为空时使用默认板卡 `cap75t`；`board=none` 表示不写 BRD0 节。
