---
title: "个人实验室 2.0：dnsmasq、Nginx 四七层转发与 APISIX 网络架构实战"
date: 2026-12-13T18:46:57+08:00
description: "从实际 DNS 查询、Nginx 配置和 Kubernetes Ingress 出发，拆解四类访问链路、TLS 透传及 SSH 本地端口转发。"
draft: false
tags: [DNS, DHCP, dnsmasq, Docker, Nginx, APISIX, Kubernetes, SSH, 网络]
---

## 1. 学习背景与目标

今天没有新增网络组件，而是对个人实验室 2.0 的现有网络进行一次逆向梳理。通过 `ss`、`dig`、`curl`、`docker inspect`、`nginx -T` 和 `kubectl`，把原来能用但没有完全理解的访问路径拆开，确认各个组件的职责。

实验日期：2026-12-13。本文只讨论原有 Hosts / 内网 DNS / SSH 隧道访问方式，不涉及公网 DNS 或域名备案方案。

**脱敏说明：** 为适合公开技术博客，公网入口使用文档示例地址 `203.0.113.10`，私网统一替换为 `10.20.30.x`，保留原有主机末位、端口、域名和路由关系。ClusterIP、上游 DNS 地址、镜像仓库及请求 ID 不公开。下列地址不是可直接访问的实际环境地址；复现实验时应替换为自己的实际值。配置与日志为实际记录的节选或脱敏整理，并非完整配置备份。

<!-- lab-network-dhcp-v2 -->

### 四种网络链路总览

| 链路 | 访问路径 | 核心技术 |
|---|---|---|
| ① Windows 访问 Pod | Hosts → Nginx → APISIX → Service → Pod | 多级网关、四七层转发 |
| ② Windows 访问 Jenkins | Hosts → Nginx → Jenkins | 七层反向代理 |
| ③ Jenkins 访问 GitLab | DHCP 下发网络参数；Docker DNS → dnsmasq 解析；Nginx → GitLab | DHCP、NetworkManager、Docker DNS、Docker Bridge、内网 DNS、反向代理 |
| ④ Windows 访问 YunOps | SSH Tunnel → YunOps | SSH 本地端口转发 |

注：表格为逻辑总览。DNS 查询与 HTTP 请求独立；DHCP 属于网络初始化，不是 HTTP 转发节点。Service 与 Pod 为逻辑关系，APISIX 可能直接访问 Endpoint。

## 2. 基础环境与组件职责

| 节点 | 脱敏私网地址 | 职责 |
| --- | --- | --- |
| ansible | 10.20.30.160 | Nginx、dnsmasq、sshd、YunOps、Ollama |
| master01 | 10.20.30.161 | Kubernetes control plane、NodePort 入口 |
| node01 | 10.20.30.162 | Kubernetes worker |
| node02 | 10.20.30.163 | Kubernetes worker |
| gitlab | 10.20.30.180 | GitLab HTTP 服务 |
| jenkins | 10.20.30.181 | Jenkins HTTP 服务 |

Kubernetes v1.33.13，节点为 Rocky Linux 9.6，容器运行时 containerd 1.7.27。Nginx 1.30.4 运行在 Docker bridge 网络中；宿主机 80、443 端口映射至容器。dnsmasq 2.85 在宿主机运行。

| 组件 | 职责 |
| --- | --- |
| Windows Hosts | 笔记本静态域名解析，返回公网入口 IP |
| DHCP | 自动下发 IP、掩码、网关及 DNS（Jenkins 已实测） |
| NetworkManager | 管理主机网络配置及 DNS |
| Docker Embedded DNS | 容器内置 DNS，127.0.0.11，使用宿主机上游配置 |
| Docker Bridge | 容器与宿主机网络通信 |
| dnsmasq | Linux 内网客户端 DNS 解析、转发及缓存 |
| Nginx HTTP | 七层虚拟主机匹配、反向代理、HTTP upstream 负载均衡 |
| Nginx Stream | 四层 TCP 代理，将 TLS 数据透传至 APISIX |
| APISIX Gateway | Kubernetes 业务域名、URI 匹配与后端转发 |
| APISIX Ingress Controller | 根据 Ingress / ApisixRoute 等资源配置网关；不处于每次 HTTP 请求的数据路径中 |
| CoreDNS | Kubernetes 服务发现及其他域名转发 |
| sshd | SSH 加密连接与本地端口转发的远端出口 |

