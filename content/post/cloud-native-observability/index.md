---
title: "云原生统一可观测体系建设实践"
description: "指标、日志、链路与统一告警的集成实践"
date: 2026-12-13
slug: cloud-native-observability
draft: false
categories: ["Observability"]
tags: ["VictoriaMetrics", "ELK", "SkyWalking", "SRE"]
---

## 01. 建设目标

建设覆盖 Kubernetes 基础设施、容器工作负载及微服务应用的可观测体系，将分散的数据查询入口整合到 YunOps。

## 02. 可观测性技术架构

| 方向 | 技术组件 |
| --- | --- |
| 指标 | Prometheus、VictoriaMetrics |
| 容器监控 | KubeDoor |
| 数据分析 | ClickHouse |
| 告警 | Alertmanager |
| 日志 | Elasticsearch、Kibana |
| 链路 | SkyWalking |
| 链路存储 | BanyanDB |
| 统一展示 | YunOps |

## 03. 指标与告警

YunOps 7.0.1 阶段完成 Alertmanager 接入，统一告警中心可展示告警。VictoriaMetrics 接入需考虑查询鉴权；不将待验证的授权配置写成已完成能力。

## 04. 日志分析

YunOps 5.4.4b 阶段开展容器 Current / Previous 日志查询、筛选去重及双模型诊断。7.0.2 阶段完成 Elasticsearch 只读 API Key、日志索引和字段查询验证；当时实验环境查询到约 1574 万条以上日志记录。该数字是历史查询快照，不代表持续吞吐量或生产规模。

## 05. 链路监控

部署 SkyWalking 10.4.0 与 BanyanDB，开展 GraphQL 健康检查、服务调用关系查询以及 RuoYi 网关和系统服务的链路接入。在 YunOps 中实现服务拓扑展示。

## 06. 故障诊断与恢复

结合容器日志、巡检数据及异常信息开展公有模型与私有模型协同诊断。针对 BanyanDB 与 SkyWalking OAP 的依赖关系，已完成阶段性自动化联动恢复验证。

可观测性数据用于辅助定位，不意味着所有异常都能自动修复。模型建议及自动化恢复动作仍需权限约束、执行审计及安全验证。

关联项目：[Go Operator](/p/kubernetes-operator/) · [YunOps](/p/yunops/)
