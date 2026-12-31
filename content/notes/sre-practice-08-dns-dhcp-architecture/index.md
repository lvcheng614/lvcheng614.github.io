---
title: "SRE 实践 08：基于 DNSMasq、DHCP 与公网 DNS 的内外网域名解析架构"
description: "从逐台维护 hosts 到集中式 DNS 管理，构建云上实验环境的统一域名解析体系。"
slug: sre-practice-08-dns-dhcp-architecture
draft: false
categories: [SRE 实践]
tags: [DNS, DNSMasq, DHCP, Nginx, APISIX, Kubernetes]
---

## 1. 背景与目标

云上实验环境包含独立部署的 Jenkins、GitLab、统一运维平台以及 Kubernetes 集群。早期通过客户端 hosts 文件维护域名映射，每增加一个服务或变更入口地址，都可能需要修改多台机器的配置。随着服务数量增加，这种方式的维护成本逐渐显现。

本次实践梳理已有的公网 DNS、内网 DNSMasq、云上 DHCP 选项集和统一网关，明确各组件的职责，并讨论进一步简化域名配置的方法。本文使用 example.com、lab.test、文档示例公网地址及虚构私网地址代替实际环境信息。示例配置不是生产配置的逐字复制。

## 2. 公网访问架构

```text
外部客户端
    ├─ 本地 hosts（可选的静态覆盖）
    └─ 递归 DNS → 公网权威 DNS
                    │
               返回入口 IP
                    │
客户端 ── HTTP/HTTPS ── Nginx Gateway
                          ├─ Jenkins
                          ├─ GitLab
                          ├─ 运维平台
                          └─ APISIX → Kubernetes Service → Pod
```

公网权威 DNS 负责维护域名记录，客户端通常通过递归解析器获得结果，而不是每次直接访问权威服务器。Nginx Gateway 负责接收业务连接，APISIX 负责集群内应用路由。DNS 查询不经过 HTTP 网关，DNS 服务也不负责转发 HTTP 流量。

例如，在云 DNS 控制台维护以下示例 A 记录：

| 主机记录 | 类型 | 记录值 | TTL |
|---|---|---|---|
| `*` | A | `203.0.113.10` | 600 秒 |

新增 `jenkins.example.com`、`gitlab.example.com` 等一级子域名时，可以复用泛域名记录，并在网关配置相应路由。精确记录可能覆盖泛域名匹配，因此入口 IP 变化时，需要检查是否残留指向旧地址的精确记录。TTL 表示 DNS 记录的缓存有效期，修改记录并不意味着所有递归解析器立即更新。

## 3. 内网域名解析架构

内网服务之间同样需要稳定的域名，例如 Jenkins 访问 GitLab。逐台修改 `/etc/hosts` 虽然简单，但不适合持续扩展的环境。

```text
配置下发链路：
云 VPC DHCP Options Set
    ↓ DNS 服务器地址
Linux NetworkManager（使用 DHCP）
    ↓ 管理系统 DNS 配置
/etc/resolv.conf

运行时查询链路：
Jenkins / GitLab / 其他服务器
    ↓ 系统域名解析（未命中本地 hosts 时）
DNSMasq :53（10.20.0.10）
    ├─ 本地规则 → 返回内网入口地址
    └─ 其他域名 → 上游 DNS（按配置转发）

业务访问链路：
Jenkins → 内网入口 Nginx → GitLab
```

DHCP 选项集负责分发 DNS 服务器地址，不负责直接修改远端文件，也不参与每次 DNS 查询。Linux 网络管理组件接收配置后，按照系统设置管理解析器配置。DNSMasq 才是实际响应 DNS 查询的服务。

## 4. DNSMasq 配置实践

在统一入口服务器上部署 DNSMasq，通过主配置文件加载独立配置目录：

```ini
conf-dir=/etc/dnsmasq.d,.rpmnew,.rpmsave,.rpmorig
```

示例文件 `/etc/dnsmasq.d/lab.conf`：

```ini
listen-address=127.0.0.1,10.20.0.10
address=/jenkins.lab.test/10.20.0.10
address=/gitlab.lab.test/10.20.0.10
host-record=apisix.lab.test,10.20.0.10
cname=nexus.apisix.lab.test,apisix.lab.test
cname=grafana.apisix.lab.test,apisix.lab.test
```

