---
title: "SRE 运维实践（六）：基于 APISIX Ingress 的 Kubernetes 多应用统一公网入口"
description: "以 Nginx Gateway、APISIX Gateway 和 APISIX Ingress Controller 为核心，梳理 Kubernetes 多应用公网入口、YunOps 前后端接入及分层故障排查。"
date: 2026-12-28
slug: "sre-practice-06-apisix-unified-ingress"
categories:
  - SRE 运维实践
tags:
  - Kubernetes
  - APISIX
  - Ingress
  - Nginx
  - Docker
  - YunOps
  - 网络架构
---

## 一、背景：统一入口不只是增加几条域名

在公网 DNS 和三级子域名规划完成后，下一步是让不同应用的请求真正到达正确的后端。

本篇聚焦入口转发和应用接入，不重复前两篇的 DNS 迁移、证书签发与续期细节：

- （四）介绍 acme.sh、AliDNS、Let's Encrypt 泛域名证书和 TLS 自动化。
- （五）介绍从本机 hosts、临时隧道迁移到公网 DNS 的域名架构变化。
- （六）介绍 Nginx Gateway、APISIX Gateway、Ingress 以及应用服务之间如何协作。

本次实验涉及两类应用入口：

1. Kubernetes 内的应用，由 APISIX Ingress Controller 管理路由。
2. 运行在 Ansible 主机上的 YunOps 前端与 FastAPI 后端，由 Docker Nginx Gateway 提供公网访问入口，再转发到宿主机上的前端服务。

这两类入口不能混为一谈。

## 二、目标架构与组件职责

### 2.1 组件职责

| 组件 | 职责 |
| --- | --- |
| 公网 DNS | 将应用域名解析到公网入口 |
| Nginx Gateway（Docker） | 接收公网 HTTP 请求，并将请求转发到对应入口 |
| Nginx Stream | 在采用四层透传的 HTTPS 方案中转发 TCP 流，不解析 HTTP 内容 |
| APISIX Gateway | 实际处理网关流量、TLS（按部署方式）、Host 和路由匹配 |
| APISIX Ingress Controller | 监听 Kubernetes Ingress/APISIX CRD，并将路由配置同步给 APISIX |
| Kubernetes Ingress | 声明域名、路径和后端 Service |
| Service / Pod | 承载实际应用 |

需要特别区分：

- Ingress 是 Kubernetes API 中的路由声明资源。
- Ingress Controller 是读取资源并配置网关的控制器。
- Gateway 才是实际处理数据流量的网关实例。

### 2.2 逻辑流量路径

Kubernetes 应用的 HTTP 访问路径：

```text
Browser
  |
  | http://app.yunjisuan.art
  v
Public DNS
  |
  v
Ansible public entry
  |
  v
Nginx Gateway (Docker)
  |
  v
APISIX Gateway NodePort
  |
  v
Host / Path route
  |
  v
Kubernetes Service
  |
  v
Pod
```

YunOps 的访问路径不同：

```text
Browser
  |
  v
yunops.yunjisuan.art
  |
  v
Public DNS
  |
  v
Nginx Gateway (Docker)
  |
  v
socat bridge
  |
  v
Host Vite frontend :8848
  |
  | /api/* via Vite proxy
  v
FastAPI / Uvicorn :8000
  |
  v
Kubernetes API and other integrations
```

这里的 socat 是为了打通 Docker bridge 网络与宿主机仅监听 loopback 的 Vite 服务，并不是 Kubernetes Ingress 的一部分。

## 三、APISIX Ingress：为 Kubernetes 应用增加公网入口

### 3.1 检查原有入口

先检查集群中的 Ingress：

```bash
kubectl get ingress -A
```

实验中保留了原有内部域名 Ingress，并为需要公网访问的应用增加独立的 `*-public` Ingress。这样可以避免直接覆盖旧入口，降低改动对原有实验环境的影响。

### 3.2 Argo CD 公网入口

本次新增的公网域名为：

```text
argo.yunjisuan.art
```

Ingress 的关键配置结构如下（示意，实际 Service 名称、端口及注解应以集群现存资源为准）：

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: argocd-public
  namespace: argocd
  annotations:
    k8s.apisix.apache.org/upstream-scheme: https
spec:
  ingressClassName: apisix
  rules:
    - host: argo.yunjisuan.art
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: argocd-server
                port:
                  number: 443
  tls:
    - hosts:
        - argo.yunjisuan.art
      secretName: yunops-wildcard-tls
