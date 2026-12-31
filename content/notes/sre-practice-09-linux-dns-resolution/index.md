---
title: "SRE 实践 09：深入 Linux 域名解析机制——从 NetworkManager 到 glibc/NSS"
description: "结合真实故障，梳理 DHCP、NetworkManager、glibc、NSS 与 DNSMasq 的职责和排障路径。"
slug: sre-practice-09-linux-dns-resolution
draft: false
categories: [SRE 实践]
tags: [Linux, DNS, glibc, NSS, NetworkManager, DNSMasq, DHCP]
---

## 1. 背景：从配置正确到理解运行机制

在一次云上实验环境的 HTTP 502/504 排查中，发现公网域名曾返回旧入口 IP，而内网域名采用另一套解析体系。此前已经能够配置 hosts、DNSMasq 和 DHCP，但仍有几个值得深入的问题：谁负责接收 DHCP 配置？谁读取 hosts？应用程序如何找到 DNS 服务器？为什么 nslookup 与 curl 的结果可能不同？

本文以采用 glibc 和 NetworkManager 的 Linux 环境为例，将网络配置与运行时解析拆开研究。所有域名和地址均为脱敏示例，不代表实际部署配置。

## 2. 两条独立的链路

```text
配置下发链路（控制面）
云平台 DHCP 选项集
        |
        v
DHCP 服务 -- DHCP 选项 --> NetworkManager / DHCP 客户端
                                   |
                                   v
                          系统 DNS 配置
                          /etc/resolv.conf（常见方式）

运行时解析链路（查询过程）
应用程序 --> getaddrinfo() --> glibc / NSS
                                  |
                          /etc/nsswitch.conf
                                  |
                         hosts: files dns
                           /           \
                 NSS files             NSS dns
                     |                     |
                 /etc/hosts         /etc/resolv.conf
                     |                     |
                命中则返回           DNS 查询 TCP/UDP 53
                                           |
                                     DNSMasq 服务
                                           |
                                已加载的 lab.conf 规则
                                           |
                                       返回 IP
```

第一条链路负责配置系统使用哪个 DNS 服务器，第二条链路负责在应用需要解析域名时获得地址。DHCP 不会远程编辑客户端文件，DNSMasq 也不参与客户端 HTTP 流量转发。

## 3. DHCP 与 NetworkManager

DHCP 除了提供地址租约，还可以通过选项传递默认网关、DNS 服务器等信息。DHCPv4 的 Option 6 用于传递 DNS 服务器地址。云平台的 DHCP 选项集属于集中管理配置的方式，而不是每台 Linux 服务器上的独立配置文件。

NetworkManager 是 Linux 网络管理软件，可以管理网卡、连接配置、IP、路由和 DNS。它可以通过 DHCP 客户端获得参数，再根据本机配置管理解析器设置。

```bash
systemctl status NetworkManager
nmcli connection show --active
nmcli device show
nmcli device show | grep -E 'IP4.DNS|IP4.GATEWAY'
ls -l /etc/resolv.conf
cat /etc/resolv.conf
```

示例：

```text
nameserver 10.20.30.10
nameserver 10.20.30.11
```

不同发行版可能由 systemd-resolved、其他网络管理器或静态配置管理 DNS；resolv.conf 也可能是符号链接。因此不能一概认为该文件总由 NetworkManager 直接写入。手工修改受管理的文件还可能在网络重连后被覆盖。

## 4. glibc、getaddrinfo 与 NSS

glibc 是 GNU C 标准库，为应用程序提供大量基础接口，其中 getaddrinfo() 可用于将主机名和服务名转换成可供 socket 使用的地址信息。它不是独立运行的 DNS 守护进程。

NSS（Name Service Switch）是名称服务切换机制，可以根据配置选择不同的信息来源。它不仅涉及主机名，也涉及用户和组等信息。

```bash
rpm -q glibc
getconf GNU_LIBC_VERSION
grep '^hosts:' /etc/nsswitch.conf
```

典型简化配置：

```text
hosts: files dns
```

这里的 files 表示查询本地 hosts，dns 表示使用 DNS 解析机制。按照这条简化规则，在本地匹配成功时通常直接返回；未匹配时再查询 DNS。实际系统还可能包含 resolve、myhostname、mdns 等来源以及特殊返回动作，应以实际配置为准。

部分应用（例如采用独立 DNS 实现的程序、浏览器安全 DNS 或代理远端解析）不一定遵循上述完整路径。

## 5. hosts 与 resolv.conf 的区别

| 文件 | 职责 | 示例 |
|---|---|---|
| /etc/hosts | 本机静态名称映射 | 10.20.30.10 gitlab.lab.test |
| /etc/resolv.conf | 指定 DNS 解析器及相关选项 | nameserver 10.20.30.10 |
| /etc/nsswitch.conf | 指定名称服务来源与顺序 | hosts: files dns |

