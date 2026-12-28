---
title: "SRE 运维实践（四）：基于 acme.sh、AliDNS 与 APISIX 的泛域名 HTTPS 自动化"
description: "免费可信证书签发、DNS-01 验证、Kubernetes TLS Secret 同步与自动续期实践"
tags: [SRE, Kubernetes, APISIX, HTTPS, ACME]
---

## 1. 背景与目标

某实验环境运行多个 Kubernetes 管理平台，原先采用 hosts 解析和自签名证书。为降低维护成本，使用 Let's Encrypt 免费可信泛域名证书，实现统一 HTTPS 接入，不改变现有 cert-manager 和内部证书体系。

本文域名、地址、邮箱均为示例，不包含实际凭据或私钥。执行前替换示例值。

## 2. 架构与原理

```text
访问链路：浏览器 → DNS → Nginx TCP 443 透传 → APISIX NodePort → APISIX TLS 终止 → Service → Pod
证书链路：Cron → acme.sh → AliDNS API 创建 TXT → Let's Encrypt 验证并签发 → 同步脚本 → TLS Secret → APISIX
```

DNS-01 验证通过 `_acme-challenge.example.com` 的 TXT 记录证明域名控制权。泛域名证书必须使用 DNS-01；AK/SK 仅用于自动管理 DNS 记录，手动添加 TXT 不需要 API 凭据。签发后客户端自动清理临时记录。

## 3. 配置 DNS 与检查环境

在 DNS 控制台添加 `*` 类型为 A 的记录，指向公网网关地址。泛解析不等于泛域名证书，前者负责地址解析，后者负责 TLS 身份认证。

```bash
dig +short argo.example.com
kubectl get pods -n cert-manager
kubectl get ingress -n argocd
kubectl get svc -n apisix
kubectl get svc -n argocd
kubectl explain apisixtls.spec
```

本次使用现有 APISIX Ingress TLS 能力，不需要额外部署 DNS webhook。Nginx 已具备 TCP 443 透传能力，无需修改。

## 4. 安装 ACME 客户端与签发证书

在管理节点执行。DNS-01 不需要开放额外 HTTP 验证端口。使用最小权限 RAM 凭据，并通过安全渠道预先注入环境变量；不要把真实密钥写入博客、脚本或 Git。

```bash
(
set -e
umask 077
# Rocky Linux 示例；已有依赖可跳过安装
# 安装软件包可能同时更新现有依赖，生产环境应先审查变更
dnf install -y curl openssl
export Ali_Key="${ALICLOUD_ACCESS_KEY:-${ALIBABA_CLOUD_ACCESS_KEY_ID:-}}"
export Ali_Secret="${ALICLOUD_SECRET_KEY:-${ALIBABA_CLOUD_ACCESS_KEY_SECRET:-}}"
: "${Ali_Key:?Missing DNS API key}"
: "${Ali_Secret:?Missing DNS API secret}"
read -rp 'ACME email: ' ACME_EMAIL
curl -fsSL https://get.acme.sh -o /tmp/install-acme.sh
# 生产环境应审查安装脚本并固定经过验证的版本
sh /tmp/install-acme.sh email="$ACME_EMAIL"
/root/.acme.sh/acme.sh --set-default-ca --server letsencrypt
/root/.acme.sh/acme.sh --register-account --server letsencrypt -m "$ACME_EMAIL"
/root/.acme.sh/acme.sh --issue --server letsencrypt \
  --dns dns_ali -d '*.example.com' -d example.com --keylength ec-384
)
```

本次客户端提示不再推荐 ec-256，改用 ec-384 后成功签发。申请根域名与泛域名时可能同时创建两条 TXT 记录。

典型成功日志（省略验证值及账户信息）：

```text
The TXT record has been successfully added.
All checks succeeded
Verification finished, beginning signing.
Cert success.
```

## 5. 自动同步 Kubernetes TLS Secret

证书部署使用完整证书链，而非仅使用叶子证书。管理节点需具有目标命名空间 Secret 的创建和更新权限。示例使用现有 kubeconfig，生产环境建议使用最小权限身份。

