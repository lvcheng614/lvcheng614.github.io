#!/usr/bin/env python3
"""Tech Notes incremental installer and authoring utility. Python 3.8+."""
import argparse, datetime, json, os, re, sys
from pathlib import Path

ROOT = Path('/root/blog/lvcheng614.github.io')
PRIVATE = Path('/root/private-tech-notes')
BEGIN = '# BEGIN TECH NOTES MENU (managed)'
END = '# END TECH NOTES MENU (managed)'
MENU = '''# BEGIN TECH NOTES MENU (managed)
[[main]]
    identifier = "tech-notes"
    name = "技术随笔"
    url = "/notes/"
    weight = 35
    [main.params]
        icon = "archives"
# END TECH NOTES MENU (managed)
'''
INDEX = '''---
title: "技术随笔"
description: "日常学习、部署实践、故障排查与知识沉淀。公开内容均为脱敏记录；私人笔记独立保存。"
---
'''
LAYOUT = '''{{ define "main" }}
<header><div class="section-card"><div class="section-details">
<h1 class="section-term">{{ .Title }}</h1>
<h2 class="section-description">{{ .Description }}</h2>
<p>按月份展开或收起技术记录。折叠仅影响显示，不代表访问权限。</p>
</div></div></header>
{{ range .RegularPages.ByDate.Reverse.GroupByDate "2006-01" }}
<details open style="margin: 1.2rem 0;">
<summary style="cursor:pointer; font-weight:600; padding:1rem 0;">{{ .Key }} · {{ len .Pages }} 篇</summary>
<section class="article-list--compact">
{{ range .Pages }}{{ partial "article-list/compact" . }}{{ end }}
</section>
</details>
{{ end }}
{{ partialCached "footer/footer" . }}
{{ end }}
{{ define "right-sidebar" }}{{ end }}
'''
POSTS = [
('2026-12-12-hugo-install', 'Hugo 博客软件部署与运行环境建设', '2026-12-12', '''## 学习目标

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

原有完整总结：[Hugo + GitHub Pages 自动化博客建设实践](/p/hugo-github-pages/)。'''),
('2026-12-13-blog-writing-cicd', 'Markdown 博客编写与 GitHub Actions 自动化发布', '2026-12-13', '''## 学习目标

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

涉及公网发布的内容先脱敏；私人笔记不能提交到公开仓库。'''),
('2026-12-13-yunops-network', 'YunOps 网络架构、SSH 隧道与公网域名接入排查', '2026-12-13', '''## 学习目标

理解 DNS、SSH 本地端口转发、Nginx、APISIX、宿主机监听地址和应用服务之间的关系，记录公网演示接入遇到的两个独立问题。本文省略实际域名、地址、容器镜像仓库及凭证。

## 原有访问链路

```text
本地浏览器 → 127.0.0.1:8848
                 ↓ SSH 本地端口转发
管理服务器 → 127.0.0.1:8848（前端）
管理服务器 → 127.0.0.1:8000（FastAPI）
```

```bash
ssh -N -L 8848:127.0.0.1:8848 user@SERVER
```

SSH 客户端在本地建立监听，经加密连接由远端 SSH 服务访问目标地址。直接访问本地端口不需要 hosts 文件；自定义内部域名的解析是另一件事。前端到后端的精确代理配置仍需核实。

## 公网访问链路（当前排查）

```text
浏览器 → DNS 解析 → 云服务商接入/备案检查
                         ↓
                  Nginx 容器 80/443
                         ↓
                  APISIX 网关路由
                         ↓
                  目标服务（待配置）
```

DNS 返回 IP 地址，不负责传输后续 HTTP 请求。公网域名解析正常不代表应用访问一定正常。

## 实际排查结果

| 检查 | 观察结果 | 判断 |
| --- | --- | --- |
| nslookup | A 记录返回预期公网地址 | DNS 正常 |
| 公网 HTTP | 403，响应含 Non-compliance ICP Filing | 备案接入拦截 |
| Nginx 容器 | 80/443 对外监听 | 网关入口存在 |
| 前端 loopback | HTTP 200 | 前端在线 |
| 后端根路径 | Uvicorn HTTP 404 | 服务在线；根路径未匹配，不能证明全部 API 正常 |
| 本地 Host 路由测试 | 404 Route Not Found | 网关未匹配该域名路由 |

## 排查命令（示例）

```bash
nslookup DEMO_DOMAIN
curl -i http://DEMO_DOMAIN/
ss -lntp
curl -I http://127.0.0.1:8848
curl -I http://127.0.0.1:8000
curl -i -H 'Host: DEMO_DOMAIN' http://127.0.0.1:80/
```

## 技术知识点

1. 403 与 404 是两个独立问题：公网请求可能先被接入规则拦截，服务器内部请求则可能到达网关但没有匹配路由。
2. HTTP Host 参与虚拟主机及网关路由匹配。
3. Docker bridge 容器的 127.0.0.1 通常指向容器自身；宿主机 loopback 不等于容器 loopback。具体网络模式需要检查。
4. `ss`、`curl`、DNS 查询和容器配置检查可以按层隔离故障。

## 下一步与当前状态

公网演示尚未上线。后续需核实备案条件、容器网络模式和 Nginx/APISIX 路由；设计 HTTPS 和独立只读演示环境。真实管理平台及操作凭证保持私有，不直接开放公网。

状态：已完成初步故障定位，修复及公网验收待完成。''')]

