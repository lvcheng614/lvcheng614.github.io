---
title: "Kubernetes Ingress HTTPS 实践：Argo CD 401 认证故障排查与 TLS 配置"
date: 2026-12-13T22:38:00+08:00
description: "从 Argo CD 401 故障出发，实践 SSH 与 kubectl 两级端口转发、OpenSSL 自签名证书、Kubernetes TLS Secret 和 Ingress 四种协议组合，梳理控制面与数据面。"
draft: false
tags: [Kubernetes, Argo CD, APISIX, Nginx, Ingress, OpenSSL, TLS, HTTPS, Secret, Cookie, JWT, SSH, 故障排查]
---

**记录日期：2026-12-13**

**分类：** 技术随笔 / 故障排查 / 云原生

**脱敏说明：** 本文记录个人实验室的真实操作与实际结果，配置及日志为节选或脱敏整理。保留实验室测试域名、资源名称和端口；不公开真实公网 IP、私网 IP、管理员密码、Token、证书私钥。命令中的 `ANSIBLE_PUBLIC_IP` 与 `MASTER_PRIVATE_IP` 为占位变量，复现时需设置为自己的实际地址。未验证的结论、后续规划与已完成事项分别标注。

## 1. 实验背景

在个人实验室 2.0 中，已经完成 Kubernetes、Argo CD、Argo Rollouts、APISIX、Jenkins、GitLab 等组件的部署，并建设了相应的 CI/CD、GitOps 和金丝雀发布实验环境。

本次原计划继续学习 Argo CD 和 Argo Rollouts 的工作原理，但在访问 Argo CD 管理页面时，发现系统无法正常登录。

因此，暂时转入故障排查，重点研究以下内容：

- HTTP 401 认证故障排查。
- Browser、Cookie、Token 与 JWT 的关系。
- HTTP 与 HTTPS 网络访问链路。
- OpenSSL 证书与私钥生成。
- Kubernetes TLS Secret 资源。
- Ingress 的四种 HTTP/HTTPS 协议组合。
- APISIX TLS 终止与 SNI 域名匹配。
- SSH Tunnel 与 kubectl port-forward 两级端口转发。

最终，在不重新部署 Argo CD、不修改 APISIX 全局配置的情况下，成功恢复 HTTPS 登录。

## 2. 实验环境架构

个人实验室采用六台服务器组成的基础架构。

| 服务器 | 主要职责 |
| --- | --- |
| Ansible | 自动化运维、Nginx 网关、DNS、Kubernetes 管理 |
| master01 | Kubernetes 控制平面 |
| node01 | Kubernetes Worker |
| node02 | Kubernetes Worker |
| GitLab | 代码仓库 |
| Jenkins | CI/CD 流水线 |

其中：

- Nginx 部署于 Ansible 服务器。
- APISIX 部署于 Kubernetes 集群。
- Argo CD 部署于 Kubernetes 的 `argocd` 命名空间。
- Windows 通过 Hosts 配置将实验室域名解析至 Ansible 公网入口。
- Kubernetes 版本为 v1.33.13，本次 Rancher HTTPS 测试响应显示 APISIX/3.16.0。

整体架构：

```text
Windows Browser
       |
       | Hosts resolution (before connection)
       v
Ansible Server
       |
       +-- Nginx Gateway
       +-- dnsmasq
       +-- kubectl
       |
       v
Kubernetes Cluster
       |
       +-- master01
       +-- node01
       +-- node02
       |
       +-- APISIX
       +-- Argo CD
       +-- Argo Rollouts
       +-- RuoYi
       +-- Mall
       +-- Rancher

GitLab Server
Jenkins Server
```

Hosts 是连接建立前的本地解析机制，不是 HTTP 业务请求实际经过的转发节点。

## 3. 故障现象

通过浏览器访问：

```text
http://argocd.apisix.lab.test
```

Argo CD 登录页面能够正常打开，但输入管理员账号及密码之后，页面再次返回登录界面。

通过浏览器 F12 开发者工具查看 Network 请求，发现：

```text
GET /api/v1/settings           200
GET /api/v1/session/userinfo   200
GET /api/v1/clusters           401
GET /api/v1/applications       401
```

HTTP 401 表示请求缺少有效的身份认证信息。

初步怀疑：