hosts 记录的是域名对应的地址，resolv.conf 记录的则是向谁查询。两者不能互相替代。

hosts 支持一行多个完整主机名，但不支持通配符解析。例如 `*.apisix.lab.test` 不会匹配所有子域名。

## 6. DNSMasq 服务端如何处理查询

实验环境在独立入口服务器上部署 DNSMasq，为其他服务器提供集中式内网域名解析。示例配置如下：

```ini
# /etc/dnsmasq.d/lab.conf
host-record=gitlab.lab.test,10.20.30.10
address=/apisix.lab.test/10.20.30.10
```

host-record 提供精确记录，address 指令可覆盖指定域名及其子域名的地址解析。DNSMasq 在启动或重新加载适用配置时建立规则，处理查询时使用已加载的配置，而不是每次请求都重新读取整个配置文件。修改主配置或配置目录中的规则后，通常需要重启服务使其生效；SIGHUP 并不会重新读取主配置文件。

```bash
cat /etc/dnsmasq.d/lab.conf
grep '^conf-dir=' /etc/dnsmasq.conf
dnsmasq --test
ss -lntup | grep ':53'
systemctl status dnsmasq
```

如果服务采用容器部署，应改用对应的容器日志和配置挂载检查方式。变更前先验证配置并评估影响。

## 7. 为什么 nslookup 和 curl 的结果可能不同？

| 工具 | 典型查询方式 |
|---|---|
| nslookup | 直接查询 DNS 服务器，不读取客户端 hosts |
| dig | 直接查询 DNS 服务器，不读取客户端 hosts |
| getent ahostsv4 | 按系统 NSS 机制获取 IPv4 地址 |
| ping | 通常使用系统解析机制 |
| curl | 通常使用系统解析机制，也可能采用其他解析后端或代理 |

以下是可重复的对照实验设计，而非本次故障中已经验证的 hosts 命中结论。假设客户端 hosts 中的测试域名指向 10.20.30.20，而 DNSMasq 中同名记录指向 10.20.30.10：

```bash
getent ahostsv4 gitlab.lab.test
dig @10.20.30.10 gitlab.lab.test A +short
nslookup gitlab.lab.test 10.20.30.10
curl --noproxy '*' -v --connect-timeout 5 http://gitlab.lab.test/
```

在 hosts 优先且应用使用系统解析的情况下，getent 可能返回 10.20.30.20，而直接 DNS 查询返回 10.20.30.10。curl 的详细输出可用于观察实际尝试连接的地址。

需要注意，直接查询 DNS 不读取客户端 hosts，并不意味着 DNS 服务器本身不能使用自己的 hosts 文件作为数据来源。

## 8. 实际排障顺序

```text
域名访问失败
  |
  +-- getent：系统解析结果是否正确？
  |      +-- 检查 hosts / nsswitch.conf
  |
  +-- dig：指定 DNS 服务器的结果是否正确？
  |      +-- 检查 resolv.conf / DHCP / DNSMasq / DNS 缓存
  |
  +-- curl -v：实际连接的 IP 是否正确？
  |      +-- 检查代理设置、连接超时及 TLS
  |
  +-- IP 正确但业务失败？
         +-- 检查 Nginx / APISIX / 上游服务及日志
```

必要时可以用 curl 的 --resolve 临时指定地址，同时保留 HTTP Host 和 HTTPS SNI，帮助隔离 DNS 问题：

```bash
curl --noproxy '*' -v --resolve app.example.com:443:203.0.113.10 https://app.example.com/
```

以上公网地址为文档保留地址，仅用于演示命令结构。排障时应替换成经过确认的目标地址。

在本次真实故障中，直接 DNS 查询曾返回旧公网地址；调整 DNS 记录并等待后访问恢复。开启代理与关闭代理时分别出现不同错误，但具体生成 502 的代理组件没有得到最终确认，也没有证据证明故障由客户端 hosts 引起。

## 9. 总结

本次学习将 Linux 域名解析拆分成三个层次：NetworkManager 管理网络配置，glibc/NSS 为采用系统解析的应用选择名称服务，DNSMasq 提供集中式 DNS 查询服务。

日常工作可以记住四个配置位置：外部客户端 hosts、公网 DNS 控制台、内部 Linux hosts、内网 DNSMasq 配置。hosts 只提供精确静态映射，DNS 服务可以配置泛域名规则。

通过区分系统解析结果、DNS 查询结果和实际业务连接路径，可以避免将所有访问异常都归因于网关或 DNS，并更快定位真正的故障环节。
