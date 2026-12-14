---
title: "Terraform 实战（二）从三个文件看懂 Kubernetes 三节点恢复"
date: 2026-12-14T21:30:00+08:00
description: "沿着 node01 的实例规格，追踪参数如何传入 ECS 子模块、实例 ID 如何返回，以及 Terraform 如何保留已建好的控制节点。"
draft: false
tags: [Terraform, IaC, ECS, Kubernetes, 阿里云]
---

第一次恢复集群时，`master01` 已经创建成功，轮到 `node01` 却报了库存不足。目录里有六个文件，两个还都叫 `main.tf`。改哪一个才能给 Worker 换规格？再执行一次，已经建好的控制节点会不会被重建？

我最后只改了 `terraform.tfvars` 里的一行。要看懂为什么，先从项目目录说起。

## 一、六个文件，平时只写三个

在 Ansible 控制机上进入项目目录。

```bash
cd /root/terraform-lab/03-k8s-cluster
tree
```

```text
.
├── ecs
│   └── main.tf
├── k8s-restore.tfstate
├── k8s-restore.tfstate.backup
├── k8s.tfplan
├── main.tf
└── terraform.tfvars
```

| 文件 | 谁生成 | 用途与保留方式 |
|---|---|---|
| `terraform.tfvars` | 手写 | 保存各节点的差异化参数。保留实际配置，对外只分享脱敏示例 |
| `main.tf` | 手写 | 根模块，安排三台机器的创建顺序。纳入版本管理 |
| `ecs/main.tf` | 手写 | 子模块，定义一台 ECS 的公共配置。纳入版本管理 |
| `k8s-restore.tfstate` | Terraform 维护 | 记录资源地址和真实实例 ID 的对应关系。妥善保存并备份 |
| `k8s-restore.tfstate.backup` | 本地状态更新时生成 | 之前的状态快照。建议保留，不能替代独立备份 |
| `k8s.tfplan` | 执行 `plan -out=k8s.tfplan` 时生成 | 保存一次变更计划。用完可删除，下次变更重新生成 |

用 `tree -a -L 2` 还能看到隐藏文件。`.terraform/` 是初始化工作目录，插件和模块可通过 `terraform init` 重新准备。`.terraform.lock.hcl` 记录选定的插件版本和校验值，建议随代码提交。`.gitignore` 由项目维护者设置，用来排除本地状态、计划等文件。

**只需要手写三个文件，不代表其他文件都能删。** 这次能接着上次的进度恢复，关键就在于保留了 State。

## 二、两个 main.tf，谁调用谁？

两个文件同名，是因为各自所在的目录都习惯用 `main.tf` 作为配置文件名。Terraform 把同一模块目录下的 `.tf` 文件一起解析。根模块通过 `source = "./ecs"` 引用子目录，父子关系由这次调用决定。

```text
terraform.tfvars
    |  为根模块的 nodes 赋值
    v
main.tf（根模块）
    |  传入 name 和 node           ^
    v                              |  输出 id、private_ip、public_ip
ecs/main.tf（子模块）--------------+
    |
    |  定义 alicloud_instance.vm
    v
阿里云 Provider 调用 ECS API
```

读图时分清两个方向。**配置参数向下传，资源属性通过 output 向上提供。** 这是数据引用关系，实际执行顺序取决于依赖关系。

下面是三个文件的完整示例，按实际恢复成功后的规格整理。私网地址使用示例网段，镜像、交换机、安全组和资源组 ID 均已替换。每台节点使用自己的系统镜像，镜像内已经包含原集群配置。

## 三、terraform.tfvars 给每台机器填参数

```hcl
# 每台机器使用自己的系统镜像。升级前核对镜像和节点对应关系。
nodes = {
  master01 = {
    ip    = "10.20.30.161"
    image = "m-REPLACE-master01"
    spec  = "ecs.e-c1m2.2xlarge"
  }
  node01 = {
    ip    = "10.20.30.162"
    image = "m-REPLACE-node01"
    spec  = "ecs.u1-c1m8.2xlarge"
  }
  node02 = {
    ip    = "10.20.30.163"
    image = "m-REPLACE-node02"
    spec  = "ecs.u1-c1m8.2xlarge"
  }
}
```

可以把 `nodes` 理解成一张以节点名为键的表。读到哪一层，决定了取出的数据有多少。