## 3. 整体网络架构（ASCII）

图中实线为业务连接，DNS 解析单独画在旁边；不是业务数据必须穿过 DNS 服务。Jenkins DHCP 租约确认其所在子网为 /24（脱敏后 10.20.30.0/24）；整个 VPC CIDR 与 CNI 类型仍未核实。

```text
+-----------------------------------------------------------+
| Windows Laptop                                            |
| Browser                          SSH Client               |
| Hosts: lab domains -> 203.0.113.10                         |
+-------------+---------------------------+-----------------+
              | TCP 80 / 443              | TCP 22
              |                           |
==============|===========================|==================
              v                           v
+-----------------------------------------------------------+
| Ansible Server (.160)                                     |
|                                                           |
| +-----------------------+  +---------------------------+  |
| | Docker: nginx-gateway |  | sshd :22                  |  |
| | HTTP :80 / TCP :443   |  +-------------+-------------+  |
| +-----------+-----------+                |                |
|             |                            v                |
|             |              YunOps Frontend 127.0.0.1:8848 |
|             |              FastAPI Backend 127.0.0.1:8000 |
|             |              Ollama          127.0.0.1:11434|
|             |                                             |
|             |              dnsmasq 127.0.0.1 / .160 :53  |
+-------------+----------------------------+----------------+
              |                            ^ DNS queries
==============|============================|=================
              | VPC Private Network        | from clients
    +---------+---------+----------+       |
    |                   |          |       |
    v                   v          v       |
 GitLab .180        Jenkins .181   K8s NodePort
 :80                :8080          HTTP :31130
                                   TLS  :31443
                                       |
                                       v
                                 APISIX Gateway Pod
                                       |
                                 Host / URI routes
                                       |
                           +-----------+-----------+
                           |           |           |
                        RuoYi        Mall        Rancher
                        Service     Service      Service
                           |           |           |
                          Pod         Pod         Pod

 K8s control plane: master01 .161
 K8s workers: node01 .162 / node02 .163
 CoreDNS: cluster.local service discovery + DNS forwarding
```

业务 Service 与 Pod 的关系在图中是逻辑关系；APISIX 实际可能按配置直接访问 Service 的后端 Endpoint，而不是必然先访问 Service ClusterIP。NodePort 到网关 Pod 的实际转发由 Kubernetes 数据平面实现。

## 4. DNS 解析体系：Hosts、dnsmasq、CoreDNS

### 4.1 Windows Hosts 与内网 DNS

Windows Hosts 中，每个实验域名单独配置到公网入口 IP，例如：

```text
203.0.113.10 jenkins.lab.local
203.0.113.10 jenkins2.lab.local
203.0.113.10 cicd.lab.local
203.0.113.10 app.lab.local
203.0.113.10 gitlab.lab.local
203.0.113.10 apisix.lab.test
203.0.113.10 nexus.apisix.lab.test
203.0.113.10 ruoyi.apisix.lab.test
203.0.113.10 mall.apisix.lab.test
203.0.113.10 rancher.apisix.lab.test
```

Hosts 不支持通配符；其余业务需要逐条添加。Linux 内部则使用 dnsmasq 将相同域名解析到 Ansible 私网地址。效果类似分离式 DNS（Split-horizon DNS），但外侧实际上采用 Hosts，而非一套独立的 DNS 服务器。

```text
 Windows Hosts                    Linux DNS Client
       |                                  |
       | local lookup                     | DNS query :53
       v                                  v
 203.0.113.10                     dnsmasq (.160)
       |                                  |
       | HTTP/TLS                         | DNS reply: .160
       |                                  v
       |                            Linux DNS Client
       |                                  |
       |                                  | HTTP to .160
       +-------------> Nginx <------------+
```

### 4.2 dnsmasq 实际配置

