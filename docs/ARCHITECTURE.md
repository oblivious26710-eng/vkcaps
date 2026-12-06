# 架构

## AGB Core 流水线

```
游戏目录 ──① Importer──► 索引 + 完整性
                              │
                    ② API Detection (PE 导入表)
                              │
                    ③ Compatibility (Vulkan 能力)
                              │
                    ④ Translation Manager (选后端 + 降级)
                              │
                    ⑤ Runtime Manager (env + 启动命令)
                              │
                    ⑥ Mali Vulkan Backend (PanVK / 厂商)
```

## 决策规则（`agb_core/planner.py`）

| 游戏 API | 首选 | 条件 | 降级 |
| --- | --- | --- | --- |
| D3D12 | VKD3D-Proton | Vulkan 1.3 + descriptor indexing | 不可用（明确报错） |
| D3D10/11 | DXVK 2.x | Vulkan 1.3 | DXVK 1.10（Vulkan 1.1）→ wined3d |
| D3D9 | DXVK 2.x | Vulkan 1.3 | DXVK 1.10 → wined3d |
| D3D8 | d3d8to9 + DXVK | 同上 | wined3d |
| DirectDraw | wined3d | — | — |
| OpenGL | zink | Vulkan 1.0 | 系统 OpenGL |
| 原生 Vulkan | 直通 | — | — |

CPU 侧：x86 / x86_64 的 PE 一律经 Box64；arm64 PE 不需要翻译（Box64 也做不到）。

## 模块

| 文件 | 职责 |
| --- | --- |
| `agb_core/pe.py` | 最小 PE 解析（机器类型、导入表、.NET 标记） |
| `agb_core/importer.py` | 目录扫描、主程序推断、缺 DLL 检查 |
| `agb_core/caps.py` | Vulkan 能力（vulkaninfo JSON / 能力档案） |
| `agb_core/planner.py` | 路由与降级规则 |
| `agb_core/runtime.py` | 环境变量、启动命令 |
| `agb_core/cli.py` | `agb probe/import/plan/run` |

## 为什么自己解析 PE

不引第三方库：Android 端最终要跑在受限环境里，纯标准库实现最省事，也方便以后用 Kotlin/Rust 重写同样的规则。

## 天玑（Mali）的特殊问题

| 项 | 骁龙 (Adreno) | 天玑 (Mali) |
| --- | --- | --- |
| Vulkan 驱动 | Turnip（成熟） | PanVK / 厂商驱动 |
| DXVK 可用性 | 高 | 低～中 |
| 结论 | Winlator 能跑 | 需真机实测，可能只适合 D3D9 老游戏 |

## 关键决策

1. 不自研 x86→ARM 翻译器，用 Box64。
2. 游戏侧不改动，所有适配集中在 AGB Core。
3. 能力探测优先于猜测：探测不到就明确降级并告知原因。