```

关键点是上游协议：

```yaml
k8s.apisix.apache.org/upstream-scheme: https
```

Argo CD Server 的后端 Service 使用 HTTPS 端口时，网关上游协议也必须与实际服务协议匹配。否则可能出现网关到后端握手或协议错误。

TLS Secret 只是在 Ingress/APISIX TLS 配置中引用证书，不代表后端 Service 的协议会自动变成 HTTPS。

### 3.3 批量创建其他应用入口

实验中通过已有脚本 `create-public-ingress.sh` 批量创建公网 Ingress。实际执行覆盖了以下应用：

| 域名前缀 | Namespace / 应用 |
| --- | --- |
| ragflow | ai-platform / ragflow |
| minio | common / minio-console |
| minio-api | common / minio-api |
| sentinel | common / sentinel |
| kibana | kube-logging / kibana |
| kubedoor | kubedoor / kubedoor-web |
| grafana | kubedoor / Grafana |
| alertmanager | kubedoor / Alertmanager |
| vm | kubedoor / VictoriaMetrics |
| mall | mall / mall-admin-web |
| mall-app | mall / mall-app-web |
| nacos | nacos / nacos |
| nexus | nexus / nexus |
| rocketmq | rocketmq / rocketmq-dashboard |
| ruoyi | ruoyi / ruoyi-ui |
| monitor | ruoyi / ruoyi-monitor |
| skywalking | skywalking / skywalking-ui |
| sonar | sonarqube / sonarqube |
| dongtai | dongtai / dongtai-web |

执行方式示例：

```bash
create_ingress ai-platform ragflow ragflow ragflow 80

create_ingress common minio-console minio minio 9001
create_ingress common minio-api minio-api minio 9000
create_ingress common sentinel sentinel sentinel 8858
```

实验中还对已有 APISIXRoute 增加了 Rollouts 演示域名：

```bash
kubectl patch apisixroute rollouts-demo-route \
  -n rollouts-demo \
  --type=json \
  -p='[
    {
      "op":"add",
      "path":"/spec/http/0/match/hosts/-",
      "value":"rollouts.yunjisuan.art"
    }
  ]'
```

检查创建结果：

```bash
kubectl get ingress -A
```

批量创建只代表路由资源已经创建，不能代替逐个应用的功能验收。不同应用可能还存在登录、路径前缀、回调地址、WebSocket 或 API 访问策略等独立要求。

## 四、Nginx Docker Gateway：公网入口与 APISIX 的衔接

### 4.1 检查 Nginx 配置挂载

实验中确认 Nginx 配置目录通过 Docker volume 映射：

```bash
docker inspect nginx-gateway \
  --format '{{range .Mounts}}{{println .Source " --> " .Destination}}{{end}}'
```

输出中确认：

```text
/opt/nginx/conf.d --> /etc/nginx/conf.d
```

因此，宿主机修改 `/opt/nginx/conf.d` 后，需要在容器内执行配置检查和 reload。

### 4.2 APISIX HTTP 上游

Nginx 的 APISIX upstream 使用 Kubernetes 节点上的 HTTP NodePort。实验配置结构如下：

```nginx
upstream apisix_gateway {
    server 192.0.2.11:31130 max_fails=3 fail_timeout=10s;
    server 192.0.2.12:31130 max_fails=3 fail_timeout=10s;
    server 192.0.2.13:31130 max_fails=3 fail_timeout=10s;
}

server {
    listen 80;

    server_name
        apisix.lab.test
        *.apisix.lab.test
        *.yunjisuan.art;

    location / {
        proxy_pass http://apisix_gateway;

        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        proxy_connect_timeout 5s;
        proxy_read_timeout 60s;
        proxy_send_timeout 60s;
    }
}
```

示例中的节点地址使用文档专用保留地址，发布前应替换为实际节点地址。\n\n其中 `Host` 请求头非常关键。APISIX 需要根据请求的域名匹配对应路由。如果代理时没有保留原始 Host，可能导致请求落入默认路由或返回 404。

### 4.3 配置修改的安全步骤

修改 Nginx 配置时，先备份，再检查语法，最后 reload：

```bash
cd /opt/nginx/conf.d

BACKUP="/root/nginx-conf-backup-$(date +%Y%m%d-%H%M%S)"
cp -a /opt/nginx/conf.d "$BACKUP"

