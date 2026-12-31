---
title: "SRE 实践 07：从 HTTP 502 与 504 排查 DNS、代理与网关故障"
description: "通过真实故障复现，区分 DNS 解析、代理连接与上游服务异常。"
slug: sre-practice-07-http-502-504-dns
draft: false
categories: [SRE 实践]
tags: [DNS, Nginx, HTTP, Kubernetes, 故障排查]
---

## 1. 实验背景

实验环境采用云服务器、Nginx Gateway、APISIX 和 Kubernetes 构建统一访问入口。部分服务器使用抢占式实例，重新创建后可能发生公网 IP 变化，独立部署的服务也可能暂时不可用。

一次巡检中，运维平台出现 HTTP 502，Jenkins 出现 HTTP 504。两个现象看似相似，实际故障点不同。本文记录排查过程。所有域名和地址均使用示例值，不代表实际环境。

## 2. 访问链路

```text
客户端 → 域名解析 → 目标 IP → Nginx Gateway
                                  ├─ 运维平台
                                  ├─ Jenkins
                                  └─ APISIX → Kubernetes 应用
```

如果启用了代理，域名解析及 TCP 连接可能由代理链路中的组件完成。DNS 查询和 HTTP 请求是不同的过程：DNS 负责返回地址，网关负责转发业务流量。

## 3. Jenkins 504：上游连接超时

浏览器访问 Jenkins 时返回 504。首先检查统一入口日志：

```bash
docker logs --tail 100 nginx-gateway
```

日志关键特征为 `upstream timed out ... while connecting to upstream`，说明网关连接上游时发生超时。

进一步检查上游网络和端口（示例地址）：

```bash
ping -c 3 192.0.2.20
ssh -o ConnectTimeout=5 user@192.0.2.20
curl --noproxy '*' -v --connect-timeout 5 http://192.0.2.20:8080/
```

结合云实例状态，最终确认 Jenkins 所在抢占式服务器尚未重新创建。这里不需要优先排查 Kubernetes Pod 或 DNS：请求已经到达网关，日志指出了上游连接阶段的问题。

单独的 ping 失败不能证明主机不存在，因为 ICMP 可能被过滤；应结合端口探测、网关日志和云控制台状态判断。

## 4. 运维平台 502：从应用层转向 DNS

另一个故障表现为浏览器返回 502。首先在入口服务器本地验证网关和后端 API，结果均返回 HTTP 200，说明至少本地测试路径正常。

接下来绕过 curl 代理配置，检查域名访问：

```bash
curl --noproxy '*' -sv --max-time 10 http://ops.example.com/ -o /dev/null
```

输出显示客户端尝试连接旧公网 IP，最终超时。对比云实例当前公网 IP，确认解析结果与实际入口地址不一致。

在阿里云 ECS 上，可以在允许访问实例元数据的情况下查询公网地址；启用 IMDSv2 强制模式时需要先获取令牌，也可直接使用云控制台核对。

```bash
curl --noproxy '*' -sS --max-time 5 \
  http://100.100.100.200/latest/meta-data/eipv4
```

## 5. DNS 对照实验

分别查询默认 DNS 和指定公共递归 DNS：

```bash
dig ops.example.com +short
dig @223.5.5.5 ops.example.com +short
dig @119.29.29.29 ops.example.com +short
```

实验中，默认解析器曾返回旧地址，而指定的公共 DNS 已返回新地址。Windows 上也使用 `nslookup` 检查过 DNS 返回结果。

```powershell
nslookup ops.example.com
```

`nslookup` 和 `dig` 不经过客户端 hosts 文件，直接向 DNS 服务器查询。但 DNS 服务器自身仍可能使用缓存或本地配置。

DNS 记录示意：

| 记录 | 地址 | 含义 |
|---|---|---|
| ops.example.com | 198.51.100.10 | 旧入口地址 |
| *.example.com | 198.51.100.20 | 新入口地址 |

精确记录存在时，泛域名记录通常不会替代该精确名称。实验中删除不再需要的精确 A 记录，保留正确的泛域名记录，等待缓存更新后访问恢复。

本次配置 TTL 为 600 秒。TTL 表示 DNS 记录允许被缓存的时间，并不保证所有客户端在同一时刻刷新；应用缓存、递归解析器和代理的解析行为也可能影响结果。

## 6. 代理开关对照复现

为了验证故障现象，将测试域名重新指向旧地址，并对比两种访问方式：

| 访问方式 | 观察结果 |
|---|---|
| 开启系统代理 | 浏览器出现 HTTP 502 |
| 关闭系统代理 | 浏览器连接超时 |

这一结果说明相同的错误目标地址，在不同访问链路下可能表现为不同错误。代理可能将连接失败转换为 HTTP 网关错误。

本次没有取得代理内部日志，因此无法确认具体由哪个组件生成 502，也不能直接将该错误归因于入口 Nginx 或内网 DNSMasq。

## 7. 502 与 504 的区别

| 状态码 | 含义 | 排查重点 |
|---|---|---|
| 502 Bad Gateway | 网关收到无效上游响应，或代理实现将某些上游连接错误映射为 502 | 上游连接、协议、进程、代理日志 |
| 504 Gateway Timeout | 网关未及时获得所需的上游响应 | 连接超时、响应超时、网络、上游负载 |

不能仅凭状态码断定故障组件。应先确定错误由哪一层返回，再检查该层与上游之间的连接。

## 8. 可复用排障流程

```text
观察浏览器错误
  → 确认是否启用代理
  → 查询域名解析结果并核对实际入口 IP
  → 检查入口端口及网关日志
  → 从网关所在主机探测上游
  → 检查云实例或 Kubernetes 工作负载
  → 修复后重新验证完整访问链路
```

Linux 系统解析与直接 DNS 查询可通过以下命令对照：

```bash
getent hosts ops.example.com
cat /etc/hosts
cat /etc/resolv.conf
grep '^hosts:' /etc/nsswitch.conf
dig ops.example.com +short
```

如需隔离 DNS 问题，可使用 curl 临时指定目标 IP，同时保留 HTTP Host 和 HTTPS SNI：

```bash
curl --noproxy '*' --resolve ops.example.com:443:198.51.100.20 \
  -v https://ops.example.com/
```

## 9. 总结

本次故障中，Jenkins 504 的原因是上游实例尚未恢复；运维平台访问异常则确认存在旧公网 IP 的 DNS 解析问题，代理开关改变了故障表现。具体 502 生成组件仍未确认。

SRE 排障的核心不是根据错误码猜测原因，而是通过 DNS 查询、连接测试、日志和实例状态逐层缩小故障范围。对于公网 IP 可能变化的实验环境，实例恢复后还应验证 DNS 记录、网关入口及业务访问是否一致。
