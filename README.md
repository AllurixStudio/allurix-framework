# Allurix Framework

网易《我的世界》Python 2.7 addon 框架，从 Nightbreak v2 的通讯核心整理而来。
使用原生 ModSDK 加载器，无 QuModLibs、Apollo 或额外运行时依赖。

## 目录

```text
allurix-framework/
  behavior_pack/
    manifest.json
    allurix_framework/
      modMain.py              # 只绑定 Mod、注册双端 System
      config.py               # 命名空间、系统路径、事件名、示例开关
      _core/                  # 双端共用的通讯与模块框架，只有这一份
      _protocol/              # 双端共用的 Contract / WireModel
      diagnostics/            # 显式调用的开发自检入口
      client/
        system.py             # Client Runtime 的组装、Update、Destroy
        transport.py          # 客户端 Notify 适配
        modules/              # 客户端业务模块与注册入口
      server/
        system.py             # Server Runtime 的组装、Update、Destroy
        transport.py          # 服务端 Notify 适配
        modules/              # 服务端业务模块与注册入口
  resource_pack/
    manifest.json
  world_behavior_packs.json
  world_resource_packs.json
  studio.json
  work.mcscfg
  docs/
  tests/
  tools/check.py
```

客户端和服务端在同一个行为包中，直接导入同一份 `_core` 与 `_protocol`。
没有 `libs`、同步器、端点副本或构建出来的第二套源码。
运行时状态不共享：每个 System 都创建自己的 Runtime、ModuleCatalog 和 Module 实例。

行为包、资源包已统一命名为 `behavior_pack` 和 `resource_pack`。
原有四个 manifest UUID、工作台项目 UID 和地图关联不变，包版本仍为 `0.0.1`；
世界引用及行为包到资源包的依赖已匹配。`studio.json` 与 `work.mcscfg` 的显示名称统一为
`allurix-framework`，资源命名空间统一为 `allurix_framework`。

## 已保留的能力

| 需求 | API |
| --- | --- |
| 单向通知 / 状态下发 | `ctx.message.send(target, Contract, Payload(...))` |
| 一次请求、一次结果 | `ctx.rpc.request(...).then(...).catch(...)` |
| 本地或跨端事件 | `ctx.events.publish(target, Contract, Payload(...))` |
| 注册处理器 | `@message.handler` / `@rpc.handler` / `@events.handler` |
| 业务模块 | `@module`、`on_start`、`on_update`、`on_stop` |
| 模块依赖 | `@module(..., requires=(OtherModule,))`、`ctx.use(OtherModule)` |
| 引擎事件 | `ctx.engine_events.listen(...)` |
| 模块计时器 | `ctx.timers.schedule(...)` / `schedule_at(...)` |
| 有界数据校验 | `WireModel.fields`、`_core.schema`、`WireLimits` |
| 同 tick 状态合包 | `ctx.message.send(..., queue=True)` |

目标使用 `Target.server()`、`Target.client(player_id)`、`Target.clients(player_ids)`、
`Target.all_clients()` 和 `Target.local()`。客户端不能发送到其他客户端。
群发仅支持 Message / Event，不支持 RPC。

## 添加功能

1. 在 `_protocol/<feature>.py` 声明 `WireModel` 和 Contract，明确 `sources`。
2. 分别在 `client/modules/`、`server/modules/` 实现自己的 `Module`。
3. 在各端 `modules/__init__.py` 的 `create_catalog()` 中导入并注册该端 Module：

```python
from ..._core import ModuleCatalog
from .feature import FeatureModule


def create_catalog():
    # type: () -> ModuleCatalog
    return ModuleCatalog((FeatureModule,))
```

`@module` 只声明元数据，不修改全局注册表；`create_catalog()` 每次返回独立注册表。
业务模块的 `ctx` 由框架在 `on_start()` 前设置，System 不放业务逻辑。

## 通讯示例

已有完整示例位于 `_protocol/example.py` 及双端 `modules/example.py`。
默认 `config.ENABLE_EXAMPLE = False`，空项目不会主动发送测试消息。
设为 `True` 后重新进入测试地图，可在客户端自己的模块中调用：