docker exec nginx-gateway nginx -t

# 只有检查通过后才 reload
docker exec nginx-gateway nginx -s reload
```

不要把 `nginx -s reload` 当作配置检查。必须先执行 `nginx -t`。

## 五、YunOps：Docker Nginx 到宿主机 Vite/FastAPI

这是本次实验中很有代表性的一段链路：YunOps 并不是 Kubernetes Ingress 后面的一个 Service，而是运行在 Ansible 主机上的独立进程和 Docker 前端容器。

### 5.1 确认进程和监听端口

```bash
ss -tulnp | grep -E ':(8848|8000|5678)\b'

ps -fp 2596
ps -fp 1327
```

实验中观察到：

- Vite 前端监听 `127.0.0.1:8848`。
- FastAPI/Uvicorn 后端监听 `127.0.0.1:8000`。
- Vite 的开发代理将 `/api` 转发到 `http://127.0.0.1:8000`。

Vite 配置中的代理结构：

```typescript
server: {
  port: VITE_PORT,
  host: "0.0.0.0",
  proxy: {
    "/api": {
      target: "http://127.0.0.1:8000",
      changeOrigin: true
    }
  }
}
```

注意：这里的 `127.0.0.1` 是 Vite 进程所在的网络命名空间。不能把 Docker 容器中的 `127.0.0.1` 理解为宿主机的 loopback。

### 5.2 Nginx 容器无法直接访问宿主机 loopback

最初在 Docker Nginx 中配置：

```nginx
proxy_pass http://127.0.0.1:8848;
```

这会让 Nginx 容器访问自己的 loopback，而不是宿主机上的 Vite。

随后检查容器网络：

```bash
docker inspect nginx-gateway \
  --format '{{range .NetworkSettings.Networks}}IP={{.IPAddress}} GATEWAY={{.Gateway}}{{end}}'
```

实验输出显示 Docker bridge 网关为 `172.17.0.1`。

但宿主机 Vite 只监听 `127.0.0.1:8848`，所以容器直接访问 `172.17.0.1:8848` 仍然失败。

### 5.3 使用 socat 建立受控转发

实验中通过 socat 在 Docker bridge 网关地址上建立转发：

```bash
cat > /etc/systemd/system/yunops-proxy.service <<'EOF'
[Unit]
Description=YunOps Vite Docker Bridge
After=network.target

[Service]
Type=simple
ExecStart=/usr/bin/socat TCP4-LISTEN:18848,bind=172.17.0.1,reuseaddr,fork TCP4:127.0.0.1:8848
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now yunops-proxy
```

这条链路变成：

```text
Nginx Docker
    |
    v
172.17.0.1:18848
    |
    v
socat
    |
    v
127.0.0.1:8848
    |
    v
Vite
```

这里的 `18848` 是桥接监听端口，不是 Vite 原始端口。

验证：

```bash
docker exec nginx-gateway \
  curl -sSI --connect-timeout 5 http://172.17.0.1:18848/
```

实验返回 `HTTP/1.1 200 OK`。

### 5.4 Vite Host 校验

通过代理访问时，Vite 收到的 Host 变成公网域名。开发服务器可能拒绝未允许的 Host。

在 `/root/yunops/frontend/vite.config.ts` 的 `server` 配置中加入：

```typescript
allowedHosts: ["yunops.yunjisuan.art"],
```

修改后重启前端容器，使 Vite 重新加载配置：

```bash
docker restart yunops-frontend-dev
```

随后检查容器日志，确认 Vite 已启动。

### 5.5 Nginx YunOps 虚拟主机

最终虚拟主机的关键配置：

```nginx
server {
    listen 80;
    server_name yunops.yunjisuan.art;

    client_max_body_size 100m;

    location / {
        proxy_pass http://172.17.0.1:18848;

        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";

        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
```

配置完成后：

```bash
docker exec nginx-gateway nginx -t
docker exec nginx-gateway nginx -s reload

curl -sSI --max-time 15 http://yunops.yunjisuan.art/
```

最终实验返回：

```text
HTTP/1.1 200 OK
Server: nginx/1.30.4
```

这说明公网请求已经通过 Nginx Gateway、socat 到达 Vite 首页。