这里的 `address` 将匹配的域名及其子域名映射到指定地址；`host-record` 定义主机记录；`cname` 定义别名。DNSMasq 加载这些规则后提供解析服务，而不是每次请求都重新读取配置文件。

若所有 APISIX 子域名都应指向同一入口，可考虑用以下规则替代该域名下逐项维护的记录：

```ini
address=/apisix.lab.test/10.20.0.10
```

这是简化方案，并非本次已经实施的变更。采用前应检查现有精确记录、别名、上游转发策略及业务需求，避免扩大匹配范围导致意外解析。

检查并应用配置（适用于 systemd 管理的 DNSMasq）：

```bash
dnsmasq --test
systemctl restart dnsmasq
systemctl status dnsmasq --no-pager
ss -luntp | grep ':53'
```

应通过安全组及主机防火墙限制 DNS 服务仅供授权内网客户端使用，避免将递归解析服务暴露至公网。DNS 通常使用 UDP 53，也需要考虑 TCP 53。

## 5. DHCP 选项集与客户端验证

在云 VPC 中配置 DHCP 选项集，将内网 DNSMasq 地址分发给关联网络中的客户端。已有实例何时取得新配置取决于 DHCP 租约及网络管理方式，不应假设控制台修改后立即生效。

客户端检查：

```bash
nmcli device show
cat /etc/resolv.conf
getent hosts gitlab.lab.test
dig @10.20.0.10 gitlab.lab.test +short
```

直接指定 DNS 服务器的 dig 查询用于验证服务端解析规则；getent 用于检查客户端系统实际解析结果。若两者不同，需要检查 hosts、NSS 配置和本机缓存。

对于 Kubernetes Pod，还应检查 CoreDNS 的转发配置以及 Pod 内的 resolv.conf，不能直接假定 Pod 和宿主机采用相同的 DNS 路径。

## 6. 四种域名映射方式对比

| 范围 | 配置位置 | 通配符 | 生效范围 |
|---|---|---|---|
| 外部客户端 | Windows hosts | 不支持 | 本机 |
| 公网 | 云 DNS 控制台 | 支持泛域名记录 | 使用该 DNS 体系的客户端 |
| 内部客户端 | Linux /etc/hosts | 不支持 | 本机 |
| 内网 | DNSMasq 配置文件 | 支持后缀匹配规则 | 使用该 DNS 服务的客户端 |

需要注意，DNSMasq 的 `addn-hosts` 所加载的 hosts 格式文件本身也不支持通配符。支持后缀匹配的是 `address` 等配置指令。

四种方式都能帮助建立域名与地址的映射关系，但本机静态映射和集中式 DNS 服务的实现机制不同。

## 7. 分层排障方法

```bash
# 检查客户端实际解析结果
getent hosts gitlab.lab.test

# 直接验证内网 DNS
nslookup gitlab.lab.test 10.20.0.10

# 检查公网 DNS 返回值
dig @223.5.5.5 jenkins.example.com A +short

# 绕过 DNS，保留 HTTP Host / HTTPS SNI 测试入口
curl --noproxy '*' --resolve jenkins.example.com:443:203.0.113.10 -v https://jenkins.example.com/

# 检查网关日志（容器名称以实际环境为准）
docker logs --tail 100 nginx-gateway
```

以上地址为示例，执行时应替换为实际环境参数。排障时先区分解析错误、连接错误、网关转发错误和应用错误，再逐层验证，避免把所有访问异常都归因于 DNS。

## 8. 架构改进与总结

集中式 DNS 配合 DHCP 选项集，可以减少客户端 hosts 文件的重复维护；公网泛域名解析配合统一网关，可以减少新增服务时的公网记录维护工作。但集中式 DNS 同样引入了可用性依赖，需要关注服务健康、上游转发、缓存以及故障切换。公网 DNS 备用地址也不等于能够解析私有域名的备用服务。

对于公网入口 IP 可能变化的环境，后续可以通过云 API 自动更新 DNS 记录并进行解析验证。对于内网 DNS，可以进一步研究冗余部署及监控。这些属于后续改进方向，不代表本次已经完成。

本次实践的核心收获是明确三条独立链路：DHCP 下发配置、DNS 查询地址、网关转发业务流量。只有区分它们，才能在复杂云原生环境中快速定位故障。
