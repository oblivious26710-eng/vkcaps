# 路线图

## M1 AGB Core 骨架（已完成）

- [x] PE 解析、API 检测
- [x] Vulkan 能力模型与 vulkaninfo 解析
- [x] 路由/降级规则、启动环境生成
- [x] CLI（probe / import / plan / run）
- [x] 18 个单测

## M2 真机能力摸底

- [ ] 在天玑设备上跑 `vulkaninfo`，落进 `device.json`
- [ ] 比对 PanVK 实际扩展集，修正规则表
- [ ] 跑通一个 D3D9 demo（如 3DMark 2001 / 老游戏）

## M3 运行时

- [ ] Wine arm64 + Box64 打包进 rootfs
- [ ] AGB Core 作为守护进程，App 通过本地 socket 调用

## M4 App

- [ ] Android 壳、proot 容器、输入映射、画面呈现

## 明确不做

- 自研 x86 翻译器
- 承诺「所有 PC 游戏完美运行」——硬件与驱动不支持
