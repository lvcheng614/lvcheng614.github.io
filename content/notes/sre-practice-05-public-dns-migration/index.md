---
title: "SRE 运维实践（五）：从本地 hosts 到公网 DNS——Kubernetes 实验室域名架构迁移"
description: "记录 Kubernetes 实验室从客户端 hosts、临时隧道和内部测试域名，迁移到公网 DNS 与统一三级子域名体系的设计、实施和验证过程。"
date: 2026-12-28
slug: "sre-practice-05-public-dns-migration"
categories:
  - SRE 运维实践
  - Kubernetes
tags:
  - DNS
  - 阿里云
  - Kubernetes
  - Ingress
  - 网络架构
  - 运维自动化
---

> 本文记录一次 Kubernetes 实验室公网域名架构迁移。文章聚焦 DNS 与域名规划，不展开泛域名证书签发和 APISIX 多应用路由实现；证书自动化与统一公网入口分别在本系列相邻文章中讨论。为满足公开发布要求，真实域名、公网地址、账号信息和基础设施标识均使用示例值替代。

## 一、背景：为什么要从 hosts 迁移到公网 DNS

在公网域名条件尚不具备时，实验室采用了一套能够工作的临时访问方案：

- 在个人电脑的 `hosts` 文件中维护测试域名与入口地址的映射。
- Kubernetes 内部通过 Ingress 配置对应的 Host 规则。
- 部分管理页面通过 PowerShell 临时建立端口转发或访问隧道。
- 新增应用时，需要同时考虑客户端解析、集群入口规则和本地访问方式。

这套方式适合封闭实验环境，也便于快速验证。但随着 YunOps、Argo CD、Rancher、RAGFlow、Grafana 等系统逐渐增多，维护成本开始上升。

典型问题包括：

1. **客户端配置分散。** 更换电脑或浏览器环境后，可能需要重新维护 hosts。
2. **域名配置重复。** 客户端解析和 Kubernetes Ingress 都需要维护相应信息。
3. **访问路径不统一。** 有的系统走公网入口，有的依赖临时隧道。
4. **排障边界不清。** 域名解析、入口代理、Ingress Host 和应用自身响应容易混在一起判断。
5. **扩展成本增加。** 新增一个系统时，需要确认多处配置是否同步。

当正式公网域名可以使用后，继续把 hosts 当作主要解析手段就没有必要了。更合理的做法是让公网 DNS 负责域名解析，让入口网关和 Kubernetes 负责后续流量转发。

## 二、迁移目标与设计原则

本次迁移希望形成以下结构：

```text
用户浏览器
    |
    | 访问 app.example.net
    v
公网 DNS
    |
    | 将域名解析到统一公网入口
    v
公网入口服务器 / 网关
    |
    | 根据协议、端口和 Host 转发
    v
Kubernetes 入口层
    |
    | Ingress / APISIX 路由
    v
Service
    |
    v
Pod
```

迁移遵循四个原则：

- **解析统一：** 客户端使用正常 DNS 解析，不再依赖逐台电脑维护 hosts。
- **域名统一：** 应用统一使用一个注册域名下的三级子域名。
- **职责分层：** DNS 只负责名称解析，不承担应用路由。
- **渐进迁移：** 先建立公网解析，再逐个迁移应用入口并验证，避免一次性切换所有系统。

需要特别说明：公网 DNS 解析成功，并不代表应用一定能够访问。它只说明域名能够解析到目标地址，后续还要经过公网网络、安全组、入口代理、Ingress、Service 和应用本身。

## 三、域名规划：从测试域名迁移到三级子域名

旧环境中使用过类似下面的内部测试域名：

```text
argocd.apisix.lab.test
rancher.apisix.lab.test
grafana.apisix.lab.test
```

迁移后，统一使用注册域名下的三级子域名。公开文章中使用 `example.net` 作为脱敏示例：