| 表达式 | 得到什么 |
|---|---|
| `var.nodes` | 三台机器的全部配置 |
| `var.nodes["node01"]` | 第一台 Worker 的 IP、镜像和规格 |
| `var.nodes["node01"].spec` | 字符串 `ecs.u1-c1m8.2xlarge` |

根目录下的 `terraform.tfvars` 会自动加载，所以在下面的代码里看不到手动打开这个文件的语句。

## 四、main.tf 选出参数，安排创建顺序

```hcl
terraform {
  required_version = ">= 1.5.0, < 2.0.0"
  required_providers {
    alicloud = {
      source  = "aliyun/alicloud"
      version = "1.294.0"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.12"
    }
  }
  backend "local" {
    path = "k8s-restore.tfstate"
  }
}

provider "alicloud" {
  region = "cn-hangzhou"
}

# 声明整张节点参数表的结构
variable "nodes" {
  type = map(object({
    ip    = string
    image = string
    spec  = string
  }))
}

# 调用一次子模块，定义一台服务器
module "master01" {
  source = "./ecs"
  name   = "master01"
  node   = var.nodes["master01"]
}

# 控制节点实例 ID 变化时，重新创建这段等待
resource "time_sleep" "after_master" {
  create_duration = "20s"
  triggers = {
    instance = module.master01.id
  }
}

module "node01" {
  source     = "./ecs"
  name       = "node01"
  node       = var.nodes["node01"]
  depends_on = [time_sleep.after_master]
}

resource "time_sleep" "after_node01" {
  create_duration = "20s"
  triggers = {
    instance = module.node01.id
  }
}

module "node02" {
  source     = "./ecs"
  name       = "node02"
  node       = var.nodes["node02"]
  depends_on = [time_sleep.after_node01]
}

# 汇总三个子模块公开的输出
output "instances" {
  value = {
    master01 = module.master01
    node01   = module.node01
    node02   = module.node02
  }
}
```

### 一次模块调用，三个 node01

仔细看 `module "node01"` 这一段。虽然写了三次相同的名字，每次的作用却不同。

| 代码 | 含义 |
|---|---|
| `module "node01"` | 给这次模块调用取名，后面用 `module.node01` 引用 |
| `source = "./ecs"` | 指向当前模块下的 `ecs` 目录，告诉 Terraform 去哪里加载代码 |
| `name = "node01"` | 把字符串传给子模块，用作实例名和主机名 |
| `node = var.nodes["node01"]` | 以节点名为键，从参数表中选出一整组配置，传给子模块 |

这也解释了为什么三次调用都写 `source = "./ecs"`。三台机器复用同一份代码，每次传入的参数不同。

### 谁决定先创建哪台机器？

`time_sleep.after_master` 引用了 `module.master01.id`，必须等到控制节点的实例 ID 可用，这叫**隐式依赖**。`node01` 又通过 `depends_on` 指定等待资源必须先完成，这叫**显式依赖**。

```text
master01 创建完成
    |  等待 20 秒
    v
node01 创建完成
    |  等待 20 秒
    v
node02 创建完成
```

这里的 20 秒从上一台 ECS 创建完成后开始算。它只让创建操作错开，无法判断 Kubernetes API 或 kubelet 是否就绪。即使把三个模块按顺序写在文件里，去掉依赖后它们也可能并行创建。

## 五、ecs/main.tf 把参数用到一台 ECS 上

```hcl
terraform {
  required_providers {
    alicloud = {
      source = "aliyun/alicloud"
    }
  }
}

# 接收根模块传入的名称和单台节点配置
variable "name" {
  type = string
}

variable "node" {
  type = object({
    ip    = string
    image = string
    spec  = string
  })
}

resource "alicloud_instance" "vm" {
  # 每次调用传入的差异化参数
  instance_name              = var.name
  host_name                  = var.name
  image_id                   = var.node.image
  instance_type              = var.node.spec
  private_ip                 = var.node.ip
  # 三台机器共用的固定配置
  availability_zone          = "cn-hangzhou-b"
  vswitch_id                 = "vsw-REPLACE-ME"
  security_groups            = ["sg-REPLACE-ME"]
  resource_group_id          = "rg-REPLACE-ME"
  instance_charge_type       = "PostPaid"
  spot_strategy              = "SpotAsPriceGo"
  spot_duration              = 1
  spot_interruption_behavior = "Terminate"
  system_disk_category       = "cloud_essd_entry"
  system_disk_size           = 80
  internet_charge_type       = "PayByTraffic"
  internet_max_bandwidth_out = 5
  password_inherit           = true
}

# 把资源属性提供给根模块
output "id" {
  value = alicloud_instance.vm.id
}
output "private_ip" {
  value = alicloud_instance.vm.private_ip
}
output "public_ip" {
  value = alicloud_instance.vm.public_ip
}
```

