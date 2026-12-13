---
title: "DevOps 与 GitOps 持续交付体系"
description: "从代码仓库、镜像构建到声明式部署的工程实践"
date: 2026-12-13
slug: devops-gitops
draft: false
categories: ["DevOps"]
tags: ["Jenkins", "GitLab", "Argo CD", "GitOps"]
---

## 01. 建设目标

通过标准化持续交付流程降低人工发布成本，并提升交付过程的可追踪性。

## 02. CI/CD 技术链路

```text
GitLab → Jenkins → Build / Test / Quality Check
                        ↓
                  Container Registry
                        ↓
                    Kubernetes
```

## 03. 核心组件

| 组件 | 用途 |
| --- | --- |
| GitLab | 代码与版本管理 |
| Jenkins | 自动化构建与发布 |
| Nexus | 制品管理 |
| SonarQube | 代码质量检测 |
| 容器镜像仓库 | 镜像存储与交付 |
| Kubernetes | 应用运行与调度 |

## 04. YunOps 持续交付中心

通过 GitLab API 与 Jenkins API 接入统一运维平台，集中展示仓库、流水线及构建任务，并开展参数化构建和发布实践。已完成 GitLab、Jenkins 联动及镜像构建推送实践。

## 05. GitOps 与发布治理

基于 Argo CD 开展声明式部署，通过 Git 仓库管理应用期望状态。Argo Rollouts 用于探索渐进式发布、金丝雀与蓝绿发布机制。

CI 负责生成可交付制品，GitOps 控制器负责协调集群实际状态与声明式期望状态。生产回滚还需考虑数据库变更、配置兼容性与发布审批，不能仅依赖镜像版本回退。

## 06. DevSecOps

通过 SonarQube、DongTai IAST 等工具探索代码质量与应用安全治理。企业环境中的安全检测实践与个人实验室验证分别管理，不公开企业内部配置及检测数据。

## 07. 其他成果

已完成个人技术博客的 GitHub Actions 自动化构建及部署，作为另一项可公开展示的持续交付实践。

关联项目：[YunOps](/p/yunops/) · [GitHub Pages 自动化博客](/p/hugo-github-pages/)
