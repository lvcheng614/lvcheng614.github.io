---
title: "SRE 运维实践（三）：深入理解 Kubernetes API 与资源控制链路"
draft: false
tags: ["Kubernetes", "SRE", "Go", "Controller"]
---

## 一、从一个 API 接口出发

```go
pod, err := client.CoreV1().Pods(ns).Get(ctx, podName, metav1.GetOptions{})
```

这段 Go SDK 代码究竟操作的是资源数据还是节点上的实际容器？以通用 Nginx 工作负载为例：

```http
GET /api/v1/namespaces/demo/pods/nginx-demo-0
```

该接口由 API Server 提供，查询的是 Pod 资源对象，而不是直接访问节点上的容器。用关系型数据库的思维类比：

```sql
SELECT * FROM pods WHERE namespace = 'demo' AND name = 'nginx-demo-0';
```

etcd 实际是 KV 数据库，不使用 SQL；这里的逻辑表仅用于建立理解模型。API Server 可以通过缓存或存储层提供资源数据。

## 二、资源数据与实际运行实体

| 资源 | 逻辑模型 | 节点上的运行实体 |
|---|---|---|
| Deployment | Deployment 表 | 无独立运行实体 |
| ReplicaSet | ReplicaSet 表 | 无独立运行实体 |
| Pod | Pod 表 | 沙箱与容器 |

Deployment、ReplicaSet 和 Pod 不是三个相互嵌套的实体外壳，而是通过 ownerReferences 等字段建立逻辑归属关系的资源对象。spec 描述期望状态，status 记录实际状态。

## 三、REST API 与 SDK

| 资源 | API 路径 |
|---|---|
| Deployment | `/apis/apps/v1/namespaces/{namespace}/deployments/{name}` |
| ReplicaSet | `/apis/apps/v1/namespaces/{namespace}/replicasets/{name}` |
| Pod | `/api/v1/namespaces/{namespace}/pods/{name}` |
| Node | `/api/v1/nodes/{name}` |
| Service | `/api/v1/namespaces/{namespace}/services/{name}` |

以下调用的核心资源查询操作对应同一接口：

```bash
kubectl get pod nginx-demo-0 -n demo
kubectl get --raw /api/v1/namespaces/demo/pods/nginx-demo-0
```

```go
pod, err := client.CoreV1().Pods("demo").Get(ctx, "nginx-demo-0", metav1.GetOptions{})
```

```python
pod = core_api.read_namespaced_pod(name="nginx-demo-0", namespace="demo")
```

SDK 封装底层 API 请求。kubectl 是命令行客户端，kubelet 则是持续运行的节点管理程序，两者并不是同一个软件。

## 四、客户端身份认证

kubeadm 控制平面常见配置文件：

| 文件 | 使用者 |
|---|---|
| admin.conf | 管理员客户端 |
| controller-manager.conf | kube-controller-manager |
| scheduler.conf | kube-scheduler |
| kubelet.conf | kubelet |

kubeconfig 通常包含 API Server 地址、CA 信任信息、客户端证书和私钥或其引用路径。不同客户端使用不同身份访问同一集群，API Server 负责认证、授权、准入和资源处理。

## 五、Controller Manager 与控制循环

kube-controller-manager 包含 Deployment Controller、ReplicaSet Controller、Job Controller 等控制器。它们通过 API Server 监听并操作资源，而不是直接修改 etcd。

```text
获取资源 → 比较期望与实际状态 → 执行业务逻辑 → 更新资源 → 持续协调
```

例如 ReplicaSet 期望三个副本，当前只有两个有效 Pod，控制器便会创建新的 Pod 资源。

## 六、Deployment 到 Pod 的创建链路

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: nginx-demo
spec:
  replicas: 3
  selector:
    matchLabels:
      app: nginx-demo
  template:
    metadata:
      labels:
        app: nginx-demo
    spec:
      containers:
      - name: nginx
        image: nginx:1.27
```

执行 `kubectl apply -f deployment.yaml` 后，API Server 处理并持久化 Deployment 数据。Deployment Controller 通过 List/Watch 感知变化，组装 ReplicaSet 对象并调用：

```http
POST /apis/apps/v1/namespaces/{namespace}/replicasets
```

典型 SDK 调用形式：

```go
client.AppsV1().ReplicaSets(namespace).Create(ctx, replicaSet, metav1.CreateOptions{})
```

ReplicaSet Controller 随后根据副本要求创建 Pod：

```go
client.CoreV1().Pods(namespace).Create(ctx, pod, metav1.CreateOptions{})
```

```http
POST /api/v1/namespaces/{namespace}/pods
```

这些资源均由 API Server 持久化。etcd 不负责执行业务逻辑，只负责存储。

## 七、Scheduler 调度

Scheduler 获取未绑定节点的 Pod，筛选候选节点、评分、选择节点，并通过 API Server 完成绑定。资源数据中随之出现：

```yaml
spec:
  nodeName: node01
