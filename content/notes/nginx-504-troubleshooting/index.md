---
title: "从 Nginx 504 理解链路式故障排查"
description: "区分故障报告者与故障发生者，优先排查高概率故障点。"
slug: "nginx-504-troubleshooting"
draft: false
categories: [运维技术]
tags: [Nginx, APISIX, Kubernetes, Docker, SRE, 故障排查]
---

## 一、故障现象

在双层网关架构中，访问 Kubernetes 内部应用返回 `504 Gateway Time-out`，而通过同一入口访问 Jenkins 却正常。

关键问题不是哪个组件的名字出现在错误页面上，而是谁生成了错误页面、它在报告哪一段链路的异常。

## 二、网络架构

```text
浏览器 → DNS → Docker Nginx Gateway
                    ├─ Jenkins
                    └─ APISIX → Service → Pod
```

Jenkins 由入口 Nginx 直接代理，不依赖 APISIX。集群应用则经过两层网关。因此，APISIX 不可用时，Jenkins 仍然可能正常访问。

## 三、区分故障报告者与故障发生者

```text
504 Gateway Time-out
nginx/1.x.x
```

如果确认错误页面由第一层 Nginx 生成，至少说明它能够接收请求并返回 HTTP 响应。此时优先排查上游连接，而不是盲目重启入口网关。

但这不意味着第一层 Nginx 的所有功能都正常：错误的代理地址、端口、超时配置同样可能造成 504。

错误页面底部的版本号可以辅助识别报告者，但可能被隐藏、修改，或者来自上游转发的错误页面。必须结合日志验证。

## 四、实际排查步骤

### 1. 检查入口监听与容器

```bash
ss -lntp | grep -E ':80 |:443 '
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Ports}}'
docker exec nginx-gateway nginx -v
```

### 2. 确认代理链路

```bash
docker exec nginx-gateway nginx -T 2>&1 | grep -nE 'listen|server_name|proxy_pass|upstream'
```

脱敏示例：

```nginx
upstream apisix_gateway {
    server 192.0.2.11:31130;
    server 192.0.2.12:31130;
}
server {
    listen 80;
    server_name *.gateway.example.com;
    location / {
        proxy_pass http://apisix_gateway;
        proxy_set_header Host $host;
        proxy_connect_timeout 5s;
        proxy_read_timeout 60s;
    }
}
```

示例地址为文档专用地址，实际排查时替换为真实环境参数。

### 3. 检查错误日志

```bash
docker logs --tail 100 nginx-gateway 2>&1
```

典型错误片段：

```text
connect() failed (111: Connection refused) while connecting to upstream
upstream timed out (110: Connection timed out) while connecting to upstream
```

这些信息表明入口网关连接上游失败或超时。结合 upstream 地址即可确定重点排查的链路。

### 4. 检查 APISIX 与 Kubernetes

```bash
kubectl get pods -n apisix -o wide
kubectl get svc -n apisix
kubectl get endpointslice -n apisix -l kubernetes.io/service-name=apisix-gateway
kubectl get nodes -o wide
```

实验中 APISIX Pod 处于 Pending 或 Terminating 状态，入口日志也记录了连接拒绝与超时。因此可以确认 APISIX 访问链路不可用；更深层的节点或调度根因仍需进一步检查。

### 5. 绕过 DNS 验证域名路由

```bash
curl -v --max-time 15 -H 'Host: argocd.gateway.example.com' http://127.0.0.1/
```

如果错误仍然出现，可进一步缩小故障范围。该命令应在入口服务器执行。

## 五、状态码与优先排查方向

| 现象 | 优先排查方向 |
| --- | --- |
| 域名无法解析 | DNS |
| Connection refused | 端口、监听进程 |
| Connection timed out | 网络、防火墙、安全组 |
| 401 | 身份认证 |
| 403 | 权限与访问策略 |
| 404 | 路由与资源路径 |
| 500 | 服务内部异常 |
| 502 | 网关与上游通信 |
| 503 | 服务可用性与后端端点 |
| 504 | 网关等待上游超时 |

状态码提供的是排查方向，而非最终根因。

## 六、理论可能性与实践优先级

实际排障不是逻辑穷举。入口能够返回错误页面，并且能够代理其他服务时，可以优先判断其基础代理能力仍然可用，重点检查异常路由对应的上游链路。如果上游正常，再回头检查入口配置。

**理论上保留所有可能性，实践中优先排查高概率故障点。**

## 七、从组件思维走向链路思维

```text
DNS → WAF → ELB/SLB → Nginx → APISIX/Ingress → Service → Pod → 业务程序 → 数据库
```

排障时依次回答：谁接收请求？谁返回错误？请求成功到达哪一层？下一层为什么没有响应？哪些日志可以验证判断？

| 组件式排障 | 链路式排障 |
| --- | --- |
| 看见谁报错就检查谁 | 区分报告者与故障发生者 |
| 逐个检查所有组件 | 根据证据缩小范围 |
| 怀疑所有可能性 | 优先检查高概率故障点 |
| 可能盲目重启 | 先定位，再处理 |

**报错的位置，不一定是故障发生的位置。** 运维排障的目标是以尽可能低的成本缩小故障范围，并通过证据验证最终判断。