def fm(title, date, body):
    return '---\n'+ 'title: '+json.dumps(title,ensure_ascii=False)+'\ndate: '+date+'\ndraft: false\n---\n\n'+body.strip()+'\n'

def safe_write(p, data):
    if p.exists():
        if p.read_text(encoding='utf-8') == data:
            print('KEEP:', p); return
        raise SystemExit('STOP: existing file differs: '+str(p))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data,encoding='utf-8'); print('CREATE:',p)

def set_menu(root, enabled):
    p=root/'config/_default/menu.toml'
    s=p.read_text(encoding='utf-8')
    if s.count(BEGIN)!=s.count(END) or s.count(BEGIN)>1: raise SystemExit('STOP: invalid menu markers')
    s2=re.sub(re.escape(BEGIN)+r'.*?'+re.escape(END)+r'\n?', '',s, flags=re.S)
    if re.search(r'identifier\s*=\s*["\']tech-notes["\']',s2): raise SystemExit('STOP: unmanaged notes menu exists')
    if enabled: s2=s2.rstrip()+'\n\n'+MENU
    if s2!=s: p.write_text(s2,encoding='utf-8')
    print('MENU:', 'on' if enabled else 'off', '(navigation only; public notes remain public)')

def private_dir(root, p):
    p=p.resolve(); root=root.resolve()
    if p==root or root in p.parents or p in root.parents: raise SystemExit('STOP: private directory must be separate from repo')
    p.mkdir(mode=0o700,parents=True,exist_ok=True); p.chmod(0o700)
    return p

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--root',type=Path,default=ROOT); ap.add_argument('--private-dir',type=Path,default=PRIVATE)
    sub=ap.add_subparsers(dest='cmd'); sub.add_parser('install'); menu=sub.add_parser('menu'); menu.add_argument('state',choices=['on','off'])
    new=sub.add_parser('new'); new.add_argument('scope',choices=['public','private']); new.add_argument('slug'); new.add_argument('title')
    a=ap.parse_args(); root=a.root.resolve()
    if not (root/'config/_default/menu.toml').is_file() or not (root/'content/post').is_dir(): raise SystemExit('STOP: expected Hugo repo not found')
    if a.cmd in (None,'install'):
        targets={root/'content/notes/_index.md':INDEX,root/'layouts/notes/section.html':LAYOUT}
        targets.update({root/'content/notes'/slug/'index.md':fm(title,date,body) for slug,title,date,body in POSTS})
        for p,d in targets.items():
            if p.exists() and p.read_text(encoding='utf-8')!=d: raise SystemExit('STOP: existing file differs: '+str(p))
        private_dir(root,a.private_dir)
        set_menu(root,True)
        for p,d in targets.items(): safe_write(p,d)
        # Install reusable command outside content; this script contains only public-safe templates.
        dest=root/'scripts/notesctl.py'; src=Path(__file__).read_text(encoding='utf-8')
        safe_write(dest,src)
        print('SUCCESS. No Git commit/push. Private notes:',a.private_dir)
    elif a.cmd=='menu': set_menu(root,a.state=='on')
    else:
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,100}',a.slug): raise SystemExit('STOP: slug must use lowercase letters, numbers and hyphens')
        date=datetime.date.today().isoformat(); stem=date+'-'+a.slug
        body='## 学习目标\n\n## 操作与原理\n\n## 验证结果\n\n## 踩坑记录\n\n## 后续事项\n'
        if a.scope=='private':
            p=private_dir(root,a.private_dir)/(stem+'.md'); os.umask(0o077)
            safe_write(p,'# '+a.title+'\n\n日期：'+date+'\n\n'+body); p.chmod(0o600)
        else:
            p=root/'content/notes'/stem/'index.md'; safe_write(p,fm(a.title,date,body))
        print('EDIT:',p)
if __name__=='__main__': main()