| 系统 | 迁移前示例 | 迁移后示例 |
|---|---|---|
| Argo CD | `argocd.apisix.lab.test` | `argo.example.net` |
| Rancher | `rancher.apisix.lab.test` | `rancher.example.net` |
| YunOps | 本地测试入口 | `yunops.example.net` |
| RAGFlow | 内部测试域名 | `ragflow.example.net` |
| Grafana | 内部测试域名 | `grafana.example.net` |
| Kibana | 内部测试域名 | `kibana.example.net` |
| MinIO Console | 内部测试域名 | `minio.example.net` |

这里的“三级域名”是按域名标签数量理解的，例如 `argo.example.net`。旧示例 `argocd.apisix.lab.test` 有四个标签。统一命名后，域名更短，也更容易识别应用归属。

域名命名建议：

- 使用应用或平台名称，避免把临时环境名写进长期域名。
- 管理控制台和 API 入口尽量区分清楚，例如 `minio.example.net` 与 `minio-api.example.net`。
- 为后续扩展预留命名空间，避免同一名称被多个系统复用。
- 不要把内部服务名、Pod 名称或节点名直接暴露为公网域名。

## 四、DNS 设计：使用通配符记录统一解析

本次方案使用一条通配符 DNS 记录，将多个一级子域名指向同一个公网入口。

示例记录：

| 主机记录 | 记录类型 | 记录值 | 用途 |
|---|---|---|---|
| `*` | A | `203.0.113.10` | 将未单独配置的一级子域名指向统一公网入口 |
| `@` | A | `203.0.113.10` | 仅在确实需要访问根域名时配置 |

`203.0.113.10` 是文档示例地址，实际部署时应替换为自己的公网入口地址。

通配符记录带来的好处是：新增一个一级子域名时，通常不必再单独创建一条 A 记录。例如：

```text
argo.example.net
yunops.example.net
ragflow.example.net
grafana.example.net
kibana.example.net
```

这些名称可以通过 `*.example.net` 解析到同一个入口地址。

但必须理解通配符 DNS 的边界：

1. **通配符只解决解析。** 它不会自动创建 Nginx 虚拟主机、Kubernetes Ingress 或 APISIX Route。
2. **根域名需要单独考虑。** `*.example.net` 不等同于 `example.net`，根域名是否配置 A 记录要按实际需求决定。
3. **显式记录优先。** 如果某个子域名存在单独记录，应检查它是否与通配符目标冲突。
4. **DNS 有缓存。** 修改记录后，客户端和递归 DNS 服务器可能仍缓存旧结果，需要结合 TTL 判断。
5. **通配符不是无限层级匹配规则。** 不要假设任意多级子域名都能按预期匹配。

本次迁移的核心是把多个应用的域名解析统一指向入口，而不是让 DNS 直接区分每一个 Kubernetes Service。

## 五、实施步骤与验证方法

### 5.1 配置公网 DNS

在域名 DNS 控制台中新增或调整 A 记录。生产环境应先核对域名归属、记录类型、记录值和 TTL，再提交变更。

示例：

```text
主机记录：*
记录类型：A
记录值：<公网入口 IPv4>
TTL：按业务要求设置
```

不要把 AccessKey、Secret、控制台登录信息或 DNS API 凭据写入博客、Git 仓库和公开脚本。

### 5.2 使用 dig 验证解析

```bash
# 查询一个具体的公网子域名
dig +short argo.example.net

# 查询另一个子域名
dig +short yunops.example.net

# 查看完整 DNS 应答，确认记录类型和 TTL
dig yunops.example.net A
```

预期是相关子域名解析到统一公网入口地址。

如果查询结果为空或仍然指向旧地址，按以下顺序检查：

1. DNS 控制台中的主机记录是否填写正确。
2. 记录类型是否为 A，记录值是否正确。
3. 查询的域名是否属于当前 DNS 托管区域。
4. 是否存在同名显式记录覆盖通配符记录。
5. 是否受到本地 DNS 缓存或上游递归 DNS 缓存影响。

可以分别指定公共递归 DNS 进行对照：

```bash
dig @223.5.5.5 yunops.example.net A
dig @1.1.1.1 yunops.example.net A
```

