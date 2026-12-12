---
title: "Hugo + GitHub Pages 自动化博客建设实践"
description: "从 Rocky Linux 本地构建到 GitHub Actions 自动化发布的完整实践与故障排查"
date: 2026-12-12
slug: hugo-github-pages
draft: false
categories:
  - DevOps
  - CI/CD
tags:
  - Hugo
  - GitHub Actions
  - Linux
  - Git
  - Dart Sass
---

## 01. 建设目标

通过 Hugo 构建个人静态技术网站，
使用 GitHub 管理源码，
通过 GitHub Actions 实现自动化构建与发布。

## 02. 技术架构

开发节点负责文章编写、配置管理与本地预览。

GitHub Repository 负责源码管理。

GitHub Actions 负责持续集成与自动化发布。

GitHub Pages 负责公网静态网站托管。

## 03. 实验环境

| 组件 | 版本 |
| --- | --- |
| 操作系统 | Rocky Linux 9.6 |
| Git | 2.52.0 |
| Hugo | 0.172.1 |
| Stack | 4.0.4 |
| Dart Sass | 1.109.0 |

## 04. 故障一：GitHub 下载速度过慢

GitHub Release 下载过程中发生超时。

通过 curl 的断点续传功能继续下载，
避免重复传输已经下载的数据。

命令：

    curl -fL -C - URL -o package.tar.gz

## 05. 故障二：Node.js 版本不兼容

系统默认安装的 Node.js 16
无法运行本次安装的新版 npm Sass。

通过 Rocky Linux AppStream 模块切换，
将 Node.js 升级至 22。

    dnf module switch-to nodejs:22 -y

## 06. 故障三：Sass Embedded Protocol

普通 npm Sass 虽然可以正常返回版本号，
但无法满足 Hugo 的 Embedded 模式要求。

通过以下命令进行定位：

    sass --embedded </dev/null

最终改用 Dart Sass 官方独立发行包，
解决 Hugo 与 Sass 的通信问题。

## 07. 故障四：主题导航图标缺失

Hugo 已进入页面渲染阶段，
但导航栏引用了不存在的 SVG 图标。

通过替换为主题已有图标，
并补齐文章归档页面，完成本地构建。

## 08. SSH 安全认证

采用仓库级 Deploy Key，
为博客项目配置独立 SSH 密钥。

通过 Git 仓库局部配置指定专用私钥，
避免影响其他项目。

## 09. GitHub Actions 流水线

流水线包含两个阶段：

### Build

- Checkout 源码及主题子模块
- 安装固定版本 Hugo
- 安装官方 Dart Sass
- 构建静态网站
- 上传构建产物

### Deploy

- 获取构建产物
- 发布 GitHub Pages
- 提供 HTTPS 公网访问

## 10. 最终成果

首次本地完整构建生成 34 个页面，
构建耗时 123 ms，产物占用约 512 KB。

后续已完成 GitHub Pages 公网发布、
主题定制及项目作品展示页面建设。

## 11. 实践总结

静态网站可以将开发环境与生产托管环境解耦。

通过 Git 与 CI/CD 流水线，
将网站更新转化为可追踪、可复现的代码变更。

前期环境建设虽然遇到多个兼容性问题，
但自动化体系建立后，后续发布流程明显简化。
