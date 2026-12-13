---
title: "Markdown 博客编写与 GitHub Actions 自动化发布"
date: 2026-12-13
draft: false
---

## 学习目标

在已有博客软件环境中编写技术文章、管理图片和版本，通过 GitHub Actions 自动构建并发布到 GitHub Pages。

## 文章组织

```text
content/post/<slug>/
  index.md
  screenshots/
```

Markdown 文件头部的 front matter 描述标题、日期、标签与分类；正文记录背景、操作、结果和后续问题。图片可以与文章保存在同一个 page bundle。

## 发布链路

```text
Markdown / 图片 / 配置
        ↓ git push
GitHub Repository
        ↓ push event
GitHub Actions Runner
        ↓ Hugo build
GitHub Pages
        ↓ HTTPS
浏览器访问
```

GitHub Actions 可直接监听仓库 push 事件，不必额外配置外部 Jenkins Webhook。博客源码与线上静态网站解耦。

## 实践记录

- 使用 SSH 公钥认证从 Windows 上传图片，避免重复输入服务器密码。
- 修正三张图片扩展名前多余的空格，保留六张真实运行截图。
- 本地执行 `hugo --minify`，检查 Git 变更后提交并推送。
- v1.2.0 新增六篇技术文章，项目卡片由四个增至十个。
- 本次本地构建报告 117 个页面、163 ms；线上十张项目卡片已在浏览器看到。构建页面数包含标签、分类等页面，不等于文章数量。

```bash
hugo --minify
git status --short
git add content/
git diff --cached --stat
git commit -m "docs: update technical notes"
git push origin main
```

## 踩坑：本地成功不等于上线成功

本地构建后，公网页面一度仍显示原有四张卡片。推送后 GitHub Actions 开始执行，随后浏览器显示十张卡片。验收时应分别检查源码、构建、部署和访问结果，而不是只看本地 Hugo 输出。

Hugo 对主题 `.Params.description` 给出了废弃警告，本次未影响构建，后续可以在维护窗口处理。

## 今日理解

这套流程与 CI/CD 工作类似：提交触发流水线，Runner 执行任务，构建产物发布。GitHub Pages 是静态网站托管，不是长期运行容器或 Kubernetes 业务的计算环境。

涉及公网发布的内容先脱敏；私人笔记不能提交到公开仓库。