```python
from ..._core import Module, module
from .example import ClientExampleModule


@module("allurix_framework.feature", requires=(ClientExampleModule,))
class FeatureModule(Module):
    def request_ping(self):
        # type: () -> RequestHandle
        return self.ctx.use(ClientExampleModule).ping("hello").then(self.on_ping).catch(self.on_error)

    def on_ping(self, response):
        # type: (PingResponse) -> None
        self.ctx.logger.info("Feature", "reply from player %s" % response.player_id)

    def on_error(self, error):
        # type: (FrameworkError) -> None
        self.ctx.logger.warning("Feature", "ping failed: %s" % error)
```

示例响应中的 `player_id` 来自服务端 `call.caller.player_id`，
不是客户端载荷中的自报身份。服务器通知示例为
`ctx.use(ServerExampleModule).notify(player_id, text)`。

## 通讯边界

- 所有网络消息走 ModSDK `NotifyToServer` / `NotifyToClient` 等接口。
- Message 的 `True` 只表示立即发送调用完成或已入队，不表示对端已处理。
  类型、路由、编码或立即发送失败会抛出框架异常；排队后的发送失败写日志，不自动重发。
- RPC handler 同步返回声明的响应模型；不把异步数据库回调伪装成同步返回值。
- RPC 超时进入 `catch`；超时不证明服务端操作未执行，不自动重发副作用操作。
- 重复或迟到的响应不重复触发回调；响应同时匹配请求 ID、Contract 与实际对端。
  这不是请求去重或业务幂等保障。
- 合包只合并同一目标，在 Update 末尾发送；同目标的立即发送先排空队列。
  超出单包限制时拆包，单条消息本身仍须符合大小限制。
- 远端不能伪装 `Target.local()`，没有 Apollo 路由或跨客户端中继。
- 停止 Module 时取消它的计时器、引擎监听和未完成请求；Runtime 销毁时注销 Notify 监听。
  停止期间及销毁后拒绝新的通讯请求，`on_stop()` 只做本端资源清理。

## 安全与端侧隔离

服务端只信任 SDK 为客户端系统事件注入的 `__id__`，封装为 `call.caller.player_id`。
没有该字段的消息直接拒绝，不回退到 payload 的 `player_id`。
权限、距离、数量、背包与资产等仍由服务端业务逻辑验证。

Addon 的客户端和服务端代码一起交付，服务端目录不是秘密存储区。
本框架没有搬入网络服的根密钥、票据或消息认证，也不宣称提供加密、防改包或防作弊。
敏感服务必须放在真正受控的后端，不得把密钥放入行为包。

`_core`、`_protocol`、包根和 `config` 不导入端侧 SDK、不初始化游戏对象。
只有 `client/system.py` 与 `server/system.py` 导入各自 API；
`modMain.py` 仅导入官方双端 API 跳板并注册系统类路径，不导入双端 System。

## 校验

在项目根目录运行：

```powershell
C:\Python27\python.exe -B tools/check.py
```

检查 manifest / 世界引用 / UUID、导入边界、入口路径和 Python 2.7 无落盘编译，
并运行模拟 Notify 网络的离线测试。不会生成 `pyc`，不会连接或修改测试服。

## MCDK 测试

项目的 `.mcdev.json` 启用隔离测试世界和 `19263-19272` 端口范围。
在项目根目录运行 MCDK 后，先使用 `mcdk_instance_info` 确认工程目录，再执行：

```python
from allurix_framework.diagnostics.mcdk import mcdk_test_status
_result = mcdk_test_status(True)
```

客户端使用 `is_client=true`，参数为 `True`；服务端使用 `is_client=false`，参数为 `False`。
自检检查真实 System 注册、Runtime 启动、Notify 监听以及 `_core` / `_protocol` 的模型编解码，
不主动发送业务请求或更改存档。测试函数仅在显式调用时执行。

本地检查、单机游戏加载与多人通讯分别验证。
2026-11-04 已通过 MCDK 隔离世界的双端加载自检，详见 `docs/verification.md`。
开发规范见 `AGENTS.md`，提取范围和参考依据见 `docs/architecture.md`。
