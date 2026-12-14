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

通过环境变量配置，示例中的密钥为占位符。

```bash
export ALICLOUD_ACCESS_KEY="你的AccessKey"
export ALICLOUD_SECRET_KEY="你的SecretKey"
export ALICLOUD_REGION="cn-hangzhou"
```

## 四、创建项目并初始化

进入项目目录，编写好 `.tf` 配置文件后执行以下命令。

```bash
terraform init
terraform validate
terraform plan
terraform apply
```

`terraform init` 会自动下载项目依赖的 Provider。执行 `terraform apply` 时，核对变更计划后再输入 `yes`。

## 五、实际部署结果

| 组件 | 版本 | 大小 |
|---|---|---:|
| Terraform 本体 | v1.17.0 | 123 MiB |
| 阿里云 Provider | v1.294.0 | 304 MiB |
| Time Provider | v0.14.2 | 18 MiB |
