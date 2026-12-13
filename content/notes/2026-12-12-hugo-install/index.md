---
title: "Hugo 博客软件部署与运行环境建设"
date: 2026-12-12
draft: false
---

## 学习目标

在 Rocky Linux 上搭建静态博客的开发与构建环境，了解 Hugo、主题、Node.js、Sass 之间的关系。这里的 Hugo 是静态网站生成器，不是长期运行的 Web 应用服务。

## 环境与分工

| 组件 | 本次记录 | 作用 |
| --- | --- | --- |
| Rocky Linux | 9.6 | 构建环境 |
| Git | 2.52.0 | 版本管理 |
| Hugo | 0.172.1 | 将 Markdown 和模板生成 HTML |
| Stack | 4.0.4 | 页面主题 |
| Node.js | 16 升级至 22 | JavaScript/npm 工具环境 |
| Dart Sass | 1.109.0 | SCSS 样式构建 |

## 实际遇到的问题

### 1. 下载超时

GitHub Release 下载曾发生超时。使用 curl 断点续传，避免从头下载。

```bash
# URL 和文件名按实际下载目标替换
curl -fL -C - "$URL" -o package.tar.gz
```

### 2. Node.js 版本不兼容

旧版 Node.js 无法运行当时安装的新版 npm Sass。本次通过 AppStream 切换 Node.js 22。

```bash
dnf module switch-to nodejs:22 -y
node -v
```

这是当时 Rocky Linux 环境的操作记录，并非所有发行版通用命令。

### 3. Sass Embedded 协议

`sass --version` 正常不代表可以满足 Hugo 的 Embedded 模式。定位时检查 `sass --embedded`，最终使用 Dart Sass 官方独立发行包解决兼容问题。

```bash
sass --version
sass --embedded </dev/null
hugo version
hugo --minify
```

### 4. 主题图标缺失

主题导航引用了不存在的 SVG 图标，导致页面渲染失败。换用主题已有图标、补齐归档页面后构建通过。

## 验证结果

历史记录：首次完整本地构建生成 34 个页面，耗时约 123 ms，构建产物约 512 KB。这是一次构建结果，不是长期性能指标。

## 今日理解

Hugo 负责生成静态资源，主题提供布局和样式，Git 管理源码；正式网站不要求实验室长期运行 Hugo 服务。

原有完整总结：[Hugo + GitHub Pages 自动化博客建设实践](/p/hugo-github-pages/)。
