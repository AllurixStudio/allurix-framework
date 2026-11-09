# 架构与来源

## 整理依据

整理日期：2026-11-04。

- 通讯权威源：`D:\_Development\_Nightbreak\allurix-nightbreak-rpg-v2\libs\_nightbreak_core`。
- 读取时源项目 HEAD：`08012ef19346c0bab6b0332cbe0a16b1b68d71e6`。
  提取使用当时工作区源码，不将该提交号视为工作区文件必然一致的保证。
- Addon 目录与原生入口参考：
  `D:\_Development\_Nightbreak\_Archive\mc-modsdk-next-main` 的 README、manifest、
  世界引用、`modMain.py` 与 Client / Server System。
  该项目自述是未完成的 DEMO，只参考结构，不复制其中的事件系统或 import 阶段 `world` 实例。
- 使用 mcdk 查询并核对了 `help`、`modsdk-help`、`NotifyToServer`、`NotifyToClient`、
  `ListenForEvent`、`NotifyToMultiClients`、`BroadcastToAllClient`。
  其中 `ListenForEvent` 明确说明服务端回调含 SDK 注入的 `__id__`。
- 同时对照本地官方文档镜像
  `D:\_Development\_Nightbreak\_Archive\netease-modsdk-wiki\docs\mcdocs\1-ModAPI\接口\通用\事件.md`。

原项目与教程目录保持只读，本项目无需在运行时访问它们。

## 提取范围

以下模块以 Nightbreak 核心为基础保留实现，统一错误名、装饰器元数据和日志品牌：

`contract`、`errors`、`logger`、`module`、`registry`、`request`、`schema`、`text`、
`timers`、`wire`。
不保留 Schema 对网络服存储元数据的隐式忽略分支，协议字段保持显式校验。

`Runtime`、`CallContext`、`Target`、`Envelope` 和引擎事件门面保留原设计，
按 addon 的双端模型整理。Client / Server Transport 改为普通 ModSDK Notify。

明确未提取：

- Master、Service、节点 8000、跨服务器寻址和中继。
- 网络服 Session、认证、根密钥、密钥部署和 Apollo API。
- 存储实现、数据库驱动、迁移、业务协议、业务模块、UI 和资源。
- 原服务器项目的 `libs` 分发、生成端点副本、AddOn 构建器和部署工具。

行为包中的业务与框架仍可独立演进，不反向修改或同步 Nightbreak 的权威源。

## 加载与运行

```text
behavior_pack/                         ModSDK Python import root
  allurix_framework/modMain.py          @Mod.Binding
    InitClient -> client.system        只创建 Client Runtime
    InitServer -> server.system        只创建 Server Runtime

每个 System：
  Transport -> Runtime -> 独立 ModuleCatalog / ModuleManager
  Update -> 请求过期 / 实现刷新 / 计时器 / Module 更新 / 消息合包
  Destroy -> Module 停止 / 计时器与请求清理 / Notify 监听注销
```

即使客户端和服务端共享 VM，也不能用 Python 单例或模块级可变字典交换业务状态。
只共享声明和纯逻辑，各端都通过独立的 Runtime、Catalog 与 Module 实例持有状态。
跨端通信必须经过 Notify。

## 消息路径

```text
Module
  -> ctx.message / ctx.rpc / ctx.events
  -> Contract 来源及类型检查
  -> WireModel / Schema 校验
  -> 有界 JSON Envelope
  -> client.transport / server.transport
  -> 原生 Notify
  -> 物理来源与 __id__ 元数据
  -> 目标 / Contract 来源 / 载荷检查
  -> 装饰器 Handler
```

客户端事件只接受 Server 目标；Server 可以单发、指定群发或广播 Client。
`local` 只在进程内分派，不能从网络注入。
Wire Header 没有可自报的 caller、source、route 或 Apollo 中继字段。

RPC 回包必须匹配请求 ID、Contract 名和请求的实际对端；
Server 请求指定 Client 时同时检查 SDK 注入的玩家 ID。
回包截止时间在接收时再次检查，不依赖下一个 Update 才淘汰迟到响应。
请求完成后从 pending 表移除，重复回包不会再次回调。
业务错误可返回稳定错误码；意外错误只向对端返回 `internal_error`，堆栈仅写本端日志。

## 模块替换

`@module` 声明 ModuleDescriptor；Catalog 由每个 System 的注册入口独立创建。
`runtime.modules.catalog.register(NewModuleClass)` 显式更新声明后，
下一次 Runtime 更新会刷新 handler，并保留原 Module 实例状态。

该能力不是文件监视器，也没有搬入 Apollo 热更执行通道。
引擎监听、模块计时器、`method_callback` 在触发时按方法名取当前实现。
新增实例字段、依赖、配置常量或协议字段不承诺热更新，应重新进入地图。

## 校验边界

`tools/check.py` 校验结构及 Python 2.7 编译；
`tests/test_framework.py` 使用模拟 SDK Notify 测试双向 RPC、单发/群发/广播、
合包拆包、身份与来源边界、超时/重复响应、错误回传、依赖、实现替换和生命周期清理。
入口测试使用 SDK 替身验证 RegisterSystem 路径以及 Update / Destroy 接线。

2026-11-04 已在 MCDK 隔离测试世界中验证 Client / Server System 注册、Runtime 启动、
Notify 监听和共享模型编解码，完整记录见 `verification.md`。
本次未执行真实跨端业务消息往返、多人联机、移动端性能或工作台导入测试。