1. 管理员密码错误。
2. Argo CD 后端认证服务异常。
3. Nginx 或 APISIX 转发异常。
4. Cookie 或 Token 会话传递异常。
5. HTTP 与 HTTPS 协议配置不匹配。

## 4. 第一阶段：检查 Kubernetes 与 Argo CD 状态

首先检查 Kubernetes 节点及 Argo CD 相关组件。

```bash
kubectl get nodes -o wide
kubectl get pods -n argocd
kubectl get deploy -n argocd
kubectl get svc -n argocd
kubectl get ingress -n argocd
```

检查结果：

| 检查对象 | 状态 |
| --- | --- |
| master01 | Ready |
| node01 | Ready |
| node02 | Ready |
| argocd-server | Running |
| argocd-repo-server | Running |
| argocd-application-controller | Running |
| argocd-redis | Running |
| argocd-dex-server | Running |

Kubernetes 节点及 Argo CD 相关 Pod 均处于正常运行状态。Running 并不等于业务认证功能必然正常，仍需进一步验证。

随后查询 Argo CD 初始管理员密码（仅在受控终端操作，不记录输出）：

```bash
kubectl -n argocd get secret argocd-initial-admin-secret \
-o jsonpath='{.data.password}' | base64 -d

echo
```

默认管理员账号：`admin`。

需要注意，初始密码 Secret 不一定代表当前密码。如果管理员修改过密码，初始密码可能已经失效。

本次没有直接进行密码重置，而是继续通过后端日志判断认证结果。

## 5. 第二阶段：通过后端日志定位认证故障

查询 Argo CD Server 日志：

```bash
kubectl logs -n argocd deploy/argocd-server \
--since=5m --tail=100
```

发现关键日志（节选）：

```text
grpc.method: Create
grpc.service: session.SessionService
grpc.code: OK
```

说明管理员账号密码认证成功，后端成功执行了登录会话创建操作。

但是紧接着出现：

```text
grpc.code: Unauthenticated

grpc.error:
rpc error: code = Unauthenticated
desc = no session information
```

查询集群和应用列表的请求未携带后端所需的有效会话信息。

至此，故障范围已经缩小。

```text
账号密码认证              OK
Argo CD 登录会话创建      OK
后续请求身份认证          ERROR
Cookie / Token 传递      待排查
```

因此，本次故障并非简单的账号密码错误，而是登录成功之后的会话认证异常。

## 6. Browser、Cookie、Token 与 JWT

### 6.1 技术分类

| 技术 | 类型 | 主要作用 |
| --- | --- | --- |
| Browser | 应用软件 | 浏览网页、执行 HTTP 请求 |
| Nginx | 服务端软件 | 反向代理、负载均衡 |
| APISIX | 网关软件 | 路由、流量控制 |
| Cookie | 数据及状态管理机制 | 保存并携带用户状态 |
| Token | 数据 | 身份认证凭证 |
| JWT | 令牌格式 | 表达身份声明，可通过签名等机制验证 |
| Session | 会话 | 表示登录状态或会话上下文 |
| HTTP | 通信协议 | Web 数据传输 |
| TLS | 安全协议 | 加密、身份验证及完整性保护 |
| HTTPS | 安全通信协议 | HTTP over TLS |

Browser 即浏览器软件，例如 Windows 中的 Microsoft Edge 或 Google Chrome。

Cookie 不是独立的软件，也不是算法，而是浏览器管理的一种数据。

### 6.2 Cookie 的基本结构

Cookie 可以理解为具有附加控制属性的 `key=value` 数据。

例如：

```text
username=admin
language=zh-CN
argocd.token=JWT_TOKEN
```

服务端可以通过 HTTP 响应头设置 Cookie：

```http
Set-Cookie: argocd.token=JWT_TOKEN; Secure; HttpOnly; Path=/
```

浏览器在后续符合条件的请求中自动携带：

```http
Cookie: argocd.token=JWT_TOKEN
```

上述内容为认证机制示意，不包含真实 Token，也不是本次实际抓包结果。

### 6.3 Cookie 的常见属性

| 属性 | 作用 |
| --- | --- |
| Name | Cookie 名称 |
| Value | Cookie 数据 |
| Domain | 生效域名范围 |
| Path | 生效 URL 路径范围 |
| Secure | 要求通过安全连接传输 |
| HttpOnly | 禁止网页 JavaScript 直接读取 |
| Expires | 过期时间 |
| SameSite | 控制跨站请求携带行为 |

