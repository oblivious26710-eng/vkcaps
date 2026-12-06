# vkcaps / AGB Core

在联发科天玑（ARM64 + Mali）Android 设备上运行 Windows 游戏，核心是一层**自动 GPU API 适配引擎**：检测游戏用什么图形 API，探测设备能给什么，自动挑一套翻译后端并组好运行环境。

```
① Game Importer        目录索引、完整性检查
② API Detection        PE 导入表 → D3D8/9/10/11/12、OpenGL、Vulkan
③ Compatibility        Vulkan 版本、扩展、驱动识别（PanVK / 厂商）
④ Translation Manager  DXVK / VKD3D-Proton / Zink / 原生 Vulkan / wined3d
⑤ Runtime Manager      Wine + Box64 + 环境变量 + 启动命令
⑥ Mali Vulkan Backend  PanVK 或厂商驱动
```

## 当前进度

| 阶段 | 状态 |
| --- | --- |
| ① Importer | 可用 |
| ② API Detection | 可用（自研 PE 解析，无第三方依赖） |
| ③ Compatibility | 可用（vulkaninfo / 能力档案） |
| ④ Translation Manager | 可用（规则已覆盖降级链） |
| ⑤ Runtime Manager | 可用（生成 env + 启动命令） |
| ⑥ Mali 后端 | 待真机实测 |
| Android App | 未开始 |

18 个单测全绿，覆盖 PE 解析和全部路由规则。

## 用法

```bash
# 探测本机 Vulkan 能力（容器里需要 vulkan-tools）
python3 -m agb_core.cli probe --json device.json

# 扫描游戏目录
python3 -m agb_core.cli import /path/to/game

# 生成方案（不启动）
python3 -m agb_core.cli plan /path/to/game/game.exe --caps device.json

# 真正启动
python3 -m agb_core.cli run /path/to/game/game.exe --caps device.json --yes
```

输出示例：

```
图形 API   : d3d11
翻译后端   : dxvk-1.10
可信度     : low
组件       : wine, box64, dxvk, dxgi
判定依据   : 导入 d3d11.dll；Vulkan 1.3 不足，降级 DXVK 1.10
注意       : Mali + PanVK 对 DXVK 2.x 的实测覆盖很差，大概率要靠降级
```

## 构建 Box64

```bash
./scripts/bootstrap-dev.sh     # 装 Android NDK
./scripts/build-box64.sh       # 交叉编译 arm64-v8a
```

Codespaces 里可直接用 `.devcontainer`，无需本地环境。

## 天玑的现实约束

天玑是 **Mali GPU**，不是骁龙常见的 Adreno。Winlator 那套体验建立在 Turnip（成熟的开源 Vulkan 驱动）之上；Mali 只有 PanVK 和厂商驱动，Vulkan 特性覆盖差一截，DXVK 的兼容性会明显更低。这是硬件+驱动决定的，不是代码能绕过的。

所以 AGB Core 的价值在于：**别让用户自己猜该开哪个后端**——先探测，再选路，选不了就明确告诉用户为什么。

## 文档

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/ROADMAP.md](docs/ROADMAP.md)

## 复用 Winlator 运行时

转译层不自己编，直接用 Winlator 的产物，先判断能不能在目标环境跑：

```bash
python3 -m agb_core.cli runtime inspect Winlator_11.2.apk
python3 -m agb_core.cli runtime extract Winlator_11.2.apk --dest runtime/ --components box64,wine
```

`inspect` 会解析 APK 内 `assets/` 下的 ELF，判断每个二进制是
**glibc 动态链接**（Ubuntu proot 可直接跑）、**静态**，还是
**依赖 Android linker64**（必须连 Winlator 的容器一起复用）。
这一步就是「合理性检验」：先确认运行时能不能拿来用，再谈接线。

## 可行性检验（已通过）

```bash
python3 scripts/verify_winlator_runtime.py Winlator_11.2.apk
```

在本机（天玑 + Ubuntu proot，arm64/glibc）实测结果：

```
[agb] ✓ wine-10.10
[agb] ✓ Windows cmd.exe 正常执行
```

Winlator 的 `box64`（arm64，glibc 链接）和 `rootfs` 里的 `wine`（x86_64）
可以直接复用，不需要连整个 Android App 一起改。
唯一的前提：box64 的 ELF 解释器写死在
`/data/data/com.winlator/files/rootfs/lib/ld-linux-aarch64.so.1`，
把 rootfs 链到该路径即可。

## 已修复的解析问题（v0.4）

- PE32 的导入 thunk 按 4 字节读（之前一律 8 字节，32 位老游戏会解析错位）
- `gdi32.dll` 不再当作 OpenGL 标志（普通窗口程序曾被误判成 OpenGL）
- 增加 `textureCompressionBC` 检查：DXVK/VKD3D 硬性要求，缺失或未知会降级/告警
- vulkaninfo 解析改为递归扫键值，不再依赖想象中的固定字段路径
- 去掉 Mali 上无意义的 DXR 配置和未使用的常量

## 容器里跑不了图形

Ubuntu proot 内**没有 `/dev/dri`、`/dev/mali`，也没有 libvulkan**，所以 DXVK/PanVK
的实际表现只能在 Android App 里测。这正是做 APK 的理由，不只是为了好看。
