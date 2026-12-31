---
title: "Argo Rollouts 实战：Dashboard 容器化部署与 APISIX HTTPS 统一入口接入"
date: 2026-12-31T15:35:00+08:00
draft: false
categories: ["SRE实践"]
tags: ["Kubernetes", "Argo Rollouts", "APISIX", "GitOps", "ACR"]
---

## 1. 实验背景

在传统 GitLab → Jenkins → 镜像仓库 → Kubernetes 发布架构基础上，引入 Argo CD 与 Argo Rollouts，实现 GitOps 和渐进式发布。本次仅完成 Rollouts Dashboard 的长期容器化部署和统一入口接入，不涉及后续 Jenkins 流水线改造。Nginx 仅作为被发布的实验业务，无需开发专门前端。

此前通过 kubectl 插件在 Ansible 堡垒机启动 Dashboard，再通过 SSH 隧道访问。本次改为 Deployment + Service，统一接入现有 APISIX 网关。

## 2. 环境与架构

| 组件 | 版本或配置 |
|---|---|
| Kubernetes | v1.33.13 |
| Argo Rollouts Controller / CLI / Dashboard | v1.10.1 |
| APISIX | 3.16.0 |
| APISIX Ingress Controller | 2.0.1 |
| Dashboard namespace | argo-rollouts |
| 业务 namespace | rollouts-demo |
| Dashboard Service | ClusterIP，3100/TCP |

```text
浏览器 HTTPS
    ↓
公网 DNS → Nginx Gateway → APISIX
    ↓ TLS + Basic Auth
Dashboard Service :3100 (HTTP)
    ↓
Dashboard Pod
    ↓ ServiceAccount + RBAC
Kubernetes API Server → Rollout / ReplicaSet / Pod
```

Argo CD 负责 Git 期望状态与集群同步；Argo Rollouts Controller 负责渐进式发布；Dashboard 提供可视化观察与人工 Promote 等操作。Dashboard 不是业务系统，也不是控制器本身。

## 3. 检查版本并下载官方 YAML

以下为实际 Python 操作的 Shell 等价复习版，按段执行，不建议在已完成部署的集群中盲目重跑。需要 Docker、kubectl、curl、jq、openssl，且已登录 ACR。

```bash
kubectl get ns | grep argo
kubectl get pod -A | grep argo
kubectl argo rollouts version
kubectl get deploy argo-rollouts -n argo-rollouts \
  -o jsonpath='{.spec.template.spec.containers[0].image}'
echo
cd /root/argo-rollouts
curl -fL --retry 3 \
  https://github.com/argoproj/argo-rollouts/releases/download/v1.10.1/dashboard-install.yaml \
  -o dashboard-install.yaml
cat dashboard-install.yaml
```

Controller、CLI 和 Dashboard 均使用 v1.10.1。官方清单已包含 `dashboard` 与 `--address=0.0.0.0` 启动参数。

## 4. 镜像转存与部署

以下 ACR 地址使用占位符，发布公开博客时不暴露个人仓库标识；复习时替换为自己的实际仓库。

```bash
set -euo pipefail
SOURCE=quay.io/argoproj/kubectl-argo-rollouts:v1.10.1
ACR_REPO='<你的ACR仓库完整地址>'
TARGET="${ACR_REPO}:argo-rollouts-dashboard-v1.10.1"
docker pull "$SOURCE"
docker tag "$SOURCE" "$TARGET"
docker push "$TARGET"
grep -F "$SOURCE" dashboard-install.yaml
sed "s|$SOURCE|$TARGET|g" dashboard-install.yaml > dashboard-install-acr.yaml
kubectl apply --dry-run=server -n argo-rollouts -f dashboard-install-acr.yaml
kubectl apply -n argo-rollouts -f dashboard-install-acr.yaml
kubectl rollout status deployment/argo-rollouts-dashboard -n argo-rollouts --timeout=180s
kubectl get pod,svc -n argo-rollouts
```

实际结果：镜像成功推送，Dashboard Pod 1/1 Running，0 次重启。推送时提示只转存了本地可用的单平台镜像，并非失败；异构节点需要额外确认架构兼容性。

## 5. 验证服务与排障