```bash
(
set -e
umask 077
mkdir -p /root/certs/example.com /opt/ops/bin
chmod 700 /root/certs/example.com
cat > /opt/ops/bin/sync-wildcard-tls.sh <<'EOF'
#!/bin/bash
set -euo pipefail
export KUBECONFIG=/root/.kube/config
CERT_DIR=/root/certs/example.com
kubectl create secret tls wildcard-tls \
  -n argocd \
  --cert="${CERT_DIR}/tls.crt" \
  --key="${CERT_DIR}/tls.key" \
  --dry-run=client -o yaml | kubectl apply -f -
echo 'TLS Secret synchronized'
EOF
chmod 700 /opt/ops/bin/sync-wildcard-tls.sh
/root/.acme.sh/acme.sh --install-cert \
  -d '*.example.com' --ecc \
  --key-file /root/certs/example.com/tls.key \
  --fullchain-file /root/certs/example.com/tls.crt \
  --reloadcmd '/opt/ops/bin/sync-wildcard-tls.sh'
chmod 600 /root/certs/example.com/tls.key
)
```

`--reloadcmd` 在安装证书时执行，并在后续成功续期部署时再次执行。Secret 的声明式更新不需要删除原资源。若原 Secret 缺少 last-applied-configuration 注解，kubectl apply 可能提示警告并自动补齐。

## 6. 配置 APISIX Ingress

保留原内部 Ingress，新增公网 Ingress。示例后端使用 ArgoCD Service 的 HTTPS 端口，TLS Secret 与 Ingress 位于同一命名空间。

```bash
cat > /tmp/argocd-public-ingress.yaml <<'EOF'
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
  - host: argo.example.com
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
    - argo.example.com
    secretName: wildcard-tls
EOF
kubectl apply -f /tmp/argocd-public-ingress.yaml
```

## 7. 验收与排查

```bash
dig +short argo.example.com
/root/.acme.sh/acme.sh --list
openssl x509 -in /root/certs/example.com/tls.crt \
  -noout -subject -issuer -dates -ext subjectAltName
kubectl get secret wildcard-tls -n argocd
kubectl get ingress -n argocd
curl -I --connect-timeout 10 https://argo.example.com
openssl s_client -connect argo.example.com:443 \
  -servername argo.example.com -verify_hostname argo.example.com \
  -verify_return_error </dev/null
crontab -l | grep acme.sh
systemctl is-active crond
```

实际验收中，curl 未使用 `-k` 即返回 HTTP/2 200，响应来自 APISIX；浏览器无痕模式正常显示 ArgoCD 登录页且无证书警告。证书签发、Secret 同步及 HTTPS 接入已验证；业务登录和实际到期续期尚未纳入本次验收。

若 DNS 验证失败，检查 RAM 权限、权威 DNS 和 TXT 传播；若 HTTPS 失败，检查 443 转发、SNI、证书链、Ingress TLS 引用及控制器日志。不要用 `curl -k` 作为可信证书验收标准。

## 8. 自动续期与安全管理

acme.sh 安装时配置 Cron，定期检查是否需要续期，而不是每次执行都重新签发。续期后调用同步脚本更新 Secret。应监控证书到期时间、Cron 运行状态及公网实际证书，并验证续期后网关是否加载新证书。

泛域名证书覆盖一级子域名，不覆盖多级子域名；根域名需单独加入 SAN。其他 Kubernetes 命名空间可同步相应 Secret，非 Kubernetes 服务则需独立部署证书及配置重载机制。

不要将 ACME 工作目录、API 凭据、证书私钥、kubeconfig 或含 Secret 数据的 YAML 提交至 Git。镜像和备份应限制访问。公网管理后台还应配置访问控制、强认证及审计；HTTPS 不等于授权控制。

## 9. 免费证书与商业证书

Let's Encrypt 提供免费 DV 证书。相同算法和配置下，商业 DV 证书不必然拥有更强的加密能力。商业证书的额外价值通常在于 OV/EV 企业身份审核、技术支持、合规采购及云产品托管集成。

本方案证书签发费用为零，域名、服务器及运维成本另计。通过开源客户端、DNS API、Shell 与 Kubernetes API，可以构建轻量级证书自动化管理体系。

参考资料：[Let's Encrypt](https://letsencrypt.org/) · [acme.sh](https://github.com/acmesh-official/acme.sh) · [Kubernetes Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/)