```

调度传递的是资源设计图，不是将实际 Pod 从 Master 搬运到 Worker。Pending 不一定意味着未调度：已绑定节点的 Pod 也可能正在拉取镜像或准备运行环境。

## 八、Kubelet 与 Containerd

Kubelet 获取分配给本节点的 Pod 资源数据，通过 CRI 调用容器运行时。

| CRI 方法 | 作用 |
|---|---|
| RunPodSandbox | 创建 Pod 沙箱 |
| PullImage | 拉取镜像 |
| CreateContainer | 创建容器 |
| StartContainer | 启动容器 |
| ContainerStatus | 查询容器状态 |
| StopContainer | 停止容器 |
| RemoveContainer | 删除容器 |

Containerd 结合底层运行时与 CNI 等组件落实实际运行环境。常见 Linux 实现使用 Pause 容器维持共享网络命名空间，业务容器加入该环境。

```text
API Server → Kubelet → CRI/gRPC → Containerd → Pod Sandbox / Container
```

| 对比 | REST API | CRI |
|---|---|---|
| 提供者 | API Server | 容器运行时 |
| 调用者 | kubectl、Controller、Scheduler、Kubelet 等 | Kubelet |
| 通信方式 | HTTP/HTTPS | gRPC |
| 操作对象 | 资源数据 | 实际运行环境 |

REST 是接口设计风格，CRI 是容器运行时接口标准。Docker Engine 需要 cri-dockerd 等适配层才能作为现代 Kubernetes 的 CRI 运行时使用。

## 九、运行状态反馈

Kubelet 将运行状态通过 API Server 更新到 Pod 资源中，例如 phase、podIP、restartCount、ready 等字段。因此普通 get 查询不需要临时访问节点上的容器。

| 命令 | 操作对象 |
|---|---|
| kubectl get pod | 资源数据 |
| kubectl describe pod | 资源数据及相关事件 |
| kubectl delete pod | 资源删除请求 |
| kubectl logs | 实际容器日志 |
| kubectl exec | 实际容器运行环境 |

logs 和 exec 通常需要 API Server 与节点 Kubelet 通信。

## 十、Go SDK 滚动重启示例

```go
patch := fmt.Sprintf(`{"spec":{"template":{"metadata":{"annotations":{"kubectl.kubernetes.io/restartedAt":"%s"}}}}}`, time.Now().Format(time.RFC3339Nano))
_, err := client.AppsV1().Deployments(namespace).Patch(
    ctx, deploymentName, types.StrategicMergePatchType,
    []byte(patch), metav1.PatchOptions{},
)
```

对应接口：

```http
PATCH /apis/apps/v1/namespaces/{namespace}/deployments/{name}
Content-Type: application/strategic-merge-patch+json
```

这是原理示例，需要相应 imports、客户端初始化和错误处理。修改 Pod 模板注解后，Deployment Controller 协调新版本 ReplicaSet，随后创建 Pod、调度、启动容器并上报状态。自愈程序无需直接登录 Worker 节点。

## 十一、完整架构模型

```text
kubectl / SDK / 自研程序
        ↓ REST API
API Server ↔ etcd
        ↕ Watch / API
Deployment Controller → ReplicaSet 资源
ReplicaSet Controller → Pod 资源
Scheduler → Pod 节点绑定
        ↓ API / Watch
Kubelet → CRI → Containerd
        ↓
Pod Sandbox / Container
        ↓ 状态反馈
Kubelet → API Server
```

数据库存储资源，API Server 提供操作入口，Controller 执行自动化业务逻辑，Scheduler 决定运行位置，Kubelet 与容器运行时将资源数据转化为实际运行环境。

这套模型同样适用于理解 CRD、自定义 Controller 和 Operator。

## 参考资料

- https://kubernetes.io/docs/concepts/overview/components/
- https://kubernetes.io/docs/concepts/architecture/controller/
- https://kubernetes.io/docs/reference/using-api/api-concepts/
- https://kubernetes.io/docs/concepts/workloads/controllers/deployment/
- https://kubernetes.io/docs/concepts/architecture/cri/
- https://github.com/kubernetes/client-go