```bash
kubectl get pod -n argo-rollouts -o wide
kubectl get endpointslice -n argo-rollouts -l kubernetes.io/service-name=argo-rollouts-dashboard
kubectl logs -n argo-rollouts deployment/argo-rollouts-dashboard --tail=30
kubectl get --raw '/api/v1/namespaces/argo-rollouts/services/http:argo-rollouts-dashboard:3100/proxy/'
```

实际日志显示 Dashboard 监听 `http://0.0.0.0:3100/rollouts`。Ansible 直接访问 ClusterIP 报 `No route to host`，但 EndpointSlice 正常，API Server Service Proxy 成功返回 HTML。说明不能仅凭堡垒机无法访问 ClusterIP 就认定业务故障；本次没有修改网络或重启 Pod。

## 6. 检查并复用 TLS 证书

```bash
kubectl get ingress -A
kubectl get ingress argocd-public -n argocd -o yaml
kubectl get clusterissuer,issuer -A
kubectl get certificate -A
kubectl get secret -A --field-selector=metadata.name=yunops-wildcard-tls
kubectl get secret yunops-wildcard-tls -n argocd -o jsonpath='{.data.tls\.crt}' \
  | base64 -d | openssl x509 -noout -subject -dates -ext subjectAltName
```

现有证书覆盖根域名及一级通配符子域名，有效期为 2026-12-28 至 2027-03-28。复用证书前确认新域名被 SAN 覆盖，DNS 已解析。外部使用 HTTPS，APISIX 到 Dashboard 使用 HTTP 3100。

```bash
HOST='<你的Dashboard域名>'
getent hosts "$HOST"
kubectl get secret yunops-wildcard-tls -n argocd -o json \
  | jq '{apiVersion:"v1",kind:"Secret",metadata:{name:"yunops-wildcard-tls",namespace:"argo-rollouts"},type:.type,data:.data}' \
  | kubectl apply --server-side -f -
kubectl get secret yunops-wildcard-tls -n argo-rollouts
```

Secret 跨 namespace 复制不会自动续期同步；证书更新后需要同步目标 Secret。

## 7. 检查 APISIX CRD

```bash
kubectl get deploy -n apisix -o 'custom-columns=NAME:.metadata.name,IMAGE:.spec.template.spec.containers[*].image'
kubectl get crd | grep apisix
kubectl explain apisixconsumer.spec.authParameter.basicAuth --recursive
kubectl explain apisixpluginconfig.spec.plugins --recursive
kubectl explain apisixroute.spec.http --recursive
kubectl explain apisixtls.spec --recursive
kubectl explain apisixroute.spec.ingressClassName
```

最终采用 ApisixConsumer + ApisixTls + ApisixRoute，而非普通 Ingress 加插件关联注解。这样可以在路由中直接启用 basic-auth 和 redirect。

## 8. 创建认证 Secret

使用交互式密码输入，不把密码写入文件或命令参数。以下是复习版的安全改进：通过标准输入传递密码，使用子 Shell 在失败时停止。

```bash
(
set -euo pipefail
read -rsp 'Dashboard password: ' PASSWORD; echo
read -rsp 'Confirm password: ' CONFIRM; echo
[[ "$PASSWORD" == "$CONFIRM" && ${#PASSWORD} -ge 12 ]]
printf '%s' "$PASSWORD" | jq -Rs '{apiVersion:"v1",kind:"Secret",metadata:{name:"argo-rollouts-auth",namespace:"argo-rollouts"},type:"Opaque",data:{username:("admin"|@base64),password:(.|@base64)}}' \
  | kubectl apply --server-side -f -
unset PASSWORD CONFIRM
)
```

确认命令成功再继续。Base64 并非加密，仍需保护 Secret 的访问权限。

## 9. 创建 Consumer、TLS 与路由