### 跟着一个规格值走一遍

```text
terraform.tfvars   spec = "ecs.u1-c1m8.2xlarge"
                        |
根模块 main.tf     node = var.nodes["node01"]
                        |
子模块 ecs/main.tf instance_type = var.node.spec
                        |
阿里云 ECS         node01 使用 8 核 64 GiB 规格
```

根模块的 `nodes` 是全部机器，子模块的 `node` 只代表这次传进来的一台。子模块里写的 `spec = string` 规定字段类型，实际规格取自上面的参数表。

有了这个区分，修改配置就容易定位了。单独更换某台机器的镜像，改 `terraform.tfvars`。统一调整系统盘大小，改 `ecs/main.tf`。把两次等待改为 30 秒，改根目录的 `main.tf`。改完先看计划，尤其要检查已有实例是否会被替换。

### 实例 ID 又是怎么返回的？

子模块通过 `output "id"` 提供 `alicloud_instance.vm.id`。根模块用 `module.node01.id` 引用它，作为下一段等待的触发条件。三个模块的输出还会汇总到根模块的 `instances` 中。

所以，同一个实例 ID 既能给人看，也能被后续资源引用。创建前还无法确定的值，在计划里通常显示为 `(known after apply)`。

## 六、计划和状态在这次恢复中起了什么作用？

熟悉 Helm 的人可能会找一份渲染后的完整 YAML。Terraform 在这里直接解析模块、计算依赖和差异，不会额外生成一份合并后的 `.tf` 文件。

在原项目目录中，我先生成并查看计划。

```bash
terraform init
terraform validate
terraform plan -out=k8s.tfplan
terraform show k8s.tfplan
```

第一次计划显示 `5 to add`。三台 ECS 加两次等待，正好五项。执行时，控制节点和第一段等待都已完成，第一台 Worker 却返回 `OperationDenied.NoStock`。

我在 `terraform.tfvars` 中只改了 `node01` 的规格。

```diff
-    spec  = "ecs.u1-c1m4.4xlarge"
+    spec  = "ecs.u1-c1m8.2xlarge"
```

保留原 State，重新执行 `terraform plan -out=k8s.tfplan`，结果变成了：

```text
Plan: 3 to add, 0 to change, 0 to destroy.
```

State 已经把 `module.master01.alicloud_instance.vm` 和阿里云上的实例 ID 关联起来。Terraform 刷新状态后确认无需修改这台机器，剩下的三项就是两台 Worker 和第二段等待。

核对计划后，我执行了下面的命令。**应用已保存的计划时不会再次询问确认，创建 ECS 会产生费用。**

```bash
terraform apply k8s.tfplan
```

```text
Apply complete! Resources: 3 added, 0 changed, 0 destroyed.
```

最后用 `kubectl get nodes` 确认节点状态。

```text
NAME       STATUS   ROLES           AGE    VERSION
master01   Ready    control-plane   129d   v1.33.13
node01     Ready    <none>          129d   v1.33.13
node02     Ready    <none>          129d   v1.33.13
```

这里的 129 天是 Kubernetes 节点对象的年龄。三台 ECS 是这次刚恢复的，镜像保留了原集群的节点记录。三个节点均已就绪，业务服务还需分别检查。

## 七、下次打开这个目录，先看什么？

```bash
# 哪些资源已由本项目管理
terraform state list

# 查看第一台 Worker 上次记录的属性
terraform state show module.node01.alicloud_instance.vm

# 查看三台机器的输出
terraform output instances

# 查看现在还需要做哪些变更
terraform plan
```

`terraform show k8s.tfplan` 展示的是保存计划时的内容。想知道现在还差什么，就重新执行 `terraform plan`。State、备份和计划都可能包含敏感信息，保留在受控环境中，不要随博客或公开代码一起上传。
