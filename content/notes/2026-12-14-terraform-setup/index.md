---
title: "Rocky Linux 9.6 部署 Terraform 并接入阿里云"
date: 2026-12-14T18:55:00+08:00
description: "记录 Ansible 控制机上 Terraform 的安装、阿里云 Provider 镜像源配置、身份认证和项目初始化命令。"
draft: false
tags: [Terraform, IaC, Rocky Linux, Alibaba Cloud, DevOps]
---

## 一、安装 Terraform 本体

**软件包源供 DNF 使用。** 在 Rocky Linux 9.6 的 Ansible 控制机上，先添加 HashiCorp 的 RPM 仓库，再用 `dnf install -y terraform` 从中下载并安装 Terraform 命令行工具。

```bash
dnf install -y dnf-plugins-core
dnf config-manager --add-repo https://rpm.releases.hashicorp.com/RHEL/hashicorp.repo
dnf makecache
dnf install -y terraform
terraform version
```

## 二、配置阿里云 Provider 镜像源

**插件源供 Terraform 使用。** Provider 也是软件，它让 Terraform 能够调用不同平台的 API。执行 `terraform init` 时，Terraform 按项目配置安装所需插件。按下面的规则，阿里云插件从阿里云镜像源下载，其他插件（如 `hashicorp/time`）从各自的原始来源下载。

以下命令会覆盖已有的 `/root/.terraformrc`，如有其他配置请先备份。

```bash
cat > /root/.terraformrc <<'EOF'
provider_installation {
  network_mirror {
    url = "https://mirrors.aliyun.com/terraform/"
    include = [
      "registry.terraform.io/aliyun/alicloud",
      "registry.terraform.io/hashicorp/alicloud"
    ]
  }

  direct {
    exclude = [
      "registry.terraform.io/aliyun/alicloud",
      "registry.terraform.io/hashicorp/alicloud"
    ]
  }
}
EOF
```

## 三、配置阿里云认证

Terraform 通过阿里云 Provider 调用 OpenAPI 管理云资源。本次实验使用 AK/SK 认证，Provider 从当前 Shell 的环境变量中读取凭证和默认地域。

| 环境变量 | 作用 |
|---|---|
| `ALICLOUD_ACCESS_KEY` | AccessKey ID（AK），标识使用哪一组凭证 |
| `ALICLOUD_SECRET_KEY` | AccessKey Secret（SK），在本地计算请求签名 |
| `ALICLOUD_REGION` | 默认地域，实验使用杭州 |

下面的密钥均为占位符。实际使用时避免把真实密钥写进命令历史、博客或 Git 仓库。

```bash
export ALICLOUD_ACCESS_KEY="你的AccessKey"
export ALICLOUD_SECRET_KEY="你的SecretKey"
export ALICLOUD_REGION="cn-hangzhou"
```

### 认证与 API 调用流程

以创建 ECS 为例，Provider 调用阿里云 SDK，根据请求内容、时间戳等信息构造待签名数据，再用 SK 在本地计算签名。

```text
             Terraform Core
                    |
                    v
         阿里云 Provider / SDK
                    |
          读取凭证和地域配置
                    |
          构造请求，用 SK 签名
                    |
                    | HTTPS :443
                    | AK、签名、请求参数
                    v
             阿里云 OpenAPI
                    |
             验签，确认身份
                    |
             校验 RAM 权限
                    |
                    v
            ECS 服务处理请求
                    |
                    v
         返回实例 ID 或错误信息
```

**请求签名和 HTTPS 各有分工。** 阿里云通过验签确认请求身份并校验签名覆盖的内容，SK 原文留在本地。HTTPS 保护传输中的数据。认证通过后，能否创建 ECS 还取决于权限、配额和库存。

直接执行 `export` 只对当前 Shell 和后续启动的子进程生效。生产环境优先使用实例 RAM 角色或 STS 临时凭证，并按需授权。

## 四、创建项目并初始化

Terraform 使用 HCL 描述期望管理的资源。进入项目目录，编写好 `.tf` 配置文件后，按下面的顺序逐步执行。

