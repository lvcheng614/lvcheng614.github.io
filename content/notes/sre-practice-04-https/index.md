# SRE 运维实践（四）：基于 acme.sh、AliDNS 与 APISIX 的泛域名 HTTPS 自动化

> 通过 ACME DNS-01 验证申请 Let's Encrypt 泛域名证书，并将证书同步到 Kubernetes，由 APISIX 提供 HTTPS 入口。
>
> 本文基于个人 Kubernetes 运维实验室的实际改造过程整理。域名、账号、密钥及基础设施标识按公开发布要求处理；涉及凭据的命令使用占位符，不包含真实 AK/SK 或私钥。

## 一、背景：为什么需要泛域名证书

随着实验室公网域名体系建立，Argo CD 等应用需要通过浏览器从公网访问。如果每增加一个子域名就单独申请一张证书，会增加证书管理和续期工作。

本次实验使用泛域名证书，证书 SAN 包含主域名和泛域名：

- `yunjisuan.art`
- `*.yunjisuan.art`

泛域名证书通常覆盖一级子域名，例如 `argo.yunjisuan.art`，但不自动覆盖更深层级的 `a.b.yunjisuan.art`。

## 二、整体方案

| 组件 | 职责 |
|---|---|
| acme.sh | ACME 客户端，负责申请、安装和续期证书 |
| AliDNS API | 自动创建 DNS-01 验证记录 |
| Let's Encrypt | 公信 CA，签发 TLS 证书 |
| Kubernetes TLS Secret | 在集群中保存证书链和私钥 |
| APISIX Gateway | 接收 HTTPS 流量并终止 TLS |
| APISIX Ingress Controller | 监听 Kubernetes 入口资源并同步路由 |

```text
acme.sh
   |
   | ACME DNS-01 验证
   v
AliDNS API
   |
   | 创建临时 TXT 记录
   v
Let's Encrypt
   |
   | 验证域名控制权并签发证书
   v
证书与私钥
   |
   | 安装证书 / 执行部署钩子
   v
Kubernetes TLS Secret
   |
   v
APISIX HTTPS 入口
   |
   v
浏览器 HTTPS 访问
```

DNS-01 的核心是证明申请者能够控制域名 DNS。CA 要求在指定名称下发布 TXT 记录，验证通过后才签发证书。该方式适合申请泛域名证书，也不要求业务服务直接暴露 HTTP 验证目录。

## 三、准备 acme.sh 与 AliDNS API

### 3.1 安装 acme.sh

acme.sh 是轻量级 ACME 客户端，可以完成证书申请、安装和定期续期。

安装方式示例：

```bash
curl https://get.acme.sh | sh
```

安装后通常位于：

```text
/root/.acme.sh/
```

长期运行环境应通过可信渠道获取安装脚本，并在执行前检查来源及内容。

### 3.2 配置 AliDNS API 凭据

acme.sh 的 AliDNS DNS API 插件需要访问阿里云 DNS API，以便自动创建和清理 TXT 验证记录。

不要将 AK、SK 写入博客、Git 仓库、Shell 历史或公开脚本。建议使用权限受限的 RAM 身份，仅授予完成 DNS 记录管理所需的最小权限，并通过受保护的环境变量或安全凭据管理方式注入。

以下只展示变量名，不包含真实凭据：

```bash
export Ali_Key="<ALICLOUD_ACCESS_KEY_ID>"
export Ali_Secret="<ALICLOUD_ACCESS_KEY_SECRET>"
```

实际使用时，以当前 acme.sh 版本的 AliDNS DNS API 插件文档为准。完成申请后，注意保护 acme.sh 配置目录，因为其中可能保存 DNS API 凭据和账户信息。

## 四、申请 Let's Encrypt 泛域名证书

以下为泛域名 DNS-01 申请命令模板。执行前应确认 acme.sh 版本、DNS API 插件支持情况以及账户配置：

```bash
/root/.acme.sh/acme.sh --issue \
  --dns dns_ali \
  -d yunjisuan.art \
  -d '*.yunjisuan.art'
```

参数说明：

| 参数 | 含义 |
|---|---|
| `--issue` | 申请证书 |
| `--dns dns_ali` | 使用 AliDNS DNS API 插件完成 DNS-01 验证 |
| `-d yunjisuan.art` | 将主域名加入证书 SAN |
| `-d '*.yunjisuan.art'` | 将一级子域名泛域名加入证书 SAN |

申请过程中，acme.sh 调用 AliDNS API 创建 DNS TXT 验证记录。CA 验证成功后签发证书，客户端再按流程清理验证记录。