主配置 `/etc/dnsmasq.conf` 节选：

```ini
user=dnsmasq
group=dnsmasq
interface=lo
bind-interfaces
conf-dir=/etc/dnsmasq.d,.rpmnew,.rpmsave,.rpmorig
```

`/etc/dnsmasq.d/lab.conf`（脱敏）：

```ini
listen-address=127.0.0.1,10.20.30.160
bind-interfaces
address=/jenkins.lab.local/10.20.30.160
address=/jenkins2.lab.local/10.20.30.160
address=/cicd.lab.local/10.20.30.160
address=/app.lab.local/10.20.30.160
address=/gitlab.lab.local/10.20.30.160
host-record=apisix.lab.test,10.20.30.160
cname=nexus.apisix.lab.test,apisix.lab.test
cname=ruoyi.apisix.lab.test,apisix.lab.test
cname=grafana.apisix.lab.test,apisix.lab.test
```

`address` 规则为匹配的域名提供地址；`host-record` 定义主机记录；`cname` 定义别名。本次配置只有三个 APISIX 子域名别名，不能据此断言所有 Windows Hosts 中的业务域名都能被内网 dnsmasq 解析。

```text
 nexus.apisix.lab.test ----+
 ruoyi.apisix.lab.test ----+--> apisix.lab.test --> 10.20.30.160
 grafana.apisix.lab.test --+       CNAME             A
```

CNAME 不会修改浏览器原始 URL 或 HTTP Host，因此后续 APISIX 仍可匹配原业务域名。

### 4.3 DNS 实测结果

```bash
systemctl status dnsmasq --no-pager
ss -lnutp | grep ':53 '
cat /etc/resolv.conf
dig @10.20.30.160 gitlab.lab.local +short
dig @10.20.30.160 nexus.apisix.lab.test
```

观测到 dnsmasq 已 enable 且 active，在 `127.0.0.1:53`、私网 `.160:53` 和 `[::1]:53` 同时监听 UDP、TCP。A 记录返回 `.160`；CNAME 查询返回 `NOERROR`，应答中同时包含别名和主机 A 记录，实测 1ms。

```text
;; ANSWER SECTION:
nexus.apisix.lab.test.  0 IN CNAME apisix.lab.test.
apisix.lab.test.        0 IN A     10.20.30.160
;; Query time: 1 msec
```

Ansible 和 Jenkins 的 `/etc/resolv.conf` 都由 NetworkManager 生成，首选地址为 dnsmasq 私网地址，之后还有两个上游 DNS。dnsmasq 启动日志显示它忽略自身地址，使用另外两个 DNS 转发查询。配置顺序不代表所有程序永远只查询首选地址。

DHCP（Dynamic Host Configuration Protocol，动态主机配置协议）用于自动配置 IP、掩码、网关及 DNS。dnsmasq 软件支持 DHCP，但现有配置未发现 `dhcp-range`，且 Jenkins 的 DHCP Server 标识为 `.253`，不是 dnsmasq 所在的 `.160`。本轮通过 NetworkManager 的 DHCP4 选项确认，云网络 DHCP 已将 dnsmasq 地址下发给 Jenkins。具体 VPC DHCP 选项集的控制台配置未核实。

### 4.4 DHCP 自动下发与 Docker 内置 DNS（补充实测）

2026-12-13 追加验证，以下地址沿用本文脱敏规则，上游 DNS 保持隐去。

| DHCP 网络参数 | 实测值（脱敏） |
|---|---|
| DHCP Server Identifier | 10.20.30.253 |
| Jenkins IPv4 | 10.20.30.181 |
| 子网掩码 | 255.255.255.0 |
| Jenkins 所在子网 | 10.20.30.0/24 |
| 默认网关 | 10.20.30.253 |
| DNS 列表 | 10.20.30.160（dnsmasq）及两个上游 DNS |
| MTU | 1500 |

Jenkins 主机检查命令（只读）：