```bash
terraform init       # 准备项目运行环境
terraform validate   # 校验配置
terraform plan       # 预览资源变更
terraform apply      # 确认并执行变更
```

### 4.1 terraform init（初始化）

安装 Terraform 只准备好了命令行工具。第一次进入项目时，还需要让 Terraform 读取项目配置，准备好这个项目依赖的模块、插件和状态存储。

| 初始化对象 | 具体工作 | 本次集群恢复项目 |
|---|---|---|
| Backend（后端） | 确定从哪里读写资源状态 | 使用本地文件 `k8s-restore.tfstate` |
| Module（模块） | 加载本地代码，按需下载远程模块 | 直接加载本地 `./ecs` 目录 |
| Provider（插件） | 按版本要求安装所需插件 | 安装 `aliyun/alicloud` 和 `hashicorp/time` |

```text
                 terraform init
                        |
                   读取 .tf 配置
                        |
          +-------------+-------------+
          |             |             |
       Backend        Module       Provider
       配置存储       加载模块      安装插件
          |             |             |
          +-------------+-------------+
                        |
                 工作目录准备完成
```

熟悉 Kubernetes 的人可能会想到 `kubeadm init`。两条命令都涉及初始化，作用范围不同。`kubeadm init` 会启动控制面组件，`terraform init` 在这里准备的是本地工作目录，此时还没有创建 ECS。

### 4.2 terraform validate（配置校验）

检查 HCL 语法、参数类型和资源引用。例如，子模块要求传入 `node`，调用时却漏写了这个参数，通常在这一步就能发现。

```text
Success! The configuration is valid.
```

校验通过说明配置在语法和内部引用上符合要求。它不会验证阿里云账号的创建权限，也无法判断杭州 B 区有没有目标规格的库存。

### 4.3 terraform plan（预览变更）

Terraform 读取配置和 State 中记录的资源对应关系，默认通过 Provider 查询已管理资源的实际状态，再计算哪些资源需要新增、修改、替换或删除。这个阶段不会实施计划中的资源变更。

和 `kubectl diff` 一样，可以先看变更再决定是否执行。如果希望后续严格按这次预览执行，可以保存计划。

```bash
terraform plan -out=k8s.tfplan
terraform show k8s.tfplan
```

本次恢复三节点 Kubernetes 集群时，首次计划显示：

```text
Plan: 5 to add, 0 to change, 0 to destroy.
```

为什么三台服务器对应五项新增？除了三台 ECS，项目还定义了两个 `time_sleep` 等待资源，用于错开节点的创建时间。

### 4.4 terraform apply（执行变更）

Terraform 按资源依赖关系执行操作。阿里云 Provider 负责调用云 API，时间插件负责等待。执行过程中，Terraform 会更新 State，记录已管理资源及其实际属性。

下面两种方式**任选一种**。

**方式一，交互式执行。** 直接运行时会重新生成计划。核对新增、修改和删除项后，按提示输入 `yes` 确认。

```bash
terraform apply
```

**方式二，执行已保存的计划。** 确认已通过 `terraform show` 审阅该计划后再执行。此方式不会再次询问 `yes`。

```bash
terraform apply k8s.tfplan
```

### 4.5 整体执行流程

```text
                编写 HCL 配置
                      |
               terraform init
                      |
             terraform validate
                      |
               terraform plan
                      |
         +------------+------------+
         |            |            |
      期望配置     State 记录    云端实际状态
         |            |            |
         +------------+------------+
                      |
               计算差异，生成计划
                      |
                 人工核对变更
                      |
               terraform apply
                      |
             Provider 执行资源操作
                      |
                 更新 State
```

这次实验中，控制平面创建成功后，第一台 Worker 因规格缺货而创建失败。我保留了 State，调整 Worker 规格并重新生成计划。新增项从 5 项降到 3 项，已创建的控制平面和已完成的第一段等待都没有重复执行。

## 五、实际部署结果

| 组件 | 版本 | 大小 |
|---|---|---:|
| Terraform 本体 | v1.17.0 | 123 MiB |
| 阿里云 Provider | v1.294.0 | 304 MiB |
| Time Provider | v0.14.2 | 18 MiB |