不同递归 DNS 的结果短时间内不一致时，应结合 TTL 和权威 DNS 应答判断，不要仅凭一次查询就认定记录配置失败。

### 5.3 检查客户端是否仍被 hosts 覆盖

Windows 客户端可以检查 hosts 文件：

```powershell
notepad C:\Windows\System32\drivers\etc\hosts
```

如果其中还存在与公网域名相同的旧映射，系统可能优先使用本地 hosts，而不是查询公网 DNS。确认不再需要后，再备份并清理旧记录。

清理后刷新 Windows DNS 缓存：

```powershell
ipconfig /flushdns
```

再查询：

```powershell
nslookup yunops.example.net
```

注意：不要为了验证公网 DNS 而删除仍服务于其他内部实验的 hosts 条目。应只处理已经迁移、且确认不再依赖本地映射的记录。

### 5.4 验证 HTTP 入口，而不是只看 DNS

解析成功后，再检查 HTTP 响应：

```bash
curl -I --connect-timeout 5 http://argo.example.net/
curl -I --connect-timeout 5 http://yunops.example.net/
```

如果域名已经解析到入口，但请求超时或返回错误，应继续检查入口服务、安全组、端口监听、Host 路由和后端服务。

本次实验中，对多个应用域名进行了批量 HTTP 探测。返回结果并不完全相同，出现过 `200`、`302`、`301`、`401`、`403` 和 `404` 等状态码。

这些状态码不能简单地全部归类为 DNS 故障：

| 状态码 | 常见含义 | 下一步检查方向 |
|---|---|---|
| 200 | 请求成功 | 检查页面和业务功能是否完整 |
| 301 / 302 | 重定向 | 检查 Location、协议和登录跳转 |
| 401 | 未认证 | 检查登录状态和认证机制 |
| 403 | 请求被拒绝 | 检查权限、访问策略和应用限制 |
| 404 | 路径或资源不存在 | 检查 URL、Host 路由和应用上下文路径 |
| 502 | 网关无法获得有效上游响应 | 检查上游地址、端口和连接状态 |
| 503 | 服务暂不可用 | 检查后端健康状态和可用副本 |

例如，某些管理 API 在未携带认证信息时返回 `401` 或 `403`，并不意味着 DNS 没有生效。某个应用根路径返回 `404`，也可能是应用要求访问特定上下文路径。

## 六、DNS、入口网关和 Ingress 的职责边界

这次迁移最重要的架构认知，是把三个层次分开。

| 层次 | 主要职责 | 典型对象 |
|---|---|---|
| DNS | 将域名解析为 IP 地址 | A 记录、CNAME、通配符记录 |
| 入口网关 | 接收连接并转发流量 | Nginx、APISIX Gateway |
| Kubernetes 路由 | 根据 Host 和 Path 选择后端 Service | Ingress、ApisixRoute |

以 `argo.example.net` 为例：

```text
浏览器访问 argo.example.net
          |
          v
DNS 查询
          |
          v
得到公网入口 IP
          |
          v
公网入口网关接收请求
          |
          v
Kubernetes APISIX Gateway
          |
          v
匹配 argo.example.net 对应的路由
          |
          v
argocd-server Service
          |
          v
Argo CD Pod
```

DNS 不知道 Kubernetes 中有哪些 Service，也不会因为创建了一条 A 记录就自动生成 Ingress。

同样，Kubernetes 中存在 Ingress，也不代表公网 DNS 已经指向正确的入口地址。

因此，新增应用时应分别确认：

- DNS 是否能解析到目标入口。
- 公网入口是否能够接收请求。
- 网关是否存在对应 Host 和 Path 路由。
- Kubernetes 后端 Service 是否存在且有可用 Endpoint。
- 应用是否要求特定路径、认证或请求头。

## 七、迁移过程中的经验与注意事项

### 7.1 不要同时依赖多套解析方式

公网 DNS 已经承担正式域名解析职责后，应逐步清理已经失效的本地 hosts 映射，避免客户端继续命中旧地址。