```bash
cat > argo-rollouts-user.yaml <<'YAML'
apiVersion: apisix.apache.org/v2
kind: ApisixConsumer
metadata:
  name: argo-rollouts-user
  namespace: argo-rollouts
spec:
  ingressClassName: apisix
  authParameter:
    basicAuth:
      secretRef:
        name: argo-rollouts-auth
YAML

cat > argo-rollouts-tls.yaml <<YAML
apiVersion: apisix.apache.org/v2
kind: ApisixTls
metadata:
  name: argo-rollouts-tls
  namespace: argo-rollouts
spec:
  ingressClassName: apisix
  hosts:
    - ${HOST}
  secret:
    name: yunops-wildcard-tls
    namespace: argo-rollouts
YAML

cat > argo-rollouts-public.yaml <<YAML
apiVersion: apisix.apache.org/v2
kind: ApisixRoute
metadata:
  name: argo-rollouts-public
  namespace: argo-rollouts
spec:
  ingressClassName: apisix
  http:
    - name: dashboard
      match:
        hosts:
          - ${HOST}
        paths:
          - /*
      backends:
        - serviceName: argo-rollouts-dashboard
          servicePort: 3100
      plugins:
        - name: basic-auth
          enable: true
          config: {}
        - name: redirect
          enable: true
          config:
            http_to_https: true
YAML

kubectl apply --dry-run=server -f argo-rollouts-user.yaml -f argo-rollouts-tls.yaml -f argo-rollouts-public.yaml
kubectl apply --server-side -f argo-rollouts-user.yaml
kubectl apply --server-side -f argo-rollouts-tls.yaml
kubectl apply --server-side -f argo-rollouts-public.yaml
```

安全注意：Dashboard 官方 RBAC 具备集群级发布操作权限。公网接入前应限制入口来源（例如 VPN 或网关白名单），确认认证插件实际生效。Basic Auth 不能代替细粒度 RBAC。

## 10. 验证访问

```bash
kubectl get pod,svc -n argo-rollouts
kubectl get apisixroute,apisixconsumer,apisixtls -n argo-rollouts
curl -I "https://${HOST}/rollouts/"
curl -I -u admin "https://${HOST}/rollouts/"
curl -I "http://${HOST}/rollouts/"
kubectl argo rollouts get rollout rollouts-demo -n rollouts-demo
```

预期未认证返回 401，认证后返回 200，HTTP 重定向 HTTPS。历史记录有测试命令但未保留返回状态，因此不能声称认证测试已通过。如果未经认证即可访问业务页面，应立即撤销公网路由：

```bash
kubectl delete apisixroute argo-rollouts-public -n argo-rollouts
```

浏览器打开 `https://<Dashboard域名>/rollouts/`，右上角 Namespace 切换为 `rollouts-demo`。

实际页面成功展示 Canary 策略、Weight 100、Revision 16、两个健康 Pod，历史 Revision 15、13、11 已无 Pod。Revision 是发布修订号，不等于镜像版本。当前没有暂停中的发布，所以 Promote 按钮不可用。

## 11. 新增资源与复习骨架

| 资源 | 数量 | 作用 |
|---|---:|---|
| Deployment | 1 | Dashboard 容器 |
| Service | 1 | HTTP 3100 |
| ServiceAccount | 1 | 服务身份 |
| ClusterRole | 1 | 操作权限 |
| ClusterRoleBinding | 1 | 权限绑定 |
| Secret | 2 | TLS 与认证 |
| ApisixConsumer | 1 | 认证用户 |
| ApisixTls | 1 | TLS 绑定 |
| ApisixRoute | 1 | 路由及插件 |

```text
查版本 → 下载官方 YAML → 拉镜像 → 转存 ACR
→ 替换镜像 → apply → 验证 Pod / Service
→ 检查证书 → 复制 Secret → 创建认证
→ TLS 与路由 → 浏览器切换 namespace
```

本次完成 Dashboard 长期部署及 HTTPS 页面展示。下一阶段才是 Jenkins → ACR → GitLab GitOps 配置 → Argo CD → Argo Rollouts → APISIX 的完整金丝雀发布，先采用 10% → 50% → 100% 人工确认放量。

## 参考资料

- [Argo Rollouts 官方 Dashboard 文档](https://argo-rollouts.readthedocs.io/en/stable/dashboard/)
- [Argo Rollouts v1.10.1 Dashboard 官方部署清单](https://github.com/argoproj/argo-rollouts/releases/download/v1.10.1/dashboard-install.yaml)

本文根据 2026-12-31 实际终端历史及页面结果整理。Shell 等价命令未在原服务器重新执行；公开版已替换个人仓库及域名信息。
