# Allurix Framework

## 项目结构

- 项目使用网易 ModSDK，运行时为 Python 2.7。
- 运行时源码位于 `behavior_pack/allurix_framework/`。
- `_core/` 和 `_protocol/` 位于包顶层，客户端与服务端直接共用。
- `client/`、`server/` 分别存放端侧 System、Transport 和业务 Module。
- `modMain.py` 负责 Mod 绑定与系统注册；System 负责 Runtime 的组装及 Update / Destroy 接线。
- 各端通过 `create_catalog()` 独立创建模块注册表，通过装饰器声明 Module。

## 编码约定

- 使用 UTF-8、四空格缩进和项目内相对导入。
- 使用 Python 2.7 语法，维护公开 API 与回调的 `# type:` 注释，类型信息不产生运行时依赖。
- 共享包只包含声明和纯逻辑；端侧 SDK 导入与游戏对象初始化放在对应端。
- 可变状态保存在 Module 实例，依赖通过 `requires` 声明、`ctx.use(类型)` 调用。
- 引擎监听和计时器分别使用 `ctx.engine_events`、`ctx.timers`，由模块生命周期统一清理。
- 业务文本使用 `TextHelper`，保持 unicode，仅在 SDK 边界转换为 UTF-8 str。
- Contract、资源 identifier、事件名和资源路径使用项目专属命名空间。

## 通讯约定

- 网络传输使用 ModSDK Notify，业务载荷通过 Contract / WireModel 声明来源和字段规则。
- 服务端调用者身份取自 SDK 注入的 `__id__`，业务层使用 `call.caller.player_id`。
- 业务权限、位置、数量和资产由服务端验证；行为包内只存放可公开交付的代码与数据。
- RPC 使用 then / catch 处理结果，保留超时、重复响应保护和停止清理；副作用操作超时后先查询状态。
- 实现替换通过显式更新 Catalog 触发；新增实例字段、依赖或协议结构后重新进入地图验证。

## 验证与交付

- 本地检查命令为 `C:\Python27\python.exe -B tools/check.py`，编译检查不生成 pyc。
- 双包 manifest 的 UUID、版本、依赖和世界引用保持一致。
- 维护当前项目时保留项目身份；创建独立 addon 时分配新的包 UUID、工作台身份和命名空间，并更新引用。
- 实机测试使用项目专属测试世界，先确认实例身份，再查询运行状态、调用测试入口和检查错误日志。
- 区分本地测试、游戏加载和真实通讯的验证结果，仅报告本次观察到的事实。
- commit、push、部署以及游戏启动或重启按用户授权执行。
