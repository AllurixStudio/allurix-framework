# 验证记录

日期：2026-11-04，Europe/London。

## 本地检查

- `C:\Python27\python.exe -B tools/check.py` 通过。
- 37 个 Python 文件通过 Python 2.7 无落盘编译和导入边界检查。
- 27 项回归测试全部通过。
- `_core/`、`_protocol/` 位于 `allurix_framework/` 顶层，原目录与导入引用已更新。
- manifest UUID、依赖、版本、世界引用检查通过。

## MCDK 实机加载

- 使用 `.mcdev.json` 创建专属隔离测试世界，未重用既有存档。
- 启动器：`D:\_Development\_Nightbreak\qumod\mcdk\build\docker-windows-package\bin\mcdk.exe`。
- 游戏版本：`3.10.0.448891`。
- 实际工程：`D:\_Development\_Nightbreak\allurix-addons\allurix-framework`。
- 实际 MCP 端口：`19263`。
- 实际世界：`mcdk_AllurixFrameworkTest_2a514440edfac8a3758d3a8781f06fa5`。
- 本次观察到的 MCDK PID 为 `38564`，所属 Minecraft PID 为 `51320`。
  这些值仅用于记录本次会话；后续测试重新查询 `mcdk_instance_info`。

先确认实例身份，再读取错误日志基线，通过项目限定的 MCDK stdio bridge 调用
`execute_code`，分别在两端执行 `diagnostics.mcdk.mcdk_test_status`。

| 检查项 | Client | Server |
| --- | --- | --- |
| 调用轮数 | 2 | 2 |
| `ok` | 两次均为 true | 两次均为 true |
| System 已注册 | true | true |
| Runtime 已启动 | true | true |
| Notify 监听数 | 1 | 1 |
| 待完成 RPC 数 | 0 | 0 |
| 共享模型编解码 | true | true |

双端返回的真实模块路径为：

```text
allurix_framework._core.runtime
allurix_framework._protocol.example
```

`config.ENABLE_EXAMPLE` 保持 false，双端业务模块列表均为空。
加载前后 `get_latest_error_logs` 返回的错误条目均为空。
测试只显式调用自检入口，没有启用示例业务、发送资产操作或更改地图内容。

## 结论与范围

当前 addon 在上述 MCDK 单机测试环境中正确加载，两端均已就绪。
该结论包含真实引擎注册与加载，不仅是 Python 编译或 SDK 替身测试。

本次没有实测跨端业务 RPC / Message 往返、多人联机、移动端兼容性或 MCStudio 导入。
离线测试对通讯逻辑的覆盖不能替代这些实机项目。

运行期间未执行停止或重启既有客户端的命令。复核时，启动前观察到的既有 Minecraft
PID `28444` 已不在进程列表中，退出原因未核实；不据此声称原客户端全程不受影响。