```bash
nmcli connection show "System eth0" | grep -E 'ipv4.method|ipv4.dns|ipv4.ignore-auto-dns|ipv4.addresses|ipv4.gateway'
nmcli -f DHCP4 device show eth0
cat /etc/resolv.conf
docker exec jenkins cat /etc/resolv.conf
docker inspect jenkins --format '{{json .HostConfig.Dns}}'
docker exec jenkins getent hosts gitlab.lab.local
```

关键输出（节选、脱敏）：

```text
ipv4.method:          auto
ipv4.dns:             --
ipv4.addresses:       --
ipv4.gateway:         --
ipv4.ignore-auto-dns: no

dhcp_server_identifier = 10.20.30.253
domain_name_servers = 10.20.30.160 [upstream DNS omitted]
ip_address = 10.20.30.181
routers = 10.20.30.253
subnet_mask = 255.255.255.0
interface_mtu = 1500
```

容器内 `/etc/resolv.conf` 的关键输出：

```text
nameserver 127.0.0.11
options ndots:0
# Based on host file: '/etc/resolv.conf' (internal resolver)
# ExtServers: [host(10.20.30.160) ...]
# Overrides: []
```

`docker inspect` 返回 `[]`，表示该容器没有单独指定 DNS；`docker exec jenkins getent hosts gitlab.lab.local` 返回 `10.20.30.160 gitlab.lab.local`，验证容器内解析正常。Docker 内置 DNS 在自定义网络中负责容器名称解析及向外部 DNS 转发。上游列表已确认，但未抓包确定单次查询所选服务器；上述结果也不代表已在容器内完成 HTTP 或 Git clone 验收。

## 5. 链路一：Windows 访问 Kubernetes 业务 Pod

### 5.1 HTTP：Nginx 七层代理 + APISIX 七层路由

以 Mall 管理端为例，配置路径如下（当前未完成端到端可用性验收）：

```text
 Windows Browser: http://mall.apisix.lab.test
       |
       | Hosts lookup -> 203.0.113.10
       | HTTP TCP 80, Host: mall.apisix.lab.test
       v
 Ansible Host :80
       |
       | Docker port publishing (bridge)
       v
 Nginx Container :80
       |
       | server_name *.apisix.lab.test
       | proxy_pass + preserve Host
       v
 apisix_gateway upstream (round robin)
       +-- 10.20.30.161:31130
       +-- 10.20.30.162:31130
       +-- 10.20.30.163:31130
       |
       v
 apisix-gateway NodePort Service -> APISIX Gateway Pod
       |
       | Host / URI matching
       v
 Mall backend Service / Endpoints -> Business Pod
```

宿主机目录 `/opt/nginx/conf.d` 挂载到容器 `/etc/nginx/conf.d`；`apisix.conf` 核心配置如下：

```nginx
upstream apisix_gateway {
    server 10.20.30.161:31130 max_fails=3 fail_timeout=10s;
    server 10.20.30.162:31130 max_fails=3 fail_timeout=10s;
    server 10.20.30.163:31130 max_fails=3 fail_timeout=10s;
}
server {
    listen 80;
    server_name apisix.lab.test *.apisix.lab.test;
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

Nginx upstream 默认轮询选择后端；`max_fails`、`fail_timeout` 是被动失败处理设置，不等同主动健康检查。保留 Host 是多级域名路由能够正常匹配的关键。

APISIX 网关 Service 实际类型为 NodePort：`80:31130/TCP,443:31443/TCP`。Ingress 列表中查到 `mall-admin-web`、`mall-app-web`、`ruoyi-ui`、`nexus-ingress`、`argocd`、`rancher`、`skywalking-ui` 等资源，IngressClass 显示为 apisix。另有一个 Rollouts 示例 ApisixRoute。资源存在不等于网关运行时路由及 Endpoint 已验收。

### 5.2 HTTPS：Nginx 四层 TCP 透传

以 Rancher 为例，Nginx 的 `stream` 监听 443，并仅配置 master01 的 HTTPS NodePort：

```text
 Windows Browser: https://rancher.apisix.lab.test
       |
       | Hosts lookup -> 203.0.113.10
       | TCP 443 / TLS ClientHello (SNI)
       v
 Ansible :443 -> Nginx Stream :443
       |
       | L4 TCP proxy (TLS remains encrypted)
       v
 master01 10.20.30.161:31443
       |
       v
 APISIX Gateway Pod (TLS termination intended)
       |
       | HTTP Host / URI matching after TLS
       v
 Rancher backend Service / Endpoints -> Pod