### 6.4 登录认证流程

```text
Browser
   |
   | Username + Password
   v
Argo CD Server
   |
   | Authentication
   v
Generate JWT Token
   |
   | Set-Cookie (conceptual)
   v
Browser Cookie Storage
   |
   | Cookie: Token
   v
Argo CD Server
   |
   | Verify Token
   v
Return Applications
```

HTTP 协议本身是无状态的，因此需要借助 Cookie、Token 等机制维持用户身份认证状态。

如果浏览器没有保存或者发送有效的认证凭证，服务端就可能返回 HTTP 401。

## 7. 第三阶段：分析原始网络链路

查看 Argo CD Ingress 配置：

```bash
kubectl get ingress -n argocd argocd -o yaml
```

原始核心配置：

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: argocd
  namespace: argocd
  annotations:
    k8s.apisix.apache.org/upstream-scheme: https
spec:
  ingressClassName: apisix
  rules:
    - host: argocd.apisix.lab.test
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: argocd-server
                port:
                  number: 443
```

检查 Argo CD Service：

```yaml
ports:
  - name: http
    nodePort: 30080
    port: 80
    targetPort: 8080

  - name: https
    nodePort: 30443
    port: 443
    targetPort: 8080
```

同时检查 Argo CD Server 配置：

```bash
kubectl -n argocd get cm argocd-cmd-params-cm -o yaml
```

未发现关闭服务端 TLS 的 `server.insecure` 配置。

因此原始访问链路为：

```text
Windows Browser
       |
       | HTTP :80
       v
Nginx Gateway
       |
       | HTTP :31130
       v
APISIX Gateway
       |
       | HTTPS :443
       v
Argo CD Service
       |
       | HTTPS :8080
       v
Argo CD Pod
```

可以看出：

```text
Browser --> APISIX      HTTP
APISIX  --> Argo CD     HTTPS
```

前半段使用 HTTP，后半段使用 HTTPS。

结合认证日志，高度怀疑 Argo CD 返回的 Secure Cookie 与浏览器的 HTTP 访问方式不匹配，导致登录凭证未能正常保存或发送。

但此时尚未通过浏览器抓包确认具体 Cookie 拒绝原因，因此该判断属于故障原因推断。浏览器曾显示本地代理地址，代理及会话处理也属于原始路径中的待排查因素；没有证据表明代理本身一定发生故障。

## 8. 第四阶段：SSH Tunnel 与 kubectl port-forward 隔离验证

为了排除 Argo CD 本身的故障，通过两级端口转发绕过 Nginx 和 APISIX。

### 8.1 Ansible 服务器执行

```bash
kubectl -n argocd port-forward \
--address 127.0.0.1 \
svc/argocd-server 18080:443
```

端口映射关系：

```text
Ansible 127.0.0.1:18080
           |
           v
Argo CD Pod :8080
```

kubectl 根据 Service 选择目标 Pod，并通过 Kubernetes API Server 建立端口转发连接。

### 8.2 Windows 执行 SSH 本地端口转发

在 PowerShell 中将变量 `$env:ANSIBLE_PUBLIC_IP` 设置为实际入口地址，再执行：

```powershell
ssh -N -L 18080:127.0.0.1:18080 "root@$env:ANSIBLE_PUBLIC_IP"
```

保持两个转发终端运行。浏览器访问：

```text
https://localhost:18080
```

仅在确认目标为自己的实验环境且核验证书后访问。证书信任与域名匹配仍需单独处理。

### 8.3 两级端口转发网络链路

```text
Windows Browser
       |
       | HTTPS :18080
       v
Windows SSH Client
       |
       | SSH :22
       v
Ansible Server
       |
       | 127.0.0.1:18080
       v
kubectl port-forward
       |
       | Kubernetes API :6443
       v
API Server
       |
       v
Kubelet / Container Runtime
       |
       v
