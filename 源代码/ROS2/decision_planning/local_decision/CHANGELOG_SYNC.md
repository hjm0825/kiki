# 本次修改说明：业务输出与调试输出拆分

## 修改目标

将 `LocalDecisionDebugOutput` 从 `DecisionOutput` 中拆出。

修改后：

```cpp
struct DecisionOutput {
  LocalDecisionFrame decision_frame;
  LocalSceneStatus scene_status;
};
```

调试输出通过单独接口生成：

```cpp
LocalDecisionDebugOutput LocalDecisionEngine::BuildDebugOutput(
    const DecisionInput& input,
    const DecisionOutput& output,
    const std::string& reason,
    double latency_ms) const;
```

## 修改文件清单

你本地同步时需要替换以下文件：

1. `include/local_decision/local_decision_types.hpp`
2. `include/local_decision/local_decision_engine.hpp`
3. `src/local_decision_engine.cpp`
4. `src/local_decision_node.cpp`
5. `README.md`

新增文件：

6. `CHANGELOG_SYNC.md`

## 主要修改点

### 1. `include/local_decision/local_decision_types.hpp`

修改 `DecisionOutput` 定义：

```cpp
struct DecisionOutput {
  LocalDecisionFrame decision_frame;
  LocalSceneStatus scene_status;
};
```

删除：

```cpp
LocalDecisionDebugOutput debug_output;
```

### 2. `include/local_decision/local_decision_engine.hpp`

将 `BuildDebugOutput()` 改为 public 方法：

```cpp
LocalDecisionDebugOutput BuildDebugOutput(
    const DecisionInput& input,
    const DecisionOutput& output,
    const std::string& reason,
    double latency_ms) const;
```

### 3. `src/local_decision_engine.cpp`

`Process()` 只生成业务输出：

```cpp
output->decision_frame = frame;
output->scene_status = status;
return true;
```

调试输出由新的 `BuildDebugOutput()` 单独生成。

### 4. `src/local_decision_node.cpp`

`OnTimer()` 中新增耗时统计，并在 `Process()` 成功后单独生成 debug 输出：

```cpp
const auto debug_output = engine_->BuildDebugOutput(
    input,
    output,
    "local decision process success",
    latency_ms);

PublishOutput(output, debug_output);
```

`PublishOutput()` 签名调整为：

```cpp
void PublishOutput(
    const DecisionOutput& output,
    const LocalDecisionDebugOutput& debug_output);
```

### 5. `README.md`

补充本次设计变更说明。

## 设计结果

业务链路：

```text
DecisionInput
    ↓
LocalDecisionEngine::Process()
    ↓
DecisionOutput
    ├── LocalDecisionFrame
    └── LocalSceneStatus
```

调试链路：

```text
DecisionInput + DecisionOutput + latency
    ↓
LocalDecisionEngine::BuildDebugOutput()
    ↓
LocalDecisionDebugOutput
```