```

`/etc/nginx/nginx.conf` 的核心配置：

```nginx
stream {
    upstream apisix_https_gateway {
        server 10.20.30.161:31443 max_fails=3 fail_timeout=10s;
    }
    server {
        listen 443;
        proxy_pass apisix_https_gateway;
        proxy_connect_timeout 5s;
        proxy_timeout 60s;
    }
}
```

此处 Nginx 不解密 TLS，也不通过 HTTP `server_name` 选择 443 后端。TLS 终止按设计由 APISIX 承担；证书、SNI 匹配及 Rancher 实际 HTTPS 响应尚需验证。HTTP upstream 有三个节点，HTTPS 只有一个入口节点，存在入口单点风险。

## 6. 链路二：Windows 访问 Jenkins

```text
 Windows Browser: http://jenkins.lab.local
       |
       | Hosts lookup -> 203.0.113.10
       | HTTP TCP 80
       v
 Ansible :80 -> Nginx Container :80
       |
       | server_name jenkins.lab.local
       | proxy_pass
       v
 Jenkins 10.20.30.181:8080
```

`/opt/nginx/conf.d/jenkins.conf`（节选）：

```nginx
server {
    listen 80;
    server_name jenkins.lab.local jenkins2.lab.local cicd.lab.local;
    location / {
        proxy_pass http://10.20.30.181:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
    }
}
```

三个域名共享一个后端地址。该链路不经过 APISIX、CoreDNS 或 dnsmasq（Windows Hosts 已提供 IP）。Windows 访问 GitLab 属于同一类型，只是 Host 及后端不同。当前以配置为证据，未在本轮重新测试 Windows 到 Jenkins 的 HTTP 响应。

## 7. 链路三：Jenkins 访问 GitLab（本次实测通过）

第三条链路分为三个阶段：网络初始化、DNS 解析、业务请求。DHCP 与 DNS 不承载后续 HTTP 业务数据。

### 7.1 网络初始化：DHCP + NetworkManager

```text
 VPC DHCP Server (.253)
       |
       | DHCP: IP / Mask / Gateway / DNS
       v
 Jenkins Host (.181), eth0
       |
 NetworkManager -> /etc/resolv.conf
       | DNS list: .160 + upstream DNS
       v
 Docker Embedded DNS upstream configuration
       |
 Jenkins Container: nameserver 127.0.0.11
```

### 7.2 DNS 解析：Docker DNS + dnsmasq

```text
 Jenkins Container
       |
       | Query: gitlab.lab.local
       v
 Docker Embedded DNS (127.0.0.11:53)
       |
       | Forward to configured upstream DNS
       v
 dnsmasq (.160:53)
       |
       | A reply: 10.20.30.160
       v
 Jenkins Container obtains gateway IP
```

该图表示已确认的 DNS 配置关系和预期查询路径。宿主机对 dnsmasq 的直接查询、容器内名称解析均已实测成功，未对容器单次 DNS 转发抓包。

### 7.3 HTTP 请求：Docker Bridge + Nginx

```text
 Jenkins Container
       |
 Docker Bridge -> Jenkins Host (.181)
       |
       | VPC private network, TCP 80
       | Host: gitlab.lab.local
       v
 Nginx Gateway (.160:80)
       |
       | server_name / proxy_pass
       v
 GitLab (.180:80)
       |
 Response via Nginx
