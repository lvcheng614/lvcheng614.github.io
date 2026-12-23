---
title: "SRE 运维实践（二）：Kubernetes Pod 状态字段详解"
date: 2026-12-23
draft: false
tags: ["Kubernetes", "SRE", "运维实践"]
---

## 一、为什么 Kubernetes 有多个状态字段？

Pod 的生命周期阶段、整体就绪条件和容器详细状态属于不同观察层级。`Running` 不代表业务已经就绪。人工巡检可以使用 kubectl 的格式化输出，自动化脚本则应读取 API 原始字段。

## 二、三种查询命令

以下使用通用示例命名空间和 Pod 名称，实际执行时替换为目标资源。

```bash
kubectl get pod -n demo
kubectl describe pod demo-pod -n demo
kubectl get pod demo-pod -n demo -o yaml
```

## 三、状态字段总对照表

| 字段 | get pod | describe pod | YAML 原始路径 | 含义 | 取值 |
|---|---|---|---|---|---|
| status | 无直接对应 | 无直接对应 | `status` | Pod 状态信息总集合 | 对象 |
| phase | STATUS（通常） | Status（通常） | `status.phase` | Pod 生命周期阶段 | Pending、Running、Succeeded、Failed、Unknown |
| conditions | 无直接对应 | Conditions | `status.conditions` | 状态检查项集合 | 数组 |
| type | 无直接对应 | Conditions → Type | `status.conditions[*].type` | 检查项名称 | Ready、Initialized、ContainersReady、PodScheduled 等 |
| status | 无直接对应 | Conditions → Status | `status.conditions[*].status` | 检查结果 | True、False、Unknown |
| containerStatuses | 无直接对应 | Containers 中的状态信息 | `status.containerStatuses` | 普通容器状态集合 | 数组 |
| state | STATUS（部分情况） | State | `status.containerStatuses[*].state` | 容器当前状态 | waiting、running、terminated |
| lastState | 无直接对应 | Last State | `status.containerStatuses[*].lastState` | 上一次容器状态 | 同 state 的结构，也可为空 |
| ready | READY（数量汇总） | Containers → Ready | `status.containerStatuses[*].ready` | 容器是否就绪 | true、false |
| reason | STATUS（部分情况） | Reason | `status.reason` 或容器 state/lastState 下的 reason | 状态原因 | 非固定枚举 |
| restartCount | RESTARTS（汇总） | Restart Count | `status.containerStatuses[*].restartCount` | 容器重启次数 | 非负整数 |

注意：kubectl 的 STATUS 是综合展示结果，不等同于 Phase。READY 是就绪容器数量的汇总，不是 Pod Condition Ready 的直接显示。初始化容器另有 `status.initContainerStatuses`；支持原生 sidecar 的版本还可能将可重启初始化容器计入 READY。

## 四、原始 YAML 数据结构

以下为脱敏的教学示例，仅保留相关字段。

```yaml
status:
  phase: Running
  conditions:
  - type: Initialized
    status: "True"
  - type: Ready
    status: "False"
  - type: ContainersReady
    status: "False"
  - type: PodScheduled
    status: "True"
  containerStatuses:
  - name: app
    ready: false
    restartCount: 2
    state:
      running: {}
    lastState:
      terminated:
        reason: OOMKilled
        exitCode: 137
```

两个名为 `status` 的字段位于不同层级：外层是状态信息对象，内层是单个 Condition 的结果。Phase、State、LastState 和 Ready 不是同一字段的别名。

## 五、固定状态类别

| 字段 | 类别 | 含义 |
|---|---|---|
| Phase | Pending | Pod 已被接受，但一个或多个容器尚未准备好运行 |
| Phase | Running | Pod 已绑定节点，容器已创建，至少一个正在运行、启动或重启 |
| Phase | Succeeded | 所有容器成功终止，不再重启 |
| Phase | Failed | 所有容器终止，至少一个失败 |
| Phase | Unknown | 无法获取 Pod 状态 |
| Condition.Status | True / False / Unknown | 条件成立、不成立或未知 |
| Container.State | waiting / running / terminated | 等待、运行、终止 |
| Container.LastState | 同 State，或空对象 | 上一次状态记录 |
| Container.Ready | true / false | 容器已就绪或未就绪 |

