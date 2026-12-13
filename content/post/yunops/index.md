---
title: "YunOps 统一智能运维平台"
description: "从云原生基础设施管理到智能诊断与自动化故障恢复的平台工程实践"
date: 2026-12-12
slug: yunops
draft: false
categories:
  - Platform Engineering
  - AIOps
tags:
  - Kubernetes
  - Go
  - Python
  - FastAPI
  - DevOps
  - SkyWalking
  - SRE
---

## 01. 项目概述

YunOps 是在个人云原生实验室中自主建设的统一智能运维平台，
围绕基础设施管理、持续交付、可观测性、智能诊断与自动化故障恢复展开。

项目旨在探索传统运维向平台工程、SRE 和 AI Infra 演进的技术路径。

## 02. 项目建设背景

传统运维体系通常包含大量独立的基础设施及管理组件。

发布系统、监控系统、日志平台、链路追踪系统之间相互独立，
运维人员需要在多个系统之间切换，完成故障分析与日常管理。

YunOps 尝试通过统一门户和 API 集成，
降低跨系统操作成本，逐步形成自动化运维体系。

## 03. 总体技术架构

![YunOps 平台总体架构](architecture.svg)

平台采用前后端分离架构，通过统一服务层接入
Kubernetes、CI/CD、可观测性及 AI 模型服务。

自动化恢复模块采用 Go 与 Python 实现，
在独立常驻管理节点上保存关键配置与期望状态，
降低临时计算节点回收对管理平台的影响。

## 04. 核心技术栈

| 技术领域 | 技术组件 |
| --- | --- |
| 前端开发 | Vue 3、TypeScript、Element Plus |
| 后端开发 | Python、FastAPI |
| 云原生基础设施 | Kubernetes、Docker |
| 运维开发 | Go、Python、Shell |
| 持续交付 | GitLab、Jenkins |
| GitOps 实验 | Argo CD、Argo Rollouts |
| 自动化管理 | Ansible |
| 指标监控 | VictoriaMetrics、Prometheus |
| 告警管理 | Alertmanager |
| 日志分析 | Elasticsearch |
| 链路追踪 | SkyWalking、BanyanDB |
| AI 模型 | Ollama、DeepSeek API |
| 自动化恢复 | Go、Kubernetes API |

## 05. Kubernetes 资源管理

通过 Kubernetes API 获取集群资源与工作负载状态。

主要建设方向：

- 集群资源统一查询
- Namespace 管理
- Deployment 状态采集
- Pod 与容器运行状态分析
- 容器日志查询
- 资源异常识别

## 06. CI/CD 持续交付中心

整合 GitLab、Jenkins 与容器镜像构建流程，
通过统一平台提供持续交付操作入口。

已开展的实践包括：

- GitLab 与 Jenkins 联动
- 容器镜像构建及推送
- 参数化发布
- 发布记录管理
- 发布与回滚实验

## 07. 可观测中心

围绕指标、日志、链路三个方向开展统一可观测性建设。

### 指标与告警

- VictoriaMetrics 指标查询
- Prometheus 监控集成
- Alertmanager 告警接入
- 统一告警展示

### 日志分析

- Elasticsearch API 集成
- 日志索引查询
- Kubernetes 容器日志获取
- Current 与 Previous 容器日志分析

### 链路监控

- SkyWalking GraphQL API 集成
- 服务调用关系查询
- 微服务拓扑可视化
- 链路监控数据展示

## 08. 双模型 AI 智能诊断

探索本地模型与公有模型 API 的协作机制。

通过采集容器日志、资源状态及故障上下文，
实现 AI 辅助分析与诊断建议生成。

建设目标是在降低模型调用成本的同时，
提高故障分析效率。

目前已开展模型接入及诊断流程实验，
双模型协作效果仍需进一步量化评估。

## 09. Go 自动化故障恢复

基于 Go 与 Kubernetes API，
开展工作负载状态监测及依赖组件联动恢复实验。

主要建设内容：

- Kubernetes 资源状态采集
- Deployment 与 Pod 状态识别
- 依赖组件恢复策略
- 期望状态持久化
- 本地历史记录归档
- Python Supervisor 与常驻服务管理

已完成 SkyWalking 与 BanyanDB 的阶段性联动恢复验证。

完整恢复闭环、长期运行及生产级高可用仍需进一步验证。

## 10. 技术难点与解决方案

| 技术难点 | 解决思路 |
| --- | --- |
| 多系统操作入口分散 | 统一门户及 API 集成 |
| 日志与监控数据分散 | 集中查询和故障上下文采集 |
| AI 模型调用成本 | 探索双模型协作机制 |
| 临时节点可能被回收 | 独立管理节点与持久化状态 |
| 微服务依赖关系复杂 | 链路拓扑与组件联动实验 |
| 重复故障处理 | Go 自动化恢复机制 |

## 11. 阶段性建设成果

| 模块 | 当前状态 |
| --- | --- |
| CI/CD 发布中心 | 已开展功能验证 |
| 容器日志分析 | 已验证 |
| 双模型 AI 诊断 | 基础流程已跑通 |
| Alertmanager 告警集成 | 已验证 |
| Elasticsearch 日志查询 | 已验证 |
| SkyWalking 链路拓扑 | 已验证 |
| 依赖组件联动恢复 | 阶段性验证 |
| 自动化恢复常驻服务 | 初步验证 |
| 完整无人值守恢复闭环 | 持续测试 |

## 12. 后续建设方向

- 完善自动化故障恢复闭环
- 优化 AI 诊断准确率及调用成本
- 建设智能运维 Agent
- 探索 GPU 基础设施管理
- 完善平台审计及权限管理
- 提升平台产品化能力

---

本项目为个人技术实验与平台工程实践，
不包含企业生产环境数据及内部业务资料。


## 13. 平台运行界面展示

以下为 YunOps 在个人实验室中的实际运行界面，
展示统一运维、持续交付、智能诊断、可观测性及故障恢复能力。

### 13.1 统一运维门户

![统一运维门户](screenshots/01-dashboard.png)

### 13.2 CI/CD 持续交付中心

![CI/CD 持续交付中心](screenshots/02-cicd.png)

### 13.3 AI 智能诊断中心

![AI 智能诊断中心](screenshots/03-ai-diagnosis.png)

### 13.4 统一可观测中心

![统一可观测中心](screenshots/04-observability.png)

### 13.5 SkyWalking 链路拓扑

![SkyWalking 链路拓扑](screenshots/05-skywalking.png)

### 13.6 Go Operator 故障恢复

![Go Operator 故障恢复](screenshots/06-operator.png)