```

宿主机 HTTP 302 已验证；图中容器 HTTP 路径是配置及网络关系所支持的预期链路，容器内 HTTP 和 Git clone 尚待单独验收。

### 7.4 Nginx 配置及宿主机 HTTP 验证

Nginx 实际配置位于 `jenkins.conf` 中的第二个 server 块（节选）：

```nginx
server {
    listen 80;
    server_name gitlab.lab.local;
    client_max_body_size 100m;
    location / {
        proxy_pass http://10.20.30.180;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
    }
}
```

在 Jenkins 上执行：

```bash
cat /etc/resolv.conf
getent hosts gitlab.lab.local
dig @10.20.30.160 gitlab.lab.local
curl -I http://gitlab.lab.local
```

实际结果（地址脱敏）：

```text
10.20.30.160 gitlab.lab.local
;; ->>HEADER<<- opcode: QUERY, status: NOERROR
;; ANSWER SECTION:
gitlab.lab.local. 0 IN A 10.20.30.160
;; Query time: 0 msec
;; SERVER: 10.20.30.160#53

HTTP/1.1 302 Found
Server: nginx/1.30.4
Location: http://gitlab.lab.local/users/sign_in
```

这个结果确认 Jenkins 主机能够查询内网 DNS，并经 Nginx 获得 GitLab 的未登录跳转响应。它证明宿主机 HTTP 链路正常；补充实验已验证容器 DNS 配置和名称解析，但容器 HTTP、Git clone 和账号鉴权仍未验收。`0 msec` 是工具的毫秒级显示结果，并非物理零延迟。

另外，`dig` 提示 `.local` 保留给 Multicast DNS（mDNS）。当前 Linux 实测成功，但其他客户端的解析行为可能不同。新建测试环境可考虑统一采用 `.test`；不必为此立即改动现有业务。

统一网关设计使域名与具体后端地址解耦：DNS 指向 Nginx，后端变化时可更新代理配置，而不必每次修改客户端 Hosts/DNS。代价是多一次代理及统一入口的可用性风险。

## 8. 链路四：Windows 通过 SSH 访问 YunOps

```text
 Windows Browser: http://127.0.0.1:8848
       |
       v
 Windows SSH Client (local listener :8848)
       |
       | Encrypted SSH TCP 22
       v
 Ansible sshd
       |
       | Remote loopback connection
       v
 127.0.0.1:8848 (Node / YunOps Frontend)
       |
       | Frontend-to-API path (proxy details pending)
       v
 127.0.0.1:8000 (Python / FastAPI Backend)
```

```powershell
ssh -N -L 8848:127.0.0.1:8848 user@203.0.113.10
```

- `-N` 不执行远端 Shell 命令，专门保持连接用于转发。
- `-L` 表示本地端口转发；第一个 8848 为 Windows 本地监听端口，中间 `127.0.0.1` 是远端 SSH 服务所在机器的回环地址，最后一个 8848 为远端目标端口。
- 使用浏览器直接访问本机回环地址，不需要 Windows Hosts、dnsmasq、Nginx 或 APISIX；SSH 加密保护的是 SSH 客户端到 SSH 服务端之间的传输。

此前检查已看到本机前端 HTTP 200、后端根路径 Uvicorn HTTP 404（表示服务响应但根路径未定义）。本次 `ss` 再次确认两个监听端口都绑定在宿主机回环地址。前端 Vite 实际 API 代理规则未在本轮采集，因此图中后端关系为逻辑结构，不声称浏览器所有 API 调用已验证。

## 9. CoreDNS 在整个体系中的位置

Kubernetes CoreDNS ConfigMap 真实配置节选：

```text
kubernetes cluster.local in-addr.arpa ip6.arpa {
    pods insecure
    fallthrough in-addr.arpa ip6.arpa
    ttl 30
}
forward . /etc/resolv.conf {
    max_concurrent 1000
}
cache 30 {
    disable success cluster.local
    disable denial cluster.local
}
```

```text
 Pod -> CoreDNS :53
           +-- Kubernetes service discovery (cluster.local)
           +-- Other queries -> forward . /etc/resolv.conf
                                      |
                                      v
                              Configured upstream DNS