Argo CD Pod :8080
```

该链路绕过：

- Nginx Gateway。
- APISIX Gateway。
- Service ClusterIP 数据转发。
- NodePort 业务入口。

Ansible 虽然不是 Kubernetes 集群节点，但拥有 kubectl 和集群访问权限，因此能够使用 kubectl port-forward。Service 在此用于选择目标 Pod 和解析目标端口，而不是作为实际数据转发跳点。

### 8.4 验证结果

通过该方式，Argo CD 成功登录。

证明：

- 管理员账号密码正确。
- Argo CD HTTPS 服务正常。
- Argo CD 本身具有正常的登录能力。

故障范围进一步缩小至原始网关访问路径及浏览器会话处理。

## 9. 第五阶段：检查 APISIX HTTPS 能力

APISIX Gateway 已存在两个 NodePort 入口：

| 协议 | NodePort |
| --- | --- |
| HTTP | 31130 |
| HTTPS | 31443 |

测试 Argo CD HTTPS（先设置 `MASTER_PRIVATE_IP` 为实际节点私网 IP）：

```bash
curl -kI --max-time 10 \
--resolve "argocd.apisix.lab.test:31443:${MASTER_PRIVATE_IP}" \
https://argocd.apisix.lab.test:31443/
```

返回：

```text
curl: (35) error:0A000438:
SSL routines::tlsv1 alert internal error
```

说明 TLS 握手阶段存在问题。

进一步检查已经部署的 Rancher。

```bash
kubectl get ingress -n cattle-system rancher -o yaml
```

发现 Rancher 已存在独立 TLS 配置：

```yaml
spec:
  tls:
    - hosts:
        - rancher.apisix.lab.test
      secretName: tls-rancher-ingress
```

测试 Rancher HTTPS：

```bash
curl -kI --max-time 10 \
--resolve "rancher.apisix.lab.test:31443:${MASTER_PRIVATE_IP}" \
https://rancher.apisix.lab.test:31443/
```

返回：

```text
HTTP/2 200
server: APISIX/3.16.0
```

证明 APISIX HTTPS 入口能够正常工作。

因此无需修改 APISIX 全局协议配置，只需要给 Argo CD 域名增加独立 TLS 证书。`curl -k` 仅用于本次握手和连通性诊断，不能证明证书可信，也不应用于正式认证访问。

### 9.1 APISIX 控制器同步状态检查

排查过程中还发现 APISIX Ingress Controller 曾出现间歇性同步错误：

```text
HTTP 500: Error: socket hang up
failed to sync resources
failed to execute adc command
```

考虑到 APISIX 是多个业务共享的网关，在变更前需要检查控制器状态。

```bash
kubectl -n rollouts-demo get apisixroute \
rollouts-demo-route \
-o jsonpath='{.status.conditions}'
echo
```

随后查询最近三分钟日志：

```bash
kubectl logs -n apisix \
deploy/apisix-ingress-controller \
--all-containers=true --since=3m
```

最终检查结果：

```text
reason: Accepted
status: True
type: Accepted
```

最近三分钟未发现新的同步失败日志，具备继续进行域名级 TLS 配置的条件。

控制器此前间歇性同步异常的根因尚未进一步排查。

## 10. OpenSSL 与 TLS 证书

### 10.1 TLS 的含义

TLS 全称：Transport Layer Security（传输层安全协议）。

HTTPS 中的 S 表示 Secure，而 TLS 是实现 HTTPS 安全通信的核心协议。

```text
HTTP + TLS = HTTPS
```

TLS 主要提供：

- 数据加密。
- 身份验证。
- 数据完整性保护。

### 10.2 OpenSSL 是什么

OpenSSL 是开源密码学工具及软件库，并非 Linux 内核的一部分。

其内部实现了 RSA、AES、SHA-256 等密码学算法及相关功能，可以用于：

- 生成公钥和私钥。
- 生成自签名证书。
- 生成 CSR 证书签名请求。
- 建设私有 CA。
- 进行 TLS 通信测试。

密钥生成原理示意：

```text
Secure Random Number
          |
          v
       OpenSSL
          |
       RSA Algorithm
          |
     +----+----+
     |         |
 Public Key  Private Key