但内部实验域名可以保留在独立的内部 DNS 或 hosts 管理范围内，不能为了统一而破坏仍在使用的测试环境。

### 7.2 通配符 DNS 不等于通配符路由

`*.example.net` 只会把匹配的域名解析到入口 IP。入口层仍需要明确知道请求应该转发到哪个系统。

新增 `newapp.example.net` 时，仍需创建对应的网关或 Ingress 路由，并验证后端服务。

### 7.3 迁移应当分批进行

建议顺序：

1. 先配置公网 DNS。
2. 验证多个子域名解析结果。
3. 为一个低风险应用新增公网入口。
4. 验证 HTTP 请求和后端路由。
5. 再逐步迁移其他应用。
6. 最后清理不再使用的旧域名和客户端解析记录。

这样可以将 DNS 问题与应用路由问题分开，降低一次性变更多个系统带来的排障难度。

### 7.4 管理面服务不应无条件公开

统一域名入口不代表所有管理系统都应该对互联网开放。Rancher、Argo CD、Grafana、Kibana、MinIO 等系统应根据实际用途配置身份认证、访问控制和网络限制。

DNS 解决的是可达性问题，不是访问授权问题。

## 八、迁移验收清单

| 检查项目 | 验收方法 | 目标 |
|---|---|---|
| 公网 A 记录 | `dig +short` | 解析到预期公网入口 |
| 通配符解析 | 查询多个不同子域名 | 指向统一入口 |
| 客户端 hosts | 检查旧映射 | 不再依赖已迁移域名的旧记录 |
| DNS 缓存 | `ipconfig /flushdns`、`nslookup` | 查询结果符合预期 |
| HTTP 入口 | `curl -I` | 获得符合应用预期的 HTTP 响应 |
| 应用路由 | 浏览器访问 | Host 能匹配正确应用 |
| 后端服务 | 检查 Service 和 Endpoint | 后端具备服务能力 |

本次实验已经确认了公网域名解析指向统一入口的方案，并完成了多个应用域名的 HTTP 探测。对于返回非 200 的应用，仍需结合应用路径、认证和后端状态单独判断，不能将所有状态码都当成迁移失败。

## 九、总结

这次改造的核心不是把一批测试域名换成正式域名，而是调整整个实验室的名称解析和访问管理方式。

改造前，客户端 hosts、临时 PowerShell 隧道和 Kubernetes 内部 Ingress 需要共同维护，新增应用时容易出现多处配置不一致。

改造后，公网 DNS 统一负责域名解析，多个应用通过三级子域名指向统一入口；入口网关和 Kubernetes Ingress 再负责实际流量分发。

这次实践沉淀出三个结论：

1. **DNS 负责找到入口，Ingress 负责找到应用。** 两者不能混为一谈。
2. **通配符 DNS 可以降低域名维护成本，但不会自动生成应用路由。**
3. **公网域名迁移必须分层验证。** 解析成功、端口可达、路由匹配和应用正常是不同的验收阶段。

完成 DNS 和域名规划后，下一步就是梳理统一公网入口：Nginx Gateway 如何与 APISIX Gateway 协作，APISIX Ingress Controller 如何将 Kubernetes 路由资源同步到网关，以及不同应用的 HTTP、HTTPS 和上游协议如何配置。

---

**系列文章**

- SRE 运维实践（四）：基于 acme.sh、AliDNS 与 APISIX 的泛域名 HTTPS 自动化
- **SRE 运维实践（五）：从本地 hosts 到公网 DNS——Kubernetes 实验室域名架构迁移**
- SRE 运维实践（六）：基于 Nginx Gateway 与 APISIX Ingress 的 Kubernetes 多应用统一公网入口

> 发布说明：本文使用脱敏示例域名和文档保留地址。实际部署时请替换为自己的域名和公网入口地址；不要将真实 AK/SK、证书私钥、服务器公网 IP、内网地址或账号信息提交到公开仓库。