注意：首页返回 200 并不等于所有 FastAPI 业务 API、认证和 Kubernetes 操作都已经完成端到端验收。实际生产验收还应继续检查浏览器 Network、`/api/health`、登录态和关键业务接口。

## 六、故障排查：从状态码定位网络层次

本次实验中出现过多种 HTTP 状态码。它们不能简单归结为“网站挂了”。

| 现象 | 可能层次 | 排查方向 |
| --- | --- | --- |
| 404 | Host/Path 路由或应用路径 | 检查 Nginx server_name、Ingress host/path、应用 context path |
| 401 | 身份认证 | 检查登录状态、Authorization 请求头 |
| 403 | 访问策略或应用拒绝 | 检查 Vite Host 校验、权限、上游策略 |
| 502 | 代理连接上游失败 | 检查 proxy_pass、端口监听、网络连通性 |
| 503 | 网关没有可用上游 | 检查 APISIX upstream、Service endpoints、Pod readiness |

### 6.1 先确认 DNS

```bash
dig +short yunops.yunjisuan.art
dig +short argo.yunjisuan.art
```

### 6.2 再确认 Nginx 入口

```bash
docker exec nginx-gateway nginx -t
docker logs --tail 50 nginx-gateway
```

### 6.3 再确认 Docker 到上游的连通性

```bash
docker exec nginx-gateway \
  curl -sSI --connect-timeout 5 http://172.17.0.1:18848/
```

### 6.4 最后检查 Kubernetes 路由和后端

```bash
kubectl get ingress -A
kubectl get svc -A
kubectl get endpointslices -A
kubectl get pods -A -o wide
```

建议按下面顺序排查：

```text
DNS
 |
 v
公网入口 / 安全组
 |
 v
Nginx Gateway
 |
 v
APISIX Gateway 或 socat
 |
 v
Ingress / Vite
 |
 v
Service / FastAPI
 |
 v
Pod / 业务逻辑
```

不要在没有证据时直接重启整个集群或所有网关组件。

## 七、验收记录与边界

本次实验可从历史终端记录确认的结果：

| 项目 | 结果 |
| --- | --- |
| 公网域名解析 | 通配符域名指向公网入口 |
| Argo CD 公网 HTTPS | `argo.yunjisuan.art` 返回 HTTP/2 200 |
| YunOps 公网 HTTP | `yunops.yunjisuan.art` 返回 HTTP/1.1 200 |
| YunOps Vite | 容器内经 bridge 转发返回 HTTP 200 |
| socat | systemd 服务启动成功 |
| 公网应用 Ingress | 批量创建命令返回 created |
| Rollouts 域名 | APISIXRoute patch 成功 |
| Nginx 配置 | `nginx -t` 检查成功 |

其他应用的 HTTP 测试中，曾观察到：

- RAGFlow、MinIO Console、Sentinel、Mall、Nexus、RocketMQ、RuoYi、SkyWalking、SonarQube、DongTai 返回 200。
- Kibana 返回 302，跳转登录页。
- Grafana 返回 301。
- Kubedoor、VictoriaMetrics、Monitor 返回 401。
- MinIO API 返回 403。
- Nacos 根路径曾返回 404，而 `/nacos/` 返回 200。

这些结果说明请求已经到达相应服务或网关，但不能全部视为应用功能验收通过。尤其是 401/403、重定向和路径差异，需要结合认证、应用配置和实际页面进一步验证。

## 八、总结：从域名可访问到入口架构可维护

这次实验最重要的成果，不是增加了多少个域名，而是逐步明确了不同入口组件的边界：

1. 公网 DNS 解决域名解析。
2. Nginx Gateway 承担公网入口和流量转发。
3. APISIX Gateway 承担 Kubernetes 应用流量处理。
4. APISIX Ingress Controller 将 Kubernetes 路由资源同步到网关。
5. Ingress/APISIXRoute 描述应用路由。
6. Service 和 Pod 承载实际业务。
7. YunOps 作为独立运行在 Ansible 主机上的前后端应用，通过 Nginx 和 socat 接入公网。

这次也暴露出一个重要的运维原则：

**公网入口必须验证完整调用链，不能只看首页是否返回 200。**

后续如果继续扩展应用，应将域名、Ingress、后端 Service、认证方式、路径前缀和健康检查纳入统一的入口清单，并逐个执行端到端验收。

> 本文为实验室技术实践记录。示例配置中保留了架构关键参数，具体生产部署应以当前集群资源和实际配置为准。