```

公钥和私钥具有特定的数学关联，并非任意生成的两段随机字符。OpenSSL 可以重复生成不同的密钥对；证书中包含公钥而非私钥。

### 10.3 数字证书与私钥

| 文件 | 类型 | 主要内容 |
| --- | --- | --- |
| tls.crt | X.509 数字证书 | 公钥、域名、有效期、签发者、签名 |
| tls.key | 私钥 | RSA 私钥参数 |

数字证书可以公开，私钥必须严格保密。

### 10.4 自签名证书与公共 CA 证书

| 对比项 | 自签名证书 | 可信公共 CA 证书 |
| --- | --- | --- |
| TLS 加密 | 支持 | 支持 |
| 数字证书格式 | X.509 | X.509 |
| 证书签发者 | 自己 | 公共 CA |
| 浏览器默认信任 | 否 | 通常是（证书链、域名、有效期均验证通过） |
| 典型场景 | 实验室、临时测试 | 公网正式业务 |

自签名证书并不是假的 HTTPS 证书。

它同样支持 TLS 加密通信，但浏览器默认无法验证其可信身份，因此可能出现证书安全警告。未经核验就忽略警告，存在服务器被冒充或中间人攻击的风险。

域名注册、DNS 解析和 TLS 证书信任属于不同的技术体系。

使用正式注册域名，并不代表自动拥有受信任的 TLS 证书；使用测试域名，也不代表通信一定发生于私网。此次实验室的测试域名通过 Windows Hosts 指向公网入口，仍然存在公网通信路径。即使全部在私网，未受信任的自签名证书也可能触发浏览器警告。

## 11. 第六阶段：正式实施 HTTPS 修复

本次修复遵循最小化变更原则：

- 不修改 APISIX 全局配置。
- 不修改 Nginx 配置。
- 不重启 Argo CD Pod。
- 不改变其他业务的 Ingress。
- 仅新增一个 TLS Secret，并修改 Argo CD Ingress。

### 11.1 备份原始 Ingress

```bash
mkdir -p /root/argocd/tls
cd /root/argocd/tls
umask 077

kubectl -n argocd get ingress argocd -o yaml \
> argocd-ingress-before-tls.yaml
```

### 11.2 使用 OpenSSL 生成证书和私钥

```bash
openssl req -x509 -nodes -newkey rsa:2048 \
-days 365 \
-keyout tls.key \
-out tls.crt \
-subj "/CN=argocd.apisix.lab.test" \
-addext "subjectAltName=DNS:argocd.apisix.lab.test"
```

生成文件：

```text
/root/argocd/tls/
|
+-- argocd-ingress-before-tls.yaml
+-- tls.crt
+-- tls.key
```

其中：

- RSA 密钥长度：2048 bit。
- 证书有效期：365 天。
- CN：argocd.apisix.lab.test。
- SAN：argocd.apisix.lab.test。

通过 OpenSSL 查看证书详细信息：

```bash
openssl x509 -in tls.crt -noout \
-subject \
-issuer \
-dates \
-ext subjectAltName
```

证书生成命令为历史操作记录。再次实践时应在独立目录生成新的密钥，避免覆盖正在使用的文件；不要将私钥提交至 Git。

### 11.3 创建 Kubernetes TLS Secret

```bash
kubectl -n argocd create secret tls argocd-ingress-tls \
--cert=tls.crt \
--key=tls.key
```

对应的 Kubernetes YAML 资源结构如下（示意，不可直接应用）：

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: argocd-ingress-tls
  namespace: argocd
type: kubernetes.io/tls
data:
  tls.crt: <BASE64_CERTIFICATE>
  tls.key: <BASE64_PRIVATE_KEY>
```

证书和私钥由普通 Linux 文件转换为 Kubernetes Secret 中的数据。

需要注意：Base64 是编码，不是加密。Secret 仍需要通过 RBAC、存储加密等机制进行保护。

### 11.4 修改 Ingress，增加 TLS 属性

```bash
kubectl -n argocd patch ingress argocd \
--type=merge \
-p '{"spec":{"tls":[{"hosts":["argocd.apisix.lab.test"],"secretName":"argocd-ingress-tls"}]}}'
```

核心新增内容：

```yaml
spec:
  tls:
    - hosts:
        - argocd.apisix.lab.test
      secretName: argocd-ingress-tls
```

该配置建立了域名与 TLS Secret 之间的绑定关系。

```text
Ingress
    |
    +-- Domain:
    |   argocd.apisix.lab.test
    |
    +-- Secret:
        argocd-ingress-tls
              |
              +-- tls.crt
              +-- tls.key
```