```

CoreDNS 是 DNS 组件，不是 HTTP 网关。它不是 Windows 请求进入 APISIX 的必经环节。是否最终转发给 dnsmasq，必须检查 CoreDNS Pod 的实际 `/etc/resolv.conf`、DNSPolicy 与所在节点 DNS 配置，目前不能确认。

## 10. 监听端口与排查方法

Ansible 实际采集到以下主要端口：

| 端口 | 绑定范围 | 进程 / 用途 |
| --- | --- | --- |
| 22 | 全地址 | sshd |
| 53 TCP/UDP | 回环及私网 | dnsmasq |
| 80 / 443 | 全地址 | Docker 发布的 Nginx 网关 |
| 8848 | 127.0.0.1 | Node / YunOps 前端 |
| 8000 | 127.0.0.1 | Python / FastAPI |
| 11434 | 127.0.0.1 | Ollama |
| 12800 | 127.0.0.1 | kubectl port-forward 至 SkyWalking OAP Service |
| 19200 | 127.0.0.1 | kubectl port-forward，kube-logging 命名空间，目标 Service 名待确认 |
| 5678 | `*` | Node 进程，用途及外部可达性待核实 |

`0.0.0.0` / `*` 监听不等同于互联网可达；还取决于安全组、防火墙及网络路径。5678 应重点确认用途与访问控制，不能因为同属 Node 进程就假定是安全的开发端口。

可复用的只读检查命令：

```bash
ss -tulnp
docker ps
docker exec nginx-gateway nginx -T 2>&1
docker inspect nginx-gateway --format '{{.HostConfig.NetworkMode}}'
docker inspect nginx-gateway --format '{{range .Mounts}}{{println .Source "->" .Destination}}{{end}}'
kubectl get nodes -o wide
kubectl -n apisix get svc apisix-gateway -o yaml
kubectl -n apisix get endpointslice -o wide
kubectl get ingress -A
kubectl get apisixroute -A
kubectl -n kube-system get configmap coredns -o yaml
ps -ef | grep '[k]ubectl port-forward'
```

注意配置输出可能含敏感信息，公开分享前应脱敏。Nginx 的 `nginx -T` 显示配置语法检查通过，不代表所有后端都在线。

## 11. 当前验收状态与待办

| 项目 | 本轮证据与结论 |
| --- | --- |
| dnsmasq | 运行、监听、A/CNAME 查询实测通过 |
| DHCP → Jenkins | DHCP 租约确认 IP、/24、网关及 dnsmasq 地址下发 |
| Jenkins 容器 DNS | 127.0.0.11、上游列表及 getent 解析已验证；未抓包 |
| Jenkins → GitLab | 宿主机 DNS 与 HTTP 302 已实测；容器 HTTP / Git clone 待验收 |
| Nginx | 配置语法通过，bridge 与挂载确认 |
| Windows → Jenkins | 配置确认，当前未重新验收 |
| Windows → K8s HTTP/HTTPS | NodePort、Nginx、Ingress 配置确认，端到端访问待验收 |
| Kubernetes 节点 | master01 Ready；node01、node02 NotReady |
| CoreDNS | ConfigMap 已查看；上游链路待验证 |
| YunOps | SSH 原有访问方式及监听确认；前端 API 代理细节待核实 |

后续优先恢复或核实两个 Worker，查看 APISIX Gateway EndpointSlice、Ingress 后端及 TLS，再做端到端验证。`app.lab.local` 虽有 Hosts 和 DNS 记录，但未发现独立 Nginx server_name；它可能落入默认虚拟主机，需独立确认。Grafana 等没有在本次 Ingress 列表中出现的业务，不据此推定其路由失效或存在。

## 12. 今日总结

本次梳理形成四类访问链路：Windows 到 Kubernetes（HTTP 七层、HTTPS 四层两种分支）、Windows 到 Jenkins、Jenkins 到 GitLab、Windows 经 SSH 到 YunOps。

核心理解：**DHCP 负责网络参数下发，NetworkManager 管理主机配置；Hosts / Docker DNS / dnsmasq / CoreDNS 负责解析地址；Nginx / APISIX 负责代理或业务路由；SSH 负责加密隧道；Kubernetes 数据平面负责将请求交付给可用后端。**

这套实验架构可以与企业的四层/七层负载均衡、Ingress、服务发现及统一运维入口进行原理对照。掌握技术的关键不是再装一遍组件，而是用真实配置、网络请求与响应把每一段链路解释清楚，并区分配置存在和运行验收成功。