**安全提醒：** 不要把 DNS API 的 AK/SK、ACME 账户私钥、证书私钥或完整环境变量输出粘贴到公开日志中。

## 五、安装证书并同步到 Kubernetes

本次实验的证书安装目录为：

```text
/root/certs/yunjisuan.art/
├── tls.key
└── tls.crt
```

其中 `tls.key` 是证书私钥，`tls.crt` 是证书完整链文件。

实验中的 acme.sh 安装输出确认了这两个文件被安装到上述目录，并执行了续期后的 reload 命令：

```text
Running reload cmd: /opt/yunops/bin/sync-wildcard-tls.sh
```

同步脚本负责将证书更新到 Kubernetes 使用的 TLS Secret。脚本的真实内部实现应以服务器上的文件为准；本文不臆造其未核实的循环范围、命名空间列表或更新机制。

证书同步后的实际输出包括：

```text
secret/yunops-wildcard-tls configured
TLS Secret 同步成功
Reload successful
```

Secret 类型为：

```text
kubernetes.io/tls
```

TLS Secret 的标准结构示意：

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: yunops-wildcard-tls
type: kubernetes.io/tls
data:
  tls.crt: <BASE64_ENCODED_CERTIFICATE_CHAIN>
  tls.key: <BASE64_ENCODED_PRIVATE_KEY>
```

以上只是 Kubernetes TLS Secret 的结构示意，不是真实证书内容。不要将真实 Secret YAML（尤其是解码后的私钥）提交到 Git。

只查看 Secret 元数据：

```bash
kubectl get secret yunops-wildcard-tls -A
```

如果需要确认某个命名空间中的 Secret，应明确指定命名空间：

```bash
kubectl get secret yunops-wildcard-tls -n <NAMESPACE>
```

## 六、配置 APISIX 为 Argo CD 提供 HTTPS 入口

本次实验并没有要求所有应用立即启用 HTTPS。当前明确优先完成 HTTPS 的应用是 Argo CD，其他公网应用先使用 HTTP。

Argo CD 公网域名：

```text
argo.yunjisuan.art
```

原有内部 Ingress 保留，另行创建公网 Ingress，避免直接破坏原有访问路径。

核心配置示意：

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
  tls:
    - hosts:
        - argo.yunjisuan.art
      secretName: yunops-wildcard-tls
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
```

关键点：

1. `spec.tls` 指定公网域名使用哪个 Kubernetes TLS Secret。
2. `k8s.apisix.apache.org/upstream-scheme: https` 告诉 APISIX：访问后端 Argo CD Server 时使用 HTTPS。

公网客户端到 APISIX 的 HTTPS，与 APISIX 到 Argo CD Server 的 HTTPS，是两段独立的 TLS 通信。入口证书解决客户端访问网关时的身份验证和加密；上游协议配置决定网关如何连接后端。

## 七、Nginx 与 APISIX 的 HTTPS 分工

本次公网入口由 Ansible 主机上的 Docker Nginx Gateway 接收。HTTPS 采用 Nginx Stream 进行 TCP 透传，再由 APISIX 终止 TLS。

```text
浏览器 HTTPS :443
       |
       v
Docker Nginx Gateway
       |
       | Nginx Stream / TCP 透传
       v
APISIX HTTPS NodePort
       |
       | TLS 终止、Host 路由
       v
APISIX Ingress 路由
       |
       v
argocd-server Service :443
```

实验中检查到的 APISIX Gateway 端口：

| 用途 | NodePort |
|---|---:|
| HTTP | 31130 |
| HTTPS | 31443 |

Nginx Stream 负责转发 TCP 连接，不在 Nginx 这一层解密 HTTPS。TLS 终止由 APISIX 完成。

因此，证书配置在真正终止 TLS 的入口层，Ingress 则引用对应的 TLS Secret。

## 八、证书自动续期

本次实验配置的 acme.sh 定时任务：

```cron
44 0,6,12,18 * * * "/root/.acme.sh"/acme.sh --cron --home "/root/.acme.sh" > /dev/null
```

该任务每天在 0、6、12、18 点触发 acme.sh 的 cron 检查。是否实际需要续期由 acme.sh 根据证书状态判断，并不意味着每次执行都会重新签发证书。

续期流程需要确保：

1. DNS API 凭据仍然有效。
2. DNS-01 验证能够成功。
3. 新证书安装到约定目录。
4. 部署钩子成功执行证书同步脚本。
5. Kubernetes TLS Secret 得到更新。
6. APISIX 能够加载新证书。

仅仅看到定时任务存在，并不能证明完整续期链路已经验收。应在续期后检查证书有效期、Secret 更新情况和公网 HTTPS 握手结果。