## 12. 普通 Ingress 与 TLS Ingress 对比

### 12.1 修改前

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: argocd
  namespace: argocd
  annotations:
    k8s.apisix.apache.org/upstream-scheme: https
spec:
  ingressClassName: apisix
  rules:
    - host: argocd.apisix.lab.test
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: argocd-server
                port:
                  number: 443
```

### 12.2 修改后

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: argocd
  namespace: argocd
  annotations:
    k8s.apisix.apache.org/upstream-scheme: https
spec:
  ingressClassName: apisix

  # 本次新增的 TLS 配置
  tls:
    - hosts:
        - argocd.apisix.lab.test
      secretName: argocd-ingress-tls

  rules:
    - host: argocd.apisix.lab.test
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: argocd-server
                port:
                  number: 443
```

核心区别仅为新增 `spec.tls`。

其中有两个非常重要的 HTTPS 配置：

| 配置 | 控制范围 |
| --- | --- |
| spec.tls | Browser → APISIX |
| upstream-scheme: https | APISIX → 后端 Pod |

需要区分入口 HTTPS 与上游 HTTPS，两者相互独立。

Ingress 中的 `rules.http` 是 HTTP 路由规则结构，并不代表客户端只能使用 HTTP。HTTPS 流量在网关完成 TLS 终止后，同样可以按照 HTTP 路由规则进行转发。

## 13. Ingress 四种协议组合

传统 Ingress 学习通常从 HTTP → HTTP 开始。

实际上，在网关终止 TLS 的反向代理架构中，入口协议与上游协议可以形成四种组合。

### 13.1 HTTP → HTTP

```text
Browser
   |
   | HTTP
   v
APISIX
   |
   | HTTP
   v
Service / Pod
```

特点：

- 无入口 TLS 配置。
- 后端服务采用 HTTP。
- 适用于普通隔离测试服务。

### 13.2 HTTP → HTTPS

```text
Browser
   |
   | HTTP
   v
APISIX
   |
   | HTTPS
   v
Service / Pod
```

特点：

- 客户端访问未使用 TLS。
- APISIX 与后端之间使用 TLS。
- 本次修复前的 Argo CD 属于此类型。
- 不适合通过公网 HTTP 传输管理员凭证。

### 13.3 HTTPS → HTTP

```text
Browser
   |
   | HTTPS
   v
APISIX (TLS Termination)
   |
   | HTTP
   v
Service / Pod
```

特点：

- APISIX 负责 TLS 终止。
- 后端服务使用 HTTP。
- Rancher 当前 Ingress 采用这一配置模式。

### 13.4 HTTPS → HTTPS

```text
Browser
   |
   | HTTPS
   v
APISIX (TLS Termination)
   |
   | HTTPS
   v
Service / Pod
```

特点：

- 客户端与网关建立 TLS 连接。
- 网关与后端重新建立独立 TLS 连接。
- 本次修复后的 Argo CD 属于此类型。

### 13.5 四种架构总结

| 入口协议 | 上游协议 | 入口 TLS 配置 | 上游 HTTPS 配置 |
| --- | --- | --- | --- |
| HTTP | HTTP | 无 | 无 |
| HTTP | HTTPS | 无 | 有 |
| HTTPS | HTTP | 有 | 无 |
| HTTPS | HTTPS | 有 | 有 |

以上描述的是各组件配置的通信模式，并不代表增加 TLS 配置后，原有 HTTP 入口会自动关闭。

是否强制 HTTPS、是否启用 HTTP 重定向以及是否验证上游证书，属于额外的安全配置。

## 14. HTTPS 配置下发链路（Control Plane）

本次证书配置过程涉及多个 Kubernetes 资源及控制器。

```text
Ansible Server
       |
       v
OpenSSL
       |
       +-- tls.crt
       +-- tls.key
       |
       | kubectl create secret / patch ingress
       v
Kubernetes API Server <------> etcd
       |
       +-- Secret
       |     |
       |     +-- Certificate
       |     +-- Private Key
       |
       +-- Ingress
             |
             +-- Domain
             +-- TLS Secret Reference
       |
       | Watch / Reconcile via API Server
       v
APISIX Ingress Controller
       |
       v
ADC
       |
       | Admin API :9180
       v
APISIX Gateway Configuration
```

各组件职责：

