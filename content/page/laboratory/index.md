---
title: "个人实验室 2.0"
slug: laboratory
layout: page
readingTime: false
---

## 01. 实验室建设目标

建设一套完整的云原生技术实验环境，
覆盖基础设施、应用部署、持续交付、可观测性、
平台工程与智能化运维。

通过真实部署、业务联调与故障实验，
探索企业级运维体系的建设方法。

## 02. 实验室演进历程

| 阶段 | 建设方向 |
| --- | --- |
| 实验室 1.0 | 基础设施、容器、中间件与 CI/CD |
| 实验室 2.0 | GitOps、可观测性、统一运维与自动化 |
| 实验室 3.0 | 平台产品化、Operator 深化与 AI Infra |

目前处于 2.0 阶段收尾及 3.0 规划阶段。

## 03. 云原生基础设施

- Kubernetes
- Docker
- APISIX
- Ansible
- Terraform
- 云网络与负载均衡

## 04. 持续交付体系

- GitLab
- Jenkins
- Nexus
- SonarQube
- 容器镜像仓库

## 05. GitOps 与发布治理

- Argo CD
- Argo Rollouts
- 声明式应用部署
- 渐进式发布实验
- 应用版本管理

## 06. 业务应用实验

### RuoYi Cloud

微服务应用部署、服务治理与链路监控实验。

### Mall Swarm

电商微服务架构、组件集成及业务环境部署实验。

## 07. 数据库与中间件

| 组件 | 实验方向 |
| --- | --- |
| MySQL | 数据库管理与高可用 |
| Redis | 主从复制与哨兵 |
| RocketMQ | 消息服务 |
| Nacos | 服务发现与配置管理 |
| BanyanDB | 链路监控数据存储 |

## 08. 可观测性体系

- Prometheus 指标监控
- Alertmanager 告警管理
- VictoriaMetrics 时序数据
- KubeDoor 容器监控
- Elasticsearch 日志分析
- SkyWalking 链路追踪

## 09. 平台工程与智能运维

### YunOps

[查看统一智能运维平台](/p/yunops/)

### Go Operator

[查看自动化故障恢复实验](/p/kubernetes-operator/)

### AI Infra

[查看大模型基础设施探索](/p/ai-infra/)

## 10. 实验环境恢复策略

实验环境部分计算节点采用抢占式云实例。

通过独立常驻管理节点、镜像、自动化脚本及配置持久化，
降低计算节点释放与重新购买带来的恢复成本。

自动化恢复能力仍在持续完善和验证。

## 11. 后续规划

- YunOps 前端产品化
- 自动化故障恢复闭环
- Kubernetes 故障注入
- HPA 与 VPA 深化实验
- 业务链路压测
- GPU 调度与大模型推理服务
- 智能运维 Agent

## 12. 专项技术实践

- [RuoYi-Cloud 云原生微服务部署实践](/p/ruoyi-cloud/)
- [Mall-Swarm 电商微服务云原生实践](/p/mall-swarm/)
- [Kubernetes HPA 与 VPA 弹性伸缩实践](/p/kubernetes-autoscaling/)
- [DevOps 与 GitOps 持续交付体系](/p/devops-gitops/)
- [云原生统一可观测体系建设实践](/p/cloud-native-observability/)
- [IaC 基础设施自动化与抢占式实例恢复](/p/infrastructure-as-code/)
