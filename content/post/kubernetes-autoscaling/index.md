---
title: "Kubernetes HPA 与 VPA 弹性伸缩实践"
description: "面向业务负载变化与容器资源治理的自动伸缩实验"
date: 2026-12-13
slug: kubernetes-autoscaling
draft: false
categories: ["Kubernetes"]
tags: ["HPA", "VPA", "Autoscaling", "SRE"]
---

## 01. 建设目标

验证 Kubernetes 自动弹性伸缩机制，探索业务负载变化与资源配置之间的关系。

## 02. HPA 水平扩缩容实验

Horizontal Pod Autoscaler 根据监控指标调整目标工作负载副本数量。

| 参数 | 实验配置 |
| --- | --- |
| 测试应用 | php-apache |
| 压测时长 | 600 秒 |
| 并发数 | 6 |
| 最大副本数 | 4 |

重点观察负载变化、CPU 使用率、Pod 副本数量及扩缩容事件。CPU 利用率型 HPA 依赖资源请求配置及可用的资源指标。

## 03. VPA 垂直资源调整实验

Vertical Pod Autoscaler 根据历史资源使用情况提供资源配置建议，并可根据更新模式调整工作负载资源请求。

| 参数 | 实验配置 |
| --- | --- |
| VPA 版本 | 1.5.1 |
| 受控资源值 | RequestsOnly |
| 最小资源 | 20m CPU / 32Mi |
| 最大资源 | 1000m CPU / 512Mi |

上述数值为实验配置，不代表最终生产资源推荐值。调整方式及是否需要重建 Pod 取决于 VPA 更新模式和集群能力。

## 04. 技术选型

| 组件 | 主要用途 |
| --- | --- |
| HPA | 应对业务流量变化，调整副本数 |
| VPA | 优化容器资源请求 |
| Cluster Autoscaler | 调整集群节点数量 |

当 HPA 使用 CPU 或内存利用率指标时，应避免 VPA 同时自动调整相同资源请求造成控制环路相互干扰。两者可以结合不同指标及合适的更新策略使用。

## 05. 实践总结

已开展 HPA、VPA 独立实验。生产策略需要结合业务负载、资源限制、稳定窗口与应用重启影响评估。Cluster Autoscaler 属于后续深入实践方向。当前不提供缺乏原始记录支持的峰值副本数或性能提升比例。