| 组件 | 职责 |
| --- | --- |
| OpenSSL | 生成证书和私钥 |
| kubectl | 创建或修改 Kubernetes 资源 |
| API Server | 接收并管理资源请求 |
| etcd | Kubernetes 资源持久化存储 |
| Secret | 存储 TLS 证书和私钥 |
| Ingress | 定义域名、路由及 TLS 绑定 |
| APISIX Ingress Controller | 通过 API Server 监听资源变化并转换网关配置 |
| ADC | 执行 APISIX 配置同步 |
| APISIX Gateway | 使用证书建立 TLS 连接 |

这是配置下发链路，属于控制面。控制器并不直接 Watch Kubernetes etcd，而是通过 Kubernetes API Server 获取资源变化。网关证书配置下发路径根据本次 ADC 与 Admin API 日志进行架构梳理，未单独抓取全部内部同步报文。

用户的业务访问请求不会依次经过上述所有控制面组件。

## 15. HTTPS 业务访问链路（Data Plane）

### 15.1 修复前

```text
Windows Browser
       |
       | HTTP :80
       v
Nginx Gateway (L7)
       |
       | HTTP :31130
       v
APISIX Gateway
       |
       | HTTPS
       v
Argo CD Service :443
       |
       v
Argo CD Pod :8080
```

故障集中于前端 HTTP 访问方式与安全会话机制之间的不匹配（最可能原因，未抓包最终确认）。

### 15.2 修复后

```text
Windows Browser
       |
       | HTTPS :443
       v
Nginx Stream Gateway (L4)
       |
       | TCP / TLS :31443
       v
APISIX Gateway
       |
       +-- SNI Domain Matching
       +-- Certificate Selection
       +-- TLS Handshake
       +-- TLS Termination
       +-- HTTP Routing
       |
       | HTTPS
       v
Argo CD Service :443
       |
       v
Argo CD Pod :8080
```

其中：

- Nginx 负责 TCP 四层透传，不进行 TLS 解密。
- APISIX 根据 SNI 识别域名并匹配对应证书。
- APISIX 完成前端 TLS 终止。
- APISIX 与 Argo CD 后端保持原有 HTTPS 连接。
- 私钥留在服务端，浏览器获取的是数字证书而非私钥。

Service 在这里表示逻辑后端服务，APISIX 的实际转发也可能直接使用后端 Pod Endpoint；本次未抓包确认具体上游转发模式。

### 15.3 共享网关的多域名 HTTPS 架构

```text
                 Nginx Gateway
                       |
          +------------+------------+
          |                         |
       HTTP :80                  TCP :443
          |                         |
   APISIX :31130             APISIX :31443
          |                         |
          |                   SNI Matching
          |                         |
          |                  +------+------+
          |                  |             |
        RuoYi             Rancher       Argo CD
        Mall              TLS Cert      TLS Cert
        Nexus              Existing       New
        Nacos                |             |
          |                  |             |
         Pods               Pod           Pod
```

APISIX 可以在同一个 HTTPS 监听端口上，根据 SNI 为不同域名提供不同证书。

因此不需要为了一个应用的 HTTPS 改造而修改整个共享网关。图示为共享网关的逻辑架构，不代表变更后对图中所有应用均已完成逐一回归测试。

## 16. 修复结果与回滚方案

### 16.1 修复结果

完成 TLS Secret 和 Ingress 配置后，浏览器通过以下地址成功登录：

```text
https://argocd.apisix.lab.test
```

| 验证项目 | 结果 |
| --- | --- |
| Argo CD 密码认证 | 成功 |
| SSH 隧道隔离验证 | 成功 |
| Rancher HTTPS 变更前检查 | 成功，HTTP/2 200 |
| Argo CD HTTPS 入口 | 成功 |
| Argo CD 浏览器登录 | 成功 |
| 本次操作主动重启 Argo CD Pod | 无 |
| Nginx 配置变更 | 无 |
| APISIX 全局配置变更 | 无 |

本次已确认 Argo CD HTTPS 登录恢复。

Secure Cookie 是高度可信的故障原因推断，但尚未通过浏览器抓包完成最终验证。其他业务的完整变更后回归测试也需要继续完成。

建议的回归验证命令（未获得完整实测结果）：