Condition.Type 常见值：PodScheduled（已调度）、Initialized（初始化完成）、ContainersReady（容器全部就绪）、Ready（Pod 整体就绪）、PodReadyToStartContainers（Pod 沙箱及网络准备完成，取决于版本和特性）。还可能存在自定义 readiness gate 等条件，因此不是固定数量。

## 六、kubectl STATUS 常见展示值

| 显示值 | 含义 | 来源类别 |
|---|---|---|
| Pending | 等待调度或启动等 | Phase |
| Running | 运行中 | Phase |
| Succeeded | 成功完成 | Phase（实际常显示 Completed） |
| Failed | 失败 | Phase |
| Unknown | 未知 | Phase 或综合展示 |
| Completed | 容器正常完成 | 容器终止原因 |
| ContainerCreating | 容器创建中 | 等待原因 |
| PodInitializing | Pod 初始化中 | 等待原因 |
| CrashLoopBackOff | 容器反复退出，退避重启 | 等待原因 |
| ErrImagePull | 镜像拉取失败 | 等待原因 |
| ImagePullBackOff | 镜像拉取失败，退避重试 | 等待原因 |
| InvalidImageName | 镜像名称无效 | 等待原因 |
| OOMKilled | 容器因内存不足被终止 | 终止原因 |
| Error | 容器异常退出 | 终止原因 |
| CreateContainerError | 容器创建失败 | 等待原因 |
| CreateContainerConfigError | 容器配置错误 | 等待原因 |
| RunContainerError | 容器运行失败 | 等待原因 |
| Evicted | Pod 被驱逐 | Pod 原因 |
| Terminating | Pod 正在删除 | 综合判断 |
| Init:0/2 | 两个初始化容器均未完成 | 综合判断 |
| Init:CrashLoopBackOff | 初始化容器反复退出 | 综合判断 |
| Init:Error | 初始化容器异常退出 | 综合判断 |

上述为常见展示值，并非封闭枚举。具体显示取决于 Kubernetes 版本和状态组合。OOMKilled 也常出现在 Last State 中，而不是当前 STATUS。

## 七、JSONPath 与 Go SDK 对照

```bash
kubectl get pod demo-pod -n demo -o jsonpath='{.status.phase}{"\n"}'
kubectl get pod demo-pod -n demo -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\n"}{end}'
kubectl get pod demo-pod -n demo -o jsonpath='{range .status.containerStatuses[*]}{.name}{"\t"}{.ready}{"\t"}{.restartCount}{"\n"}{end}'
```

| YAML 路径 | Go SDK 字段 |
|---|---|
| `status.phase` | `pod.Status.Phase` |
| `status.conditions` | `pod.Status.Conditions` |
| `status.conditions[*].type` | `condition.Type` |
| `status.conditions[*].status` | `condition.Status` |
| `status.containerStatuses` | `pod.Status.ContainerStatuses` |
| `status.containerStatuses[*].ready` | `container.Ready` |
| `status.containerStatuses[*].restartCount` | `container.RestartCount` |

例如，判断 Pod 是否整体就绪（假设已成功获取 pod 对象）：

```go
ready := false
for _, condition := range pod.Status.Conditions {
    if condition.Type == "Ready" && condition.Status == "True" {
        ready = true
        break
    }
}
```

`range` 遍历状态检查项，`break` 在找到目标后结束当前循环。不要依赖 Conditions 的固定下标。Pod Ready 表示满足 Kubernetes 就绪条件，不等于所有业务功能均正常。

## 八、运维排查原则

先通过 `get pod` 快速定位异常，再通过 `describe pod` 查看容器状态、退出原因及 Events，最后通过 YAML 或 API 确认精确字段。自动化程序应优先使用结构化字段，而不是解析人类可读的 STATUS 列。

参考：[Kubernetes Pod 生命周期](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。