## 九、实际验收结果

### 9.1 本地证书信息

本次实验检查到的证书信息：

```text
subject=CN=*.yunjisuan.art
issuer=C=US, O=Let's Encrypt, CN=YE1

notBefore=Dec 28 07:15:35 2026 GMT
notAfter=Mar 28 07:15:34 2027 GMT

X509v3 Subject Alternative Name:
    DNS:*.yunjisuan.art, DNS:yunjisuan.art
```

证书由 Let's Encrypt 签发，不是自签名证书。有效期以实际证书字段为准。

### 9.2 Kubernetes Secret

实验输出：

```text
NAME                  TYPE                DATA
yunops-wildcard-tls   kubernetes.io/tls   2
```

说明 Kubernetes 中已经存在包含证书和私钥两个数据项的 TLS Secret。

### 9.3 自动续期任务

检查到 crontab 中存在 acme.sh 定时检查任务，负责周期性触发续期检查。

### 9.4 Argo CD 公网 HTTPS

实际执行：

```bash
curl -I --connect-timeout 10 https://argo.yunjisuan.art
```

最终返回：

```text
HTTP/2 200
content-type: text/html; charset=utf-8
server: APISIX/3.16.0
```

这说明本次 Argo CD 公网 HTTPS 入口已经成功响应。

## 十、常见问题与排查思路

### 10.1 DNS 已解析，但 HTTPS 访问失败

DNS 只负责域名解析，不能证明后端路由和 TLS 配置正常。建议依次检查：

```bash
dig +short argo.yunjisuan.art

kubectl get ingress -n argocd

kubectl get secret yunops-wildcard-tls -n argocd

curl -Iv https://argo.yunjisuan.art
```

### 10.2 APISIX 无法正确连接 Argo CD 后端

检查 Ingress 的后端 Service 和端口：

```bash
kubectl get svc -n argocd argocd-server
```

同时确认是否存在：

```yaml
k8s.apisix.apache.org/upstream-scheme: https
```

### 10.3 证书已经更新，但公网仍显示旧证书

应区分三个环节：

- 本地证书文件是否更新。
- Kubernetes TLS Secret 是否更新。
- APISIX 是否已经加载新证书。

不要仅凭本地 `tls.crt` 的有效期判断公网入口已更新。

## 十一、安全与运维建议

1. **最小权限：** AliDNS API 使用专门的 RAM 身份，避免使用权限过大的主账号凭据。
2. **凭据保护：** AK/SK、证书私钥和 ACME 账户信息不得提交到 Git。
3. **自动化部署：** 证书安装后自动调用同步脚本，避免依赖人工复制。
4. **续期监控：** 对证书剩余有效期、续期失败和 Secret 更新失败建立告警。
5. **变更备份：** 修改证书同步脚本和 Ingress 前保留配置备份。
6. **分层验收：** 分别检查证书文件、Kubernetes Secret、APISIX 加载状态和公网 HTTPS。
7. **避免过度暴露：** 不要求所有内部管理服务都直接开放公网访问；应结合认证、访问控制和网络策略决定暴露范围。

## 十二、总结

本次实验完成了从 DNS-01 域名验证、Let's Encrypt 泛域名证书签发，到 Kubernetes TLS Secret 同步和 APISIX HTTPS 入口配置的完整链路。

最终，Argo CD 通过 `https://argo.yunjisuan.art` 成功返回 HTTP/2 200。

这套方案的价值在于：

- 一个泛域名证书可以覆盖多个一级子域名。
- DNS-01 验证适合自动化申请泛域名证书。
- acme.sh 可以定期检查证书状态并触发续期。
- Kubernetes TLS Secret 可以作为入口证书的统一承载对象。
- Nginx Stream 与 APISIX 可以分工完成 TCP 转发和 TLS 终止。

证书自动化并不只是“申请一张证书”，而是要把签发、安装、同步、加载、续期和验收连接成完整的运维闭环。

---

**系列文章**

- SRE 运维实践（四）：基于 acme.sh、AliDNS 与 APISIX 的泛域名 HTTPS 自动化
- SRE 运维实践（五）：从本地 hosts 到公网 DNS：Kubernetes 实验室域名架构迁移
- SRE 运维实践（六）：基于 Nginx Gateway 与 APISIX Ingress 的 Kubernetes 多应用统一公网入口

> 发布前检查：请再次核实实际 acme.sh 申请命令、AliDNS 插件变量名、证书部署钩子及 Secret 同步脚本内容。本文对未从终端记录中恢复出的脚本内部实现采用说明或模板方式呈现，不应将模板误认为服务器上的原始配置。