```bash
# Argo CD HTTPS / Nginx 入口
curl -kI --max-time 10 \
--resolve argocd.apisix.lab.test:443:127.0.0.1 \
https://argocd.apisix.lab.test/

# Rancher HTTPS / Nginx 入口
curl -kI --max-time 10 \
--resolve rancher.apisix.lab.test:443:127.0.0.1 \
https://rancher.apisix.lab.test/

# RuoYi HTTP
curl -I --max-time 10 \
-H 'Host: ruoyi.apisix.lab.test' http://127.0.0.1/
```

除连通性检查外，应按业务基线验证登录与核心功能；正式使用时应通过可信证书验证替代 `-k`。

### 16.2 变更回滚

原始 Argo CD Ingress 不包含 TLS 字段，因此可以通过删除本次新增字段进行回滚（仅作为预案，本次未实际执行）：

```bash
kubectl -n argocd patch ingress argocd \
--type=merge \
-p '{"spec":{"tls":null}}'
```

确认不再引用该 Secret 后，再删除本次新增资源：

```bash
kubectl -n argocd delete secret argocd-ingress-tls
```

该方案无需重新部署 Argo CD。回滚将撤销新增的域名级 HTTPS 入口，原始 HTTP 登录故障可能重新出现；可保留 SSH 隧道作为临时管理通道。

## 17. 本次故障排查方法论

整个排查过程遵循由表及里、逐层定位、最小化变更的思路。

```text
HTTP 401
    |
    v
检查 Kubernetes Pod
    |
    v
检查管理员账号密码
    |
    v
分析 Argo CD Server 日志
    |
    v
确认密码认证成功
    |
    v
定位会话认证异常
    |
    v
SSH Tunnel + port-forward
    |
    v
绕过网关进行隔离验证
    |
    v
分析 HTTP / HTTPS 网络链路
    |
    v
检查 APISIX TLS 入口
    |
    v
参考 Rancher 正常配置
    |
    v
OpenSSL 生成证书和私钥
    |
    v
创建 Kubernetes TLS Secret
    |
    v
Ingress 增加 TLS 配置
    |
    v
APISIX Controller 自动同步
    |
    v
HTTPS 登录恢复
```

在实际生产环境中，出现 HTTP 401 时，不应立即重置密码、重启服务或重新部署应用。

应先区分密码认证失败与会话认证失败，再结合日志、浏览器开发者工具、网络隔离和配置检查逐步缩小故障范围。

## 18. 本次学习总结

本次实践补充了传统 Kubernetes Ingress 学习中的 HTTPS 配置知识，从单一的 HTTP → HTTP 转发扩展至四种入口与上游协议组合。

进一步理解了以下技术关系：

```text
HTTP + TLS = HTTPS

Cookie = Key + Value + Attributes

JWT = Token Format

OpenSSL = Cryptographic Toolkit

TLS Secret = Certificate + Private Key

Ingress TLS = Domain + Secret Reference
```

同时进一步区分了两个重要概念：

**控制面：**

```text
OpenSSL
    -> Secret
    -> Ingress TLS
    -> APISIX Ingress Controller
    -> APISIX Gateway Configuration
```

**数据面：**

```text
Browser
    -> Nginx
    -> APISIX Gateway
    -> Service / Pod
```

本次实践的重点并不是深入 RSA 数学算法或 TLS 握手的所有底层细节，而是掌握技术组件之间的关系、配置下发流程、业务网络链路及故障定位方法。

对于日常运维及平台工程实践，可以借助 AI 提高配置编写和故障排查效率，但仍需要理解技术架构、判断变更影响范围，并具备独立验证和回滚能力。

## 19. 后续优化方向

以下内容作为后续研究方向，暂未实施：

- 建设个人实验室统一私有 CA。
- 使用 cert-manager 自动签发和续期证书。
- 为管理类组件统一配置 HTTPS。
- 实施 HTTP 到 HTTPS 自动重定向。
- 建立 TLS 证书有效期监控。
- 排查 APISIX ADC 间歇性同步异常。
- 加强 Kubernetes Secret 安全管理。
- 限制公网管理端口访问。
- 轮换实验过程中已经披露的私钥和管理员密码（应优先处理；未确认已经轮换）。

本篇记录到此结束，后续继续开展 Argo CD、Argo Rollouts 及金丝雀发布相关实验。
