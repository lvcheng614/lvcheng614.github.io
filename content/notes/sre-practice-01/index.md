---
title: "SRE 运维实践（一）：生产保障与故障排查"
description: "生产故障处理、告警降噪、CI/CD、HTTP 链路排查、数据库复制与发布回滚实践。"
slug: "sre-practice-01"
draft: false
categories: [运维技术]
tags: [SRE, Kubernetes, CI/CD, MySQL, 故障排查]
---

生产保障不仅是维护组件的运行状态，更重要的是保证业务可用性。本文从六个常见技术场景出发，整理运维处理流程、技术原理与实践经验。案例均采用脱敏描述。

## 一、生产环境故障处理机制

收到告警后，首先确认告警真实性、影响范围和严重程度。如果已经影响生产业务，应优先恢复业务，同时保留必要的故障证据，再开展根因分析。

某业务系统曾出现 Pod 内存异常。通过 Kubernetes 运行状态、容器终止原因及应用日志进行排查，发现 OOM 相关问题。处理过程中为新 Pod 增加内存资源，以恢复业务。后续可结合 JVM 内存配置、容器资源限制和业务查询逻辑进一步分析，不能仅凭 OOM 就断定具体代码根因。

```text
收到告警 → 确认影响范围 → 查看监控与日志
→ 临时止损 → 验证业务恢复 → 根因分析 → 优化复盘
```

常用检查命令：

```bash
kubectl get pods -n <namespace>
kubectl describe pod <pod> -n <namespace>
kubectl logs <pod> -n <namespace> --previous
kubectl top pods -n <namespace>
```

资源调整属于止损手段，并不等同于消除根因。还需要关注节点剩余容量、内存增长趋势和业务负载。

## 二、监控告警体系与降噪策略

通过 Prometheus、Alertmanager、KubeDoor 和云监控，可以观察 CPU、内存、容器重启、数据库资源使用率等指标。实际使用中，告警数量过多会影响重要故障的识别。

针对这一问题，可采用以下优化方案：

| 策略 | 作用 |
| --- | --- |
| 环境划分 | 生产与非生产采用不同通知策略 |
| 告警分级 | 根据业务影响划分严重程度 |
| 阈值优化 | 根据实际负载调整阈值 |
| 持续时间 | 避免瞬时波动造成频繁告警 |
| 告警聚合 | 合并同一故障产生的相关通知 |
| 告警抑制 | 节点故障时抑制部分衍生告警 |

Prometheus 负责指标采集与规则计算，Alertmanager 负责告警路由、分组、抑制和静默等。上述降噪措施是针对实际告警噪声提出的优化方向，并非声称已经完整实施。

告警的价值在于让真正需要处理的异常被及时发现，而不是简单增加通知数量。

## 三、企业级 CI/CD 发布实践

典型的容器化发布流程可以使用 GitLab、Jenkins、Docker、镜像仓库和 Kubernetes 实现。

```text
代码提交 → GitLab → Jenkins 流水线
→ 依赖安装与编译打包 → 镜像构建
→ 镜像仓库 → Kubernetes 工作负载更新
→ Pod 状态检查 → 业务验证
```

GitLab Webhook 可以触发 Jenkins 流水线，也可以根据环境采用人工审批和手动触发。构建阶段可引入 SonarQube 等质量检查工具。镜像使用可追溯的版本标签，发布阶段按目标环境更新工作负载。

某企业的云原生环境采用云镜像仓库与托管 Kubernetes 集群完成容器发布。发布后的检查不应仅停留在流水线成功，还应确认 Deployment、ReplicaSet、Pod、就绪探针及实际业务接口状态。

```bash
kubectl rollout status deployment/<name> -n <namespace>
kubectl get rs,pods -n <namespace>
```

## 四、HTTP 404 与链路式故障排查

404 可能由入口网关返回，也可能由后端应用返回。排查的第一步是确定错误来源，而不是直接认定某个组件存在故障。

```text
DNS → WAF → 负载均衡 → 网关 / Ingress
→ Service → Pod → 业务应用
```

入口层重点检查 Host、路由匹配、请求路径和路径重写；应用层重点检查接口路径、上下文路径及资源是否存在。前端页面还需要检查构建产物、静态资源路径和微前端入口。

某业务系统在测试环境出现过微前端访问 404，排查发现子应用入口配置不一致。此类问题需要结合浏览器 Network 面板、代理配置和应用日志定位实际异常请求。

**故障报告者不一定是故障发生者。** 状态码用于缩小排查范围，最终结论需要日志与运行状态支持。

## 五、MySQL 主从复制与云数据库运维

经典 MySQL 主从复制基于 Binlog 和 Relay Log 实现：

```text
主库事务变更 → Binlog → 从库 I/O 线程
→ Relay Log → SQL 线程 / Applier → 重放事务
```

主库记录变更，从库接收日志并重放事务，实现数据同步。现代 MySQL 还支持并行复制等机制。异步复制可能产生延迟，不能将主从复制等同于零数据丢失，也不能代替独立备份。

在托管云数据库环境中，复制关系及底层实例维护通常由云平台承担。运维工作更关注实例可用性、复制延迟、资源使用率、备份和高可用状态。具体能力取决于实例架构与云产品配置。

## 六、发布异常、业务验证与版本回滚

Pod 处于 Running 状态不代表所有业务接口正常，即使通过就绪探针，也不代表每条业务链路都经过验证。

发布后出现 HTTP 503 时，首先确认影响范围，找到具体异常接口，再判断错误由网关还是应用返回。

网关层检查 Ingress、Service、EndpointSlice、Pod 就绪状态与上游连接；应用层结合日志检查数据库、缓存、注册中心及其他微服务依赖。

```bash
kubectl get ingress,svc -n <namespace>
kubectl get endpointslice -n <namespace>
kubectl get pods -n <namespace>
kubectl rollout history deployment/<name> -n <namespace>
```

如果确认新版本导致严重业务异常，应评估旧版本与当前数据库、配置及依赖的兼容性，按照发布规范回滚。

```bash
kubectl rollout undo deployment/<name> -n <namespace>
kubectl rollout status deployment/<name> -n <namespace>
```

如果使用 GitOps，还需要同步修正声明式配置，避免控制器重新部署故障版本。回滚完成后，应通过业务接口、监控指标和日志验证恢复情况，再开展根因分析。

## 七、经验总结

生产保障需要将监控、发布、网络链路、应用依赖和数据库作为一个整体理解。先确认业务影响，再根据现象缩小故障范围；优先恢复业务，但不忽略根因分析；发布成功以实际业务验证为准，而不是只看流水线或 Pod 状态。

理论上保留所有可能性，实践中优先排查高概率故障点，并通过证据验证判断。
