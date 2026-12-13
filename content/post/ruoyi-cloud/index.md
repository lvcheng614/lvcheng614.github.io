---
title: "RuoYi-Cloud 云原生微服务部署实践"
description: "基于 Kubernetes 的微服务部署、GitOps 与链路追踪实践"
date: 2026-12-13
slug: ruoyi-cloud
draft: false
categories: ["Cloud Native"]
tags: ["Kubernetes", "RuoYi", "SkyWalking", "Argo CD"]
---

## 01. 项目建设目标

以 RuoYi-Cloud 微服务应用作为个人实验室的业务载体，验证云原生部署、服务治理、持续交付及可观测性体系。

## 02. 技术架构

| 层级 | 技术组件 |
| --- | --- |
| 容器编排 | Kubernetes、containerd |
| 微服务应用 | RuoYi-Cloud |
| 服务治理 | Nacos |
| 数据存储 | MySQL、Redis |
| 持续交付实验 | GitLab、Jenkins |
| GitOps | Argo CD |
| 链路追踪 | SkyWalking |

## 03. 建设内容

- 微服务应用容器化部署及 Deployment、Service 管理。
- 应用配置与基础依赖组件管理。
- 基于 Argo CD 的声明式应用部署实践。
- ruoyi-gateway、ruoyi-system 链路监控接入。
- 结合 YunOps 查询工作负载及运行状态。

## 04. 验证与故障排查方法

已开展微服务部署、GitOps 应用管理及 SkyWalking 链路接入实践。排查应用异常时，首先检查 Pod 就绪状态、事件和容器日志，再检查 Service、依赖服务及应用配置，最后结合链路拓扑缩小问题范围。

## 05. 后续实验

进一步开展业务链路压测、HPA 扩缩容及故障注入实验。尚未对端到端业务吞吐量、可用性或恢复时长给出量化结论。

关联项目：[YunOps 统一智能运维平台](/p/yunops/) · [个人实验室 2.0](/laboratory/)
