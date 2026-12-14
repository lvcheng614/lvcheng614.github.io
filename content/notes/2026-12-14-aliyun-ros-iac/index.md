---
title: "阿里云 ROS 实战：基于 IaC 实现 Kubernetes 抢占式集群一键部署"
date: 2026-12-14T14:58:00+08:00
description: "从单台 ECS 抢占式实例创建、计费验证及规格校验排错，到嵌套资源栈与错峰调度，实践 Kubernetes 实验室基础设施的一键重建。"
draft: false
tags: [IaC, ROS, ECS, Kubernetes, DevOps, Alibaba Cloud, 基础设施自动化]
---

**实验日期：** 2026-12-14  
**实验环境：** 个人实验室 2.0  
**技术方向：** IaC / 云原生 / DevOps / 基础设施自动化  
**实验状态：** ROS 基础设施编排阶段完成

**脱敏说明：** 本文为公开技术笔记。实际私网地址、云资源 ID、模板 ID 均替换为示例或占位符，不包含账号、密码、Token、AccessKey、SSH 私钥及原始控制台截图。复现时需替换为自己的真实配置。已完成的实验、设计方案与待验收事项分别标注。

## 一、项目背景

个人实验室 2.0 基于阿里云 ECS 构建 Kubernetes 实验环境，用于云原生、DevOps、GitOps、SRE、运维开发及 YunOps 智能运维平台的研发与测试。

为降低实验室运行成本，Kubernetes 集群采用抢占式 ECS 实例。抢占式实例的计算资源成本通常较低，但存在因市场价格变化或库存不足被回收的风险。

此前服务器释放后，需要重新进入 ECS 控制台手动选择地域、可用区、实例规格、抢占策略、自定义镜像、VPC、交换机、安全组、固定私网 IP、系统盘、公网带宽、实例名称及主机名称，然后购买服务器并验证恢复结果。

单台服务器的操作并不复杂，但多台服务器反复重建时，人工操作成本较高，也存在配置错误的风险。因此，本次实验引入 ROS（Resource Orchestration Service），通过 IaC 基础设施即代码的方式，实现 Kubernetes 集群 ECS 基础设施的声明式管理与一键重建。

## 二、实验目标

1. 掌握 ROS 基本概念及 YAML 模板结构。
2. 使用 ROS 创建抢占式 ECS 实例。
3. 实现自定义镜像与固定私网 IP 配置。
4. 验证资源栈删除与 ECS 生命周期管理。
5. 建立 Master、Worker 独立资源编排模板。
6. 使用嵌套资源栈实现三台 ECS 一键部署。
7. 设计基于 Sleep 与 DependsOn 的错峰创建机制。
8. 为后续 YunOps 基础设施自动化恢复提供技术基础。

## 三、实验环境

| 服务器 | CPU | 内存 | 私网 IP（示例） | 用途 |
|---|---:|---:|---|---|
| Ansible | — | — | 10.20.30.160 | 常驻自动化管理节点 |
| master01 | 8C | 16 GiB | 10.20.30.161 | Kubernetes 控制平面 |
| node01 | 8C | 64 GiB | 10.20.30.162 | Kubernetes Worker |
| node02 | 8C | 64 GiB | 10.20.30.163 | Kubernetes Worker |

| 配置项 | 配置内容 |
|---|---|
| 云平台 | 阿里云 |
| 地域 | 华东1（杭州） |
| 可用区 | cn-hangzhou-b |
| Master 实例规格 | ecs.e-c1m2.2xlarge |
| Worker 实例规格 | ecs.u1-c1m8.2xlarge |
| 付费模式 | 抢占式实例 |
| 抢占策略 | 自动出价 |
| 保护期 | 1 小时 |
| 中断行为 | 直接释放 |
| 系统盘 | ESSD Entry 80 GiB |
| 公网带宽 | 5 Mbps |
| 公网计费方式 | 按流量计费 |
| 操作系统 | Rocky Linux 9.6 |
| 恢复方式 | ECS 自定义镜像 |

### 3.1 基础设施架构

```text
                     阿里云 VPC
                          |
               VSwitch / Security Group
                          |
          +---------------+----------------+
          |               |                |
      master01          node01           node02
       8C16G            8C64G            8C64G
          |               |                |
          +---------------+----------------+
                          |
                      Kubernetes
                          |
                   Ansible Server
                          |
                        YunOps
```

Ansible 服务器为常驻管理节点，不纳入本次抢占式集群的创建和删除范围。上图为逻辑架构，不代表实际业务流量经过 Ansible。

## 四、IaC 与 ROS 技术原理

### 4.1 什么是 IaC

IaC 全称 Infrastructure as Code，即基础设施即代码。核心思想是使用代码描述基础设施的期望配置，再由编排引擎调用底层 API，实现资源的自动化管理。

传统方式与 IaC 方式：

```text
传统方式                        IaC 方式
运维工程师                      运维工程师
    |                              |
云平台控制台                    YAML / JSON / HCL
    |                              |
手动填写资源配置                资源编排引擎
    |                              |
调用云平台 API                  调用云平台 API
    |                              |
创建云资源                      创建云资源
```

两种方式最终都需要调用云平台 API，但 IaC 将资源配置转化为可版本化、可重复使用的代码。

### 4.2 什么是 ROS

ROS 全称 Resource Orchestration Service，即阿里云资源编排服务。ROS 是托管的资源编排服务，支持通过 YAML、JSON 等模板描述云资源，实现资源创建、更新、删除及生命周期管理。

### 4.3 核心概念

| 英文 | 中文 | 作用 |
|---|---|---|
| Template | 模板 | 描述资源期望配置 |
| Stack | 资源栈 | 管理一组资源的生命周期 |
| Resource | 资源 | 具体的 ECS、VPC 等资源 |
| Properties | 属性 | 定义资源配置 |
| Parameters | 参数 | 提供模板输入 |
| Outputs | 输出 | 返回资源创建结果 |
| Nested Stack | 嵌套资源栈 | 组合多个资源栈 |
| DependsOn | 资源依赖 | 控制资源执行顺序 |

### 4.4 Template、Stack 与 Resource 的关系

```text
Template: master01.yaml
       |
       | Create Stack
       v
Stack: master01
       |
       | 调用 ECS API
       v
Resource: ECS master01
```

Template 是配置文件，Stack 是 ROS 中的资源管理对象，Resource 是实际创建出来的云资源。保存模板不会直接购买 ECS，执行资源栈创建操作后才会创建相应云资源并按其计费规则收费。

## 五、ROS、Terraform 与 Kubernetes 对比

| 对比项目 | ROS | Terraform | Kubernetes |
|---|---|---|---|
| 技术定位 | 云资源编排 | 基础设施编排 | 容器编排 |
| 配置语言 | YAML / JSON | HCL | YAML / JSON |
| 管理对象 | 云资源 | 基础设施资源 | 容器及集群资源 |
| 执行组件 | ROS Engine | Terraform Engine | Controller 等 |
| 资源接口 | 云平台 API | Provider / API | Kubernetes API |
| 状态管理 | Stack | State | etcd / Status |
| 依赖关系 | DependsOn | depends_on | 控制器及资源机制 |
| 部署方式 | 托管服务 | CLI 或托管执行环境 | Kubernetes 控制平面 |

三者可以抽象为：声明式配置 → 解析资源及期望状态 → 调用 API → 管理目标资源。具体实现并不相同。Kubernetes 控制器通常持续进行状态协调，而 ROS 和 Terraform 不会默认像 Deployment 一样持续重建被外部删除的实例。

## 六、ROS YAML 配置骨架

```yaml
ROSTemplateFormatVersion: '2015-09-01'
Description: Example ROS template.
Parameters:
  # 输入参数（按需定义）
Resources:
  # 资源定义
Outputs:
  # 资源输出（按需定义）
```

Resources 是核心部分。例如：

```yaml
Resources:
  ECS:
    Type: ALIYUN::ECS::InstanceGroup
    Properties:
      InstanceName: master01
      InstanceType: ecs.e-c1m2.2xlarge
      MinAmount: 1
      MaxAmount: 1
```

ECS 是资源逻辑名称，Type 是资源类型，Properties 是资源属性，InstanceName 是实际云服务器的名称。InstanceGroup 可以创建一组配置相同的 ECS。本次将数量限制为一台，以便为每个 Kubernetes 节点配置独立的固定私网 IP。

## 七、实验一：创建 master01 资源编排模板

### 7.1 完整 YAML

文件：`master01.yaml`。以下为脱敏复现示例，替换占位符及示例地址后使用。

```yaml
ROSTemplateFormatVersion: '2015-09-01'
Description: Restore Kubernetes master01.

Resources:
  ECS:
    Type: ALIYUN::ECS::InstanceGroup
    Properties:
      # 01. 抢占式实例配置
      InstanceChargeType: PostPaid
      SpotStrategy: SpotAsPriceGo
      SpotDuration: 1
      SpotInterruptionBehavior: Terminate
      MinAmount: 1
      MaxAmount: 1

      # 02. 网络及固定私网 IP
      ZoneId: cn-hangzhou-b
      NetworkType: vpc
      VpcId: vpc-REPLACE_ME
      VSwitchId: vsw-REPLACE_ME
      SecurityGroupId: sg-REPLACE_ME
      PrivateIpAddress: 10.20.30.161

      # 03. 实例规格
      InstanceType: ecs.e-c1m2.2xlarge

      # 04. 系统盘
      SystemDiskCategory: cloud_essd_entry
      SystemDiskSize: 80
      DiskMappings: []

      # 05. 公网配置
      AllocatePublicIP: true
      InternetChargeType: PayByTraffic
      InternetMaxBandwidthOut: 5
      Ipv6AddressCount: 0
      EniMappings: []

      # 06. 继承镜像密码
      PasswordInherit: true

      # 07. 实例名称
      InstanceName: master01

      # 08. 主机名称
      HostName: master01

      # 09. 自定义镜像
      ImageId: m-MASTER01-REPLACE-ME

      ResourceGroupId: rg-REPLACE_ME
      Tags: []

Outputs:
  INSTANCE_ID_LIST:
    Value:
      Fn::GetAtt: [ECS, InstanceIds]
  INSTANCE_PRIVATE_IP_LIST:
    Value:
      Fn::GetAtt: [ECS, PrivateIps]
  HOST_NAME_LIST:
    Value:
      Fn::GetAtt: [ECS, HostNames]
```

原始实验模板也保留了 PublicIps 输出。本文的 VPC 示例不依赖该输出，实际公网 IP 可通过 ECS 控制台或 DescribeInstances API 查询。PasswordInherit 仅为配置属性，不公开实际密码。

### 7.2 创建模板及资源栈

```text
ROS 控制台 → 我的模板 → 创建模板 → 上传 YAML → 保存模板

选择模板 → 配置参数 → 合规预检 → 检查并确认 → 创建资源栈
```

本次没有开通配置审计 Config 服务，因此合规预检出现：

```text
Your Config Service is not enabled.
```

该环节可以跳过，但不代表实例规格、库存等参数已经全部通过校验。

## 八、实验二：抢占式实例计费验证

### 8.1 问题现象

ROS 费用预览显示按量付费价格，未明显体现抢占式折扣。Master 节点曾显示预估费用 `0.958 元/小时`。由于无法仅凭价格预览确认实际计费类型，因此先使用低规格实例实验。

### 8.2 降低实验成本

修改前：

```yaml
InstanceType: ecs.e-c1m2.2xlarge  # 8C16G
```

修改后：

```yaml
InstanceType: ecs.e-c1m1.large    # 2C2G
```

其他配置保持不变。本次低规格实例仅用于验证 ROS 编排与抢占式创建，不用于验证 Kubernetes 性能或稳定性。

### 8.3 三种计费方式的骨架对比

包年包月：

```yaml
InstanceChargeType: PrePaid
Period: 1
PeriodUnit: Month
```

普通按量：

```yaml
InstanceChargeType: PostPaid
SpotStrategy: NoSpot
```

抢占式：

```yaml
InstanceChargeType: PostPaid
SpotStrategy: SpotAsPriceGo
SpotDuration: 1
SpotInterruptionBehavior: Terminate
```

关键区别在于 SpotStrategy。抢占式在 API 层同样属于 PostPaid，因此仅查看 InstanceChargeType 无法判断是不是抢占式实例。自动出价不等同于固定折扣；如需限制计算资源出价，可以研究 SpotWithPriceLimit 与 SpotPriceLimit，但设置过低可能造成创建失败。

### 8.4 实际实例验证

通过 ROS 创建低规格 ECS 后，在实例详情页确认付费类型为 `按量-抢占式实例`。随后正式恢复 8C16G Master，并确认以下配置：

| 验证项目 | 结果 |
|---|---|
| 实例类型 | 抢占式实例 |
| 出价策略 | 自动出价 |
| 保护期 | 1 小时 |
| 中断模式 | 直接释放 |
| 实例规格 | 8C16G |
| 固定私网 IP | 符合预期 |

### 8.5 实际价格查询

Spot Advisor 可查看历史价格、实时市场价格及释放率。实际费用需要通过费用与成本控制台查询账单明细：

```text
费用与成本 → 账单管理 → 账单明细 → 按 ECS 实例 ID 查询
```

应分别关注计算资源、系统盘及公网流量费用。本次确认实例的抢占式计费类型，但尚未完成最终账单统计；不将价格预览或其他可用区的历史均价当作实际成交价格。ROS 预估是否采用普通按量价格计算，仍未获得明确依据。

## 九、实验三：资源栈删除与 ECS 释放

低规格实例创建成功后，通过 ROS 删除测试资源栈。

```text
ROS Stack → Delete Stack → ROS Engine → ECS 删除接口 → 释放 ECS
```

删除时注意资源保留选项。如果不保留 ECS，且没有配置保留策略，ROS 将尝试删除栈内管理的 ECS。

本模板中的 VPC、交换机、安全组和镜像均为已有资源引用，不是资源栈新建的资源，因此不应随本次删除。

删除后应检查资源栈状态、ECS 是否释放、系统盘是否随实例释放、是否存在残留收费资源及自定义镜像是否仍存在。本次已执行删除操作，未保留完整的逐项释放验收记录。

**删除 Stack 不等于删除 Template。** 模板可以反复用于资源重建。

## 十、实验四：创建 Worker 节点模板

Master 模板验证成功后，继续创建 `node01.yaml` 和 `node02.yaml`。三个模板共用相同的配置骨架，主要区别在实例规格、私网 IP、实例名称、主机名称及自定义镜像。

### 10.1 node01 核心差异

```yaml
PrivateIpAddress: 10.20.30.162
InstanceType: ecs.u1-c1m8.2xlarge
InstanceName: node01
HostName: node01
ImageId: m-NODE01-REPLACE-ME
```

### 10.2 node02 核心差异

```yaml
PrivateIpAddress: 10.20.30.163
InstanceType: ecs.u1-c1m8.2xlarge
InstanceName: node02
HostName: node02
ImageId: m-NODE02-REPLACE-ME
```

| 节点 | 实例规格 | CPU | 内存 | 镜像名称 |
|---|---|---:|---:|---|
| master01 | ecs.e-c1m2.2xlarge | 8 | 16 GiB | master01_38 |
| node01 | ecs.u1-c1m8.2xlarge | 8 | 64 GiB | node01_38 |
| node02 | ecs.u1-c1m8.2xlarge | 8 | 64 GiB | node02_38 |

## 十一、故障排查：ROS 实例规格校验失败

### 11.1 故障现象

创建 node01 资源栈时返回 `StackValidationFailed`。错误涉及实例规格、系统盘、网络类型、计费方式及可用区组合。

最初模板选择了 `ecs.u1-c1m4.4xlarge`，即 16C64G，但并不是本次实际希望购买的 Worker 规格。

### 11.2 排查过程

首先检查 YAML 语法及抢占式参数，然后关注 InstanceType、SystemDiskCategory、ZoneId、InstanceChargeType 与 SpotStrategy。

进入 ECS 普通购买页面，选择杭州 B、抢占式、8 核、64 GiB，确认实际目标型号为 `ecs.u1-c1m8.2xlarge`。

### 11.3 修复方案

修改前：

```yaml
InstanceType: ecs.u1-c1m4.4xlarge
```

修改后：

```yaml
InstanceType: ecs.u1-c1m8.2xlarge
```

两个 Worker 模板统一升级为 v2，按照实际购买需求修正规格并完成后续编排。

### 11.4 故障总结

YAML 语法正确不等于资源组合可用。实例型号存在，也不代表指定可用区、计费类型、云盘组合必然可售。本次明确修正了目标型号选择错误，但原始校验错误具体由哪一项可售条件触发，未通过库存 API 单独确认。

## 十二、实验五：嵌套资源栈实现一键部署

独立节点模板需要分别创建资源栈。为降低操作成本，引入 Nested Stack，通过一个父模板引用三个子模板。

```text
              k8s-cluster.yaml
                     |
                Parent Stack
                     |
        +------------+------------+
        |            |            |
    Master01       Node01       Node02
    Child Stack    Child Stack  Child Stack
        |            |            |
    ECS Master     ECS Worker   ECS Worker
```

嵌套资源栈配置骨架：

```yaml
Resources:
  Master01:
    Type: ALIYUN::ROS::Stack
    Properties:
      TemplateId: MASTER-TEMPLATE-ID
      TemplateVersion: v3
      ResourceGroupId: rg-REPLACE_ME
```

| 参数 | 作用 |
|---|---|
| ALIYUN::ROS::Stack | 创建嵌套资源栈 |
| TemplateId | 指定子模板 ID |
| TemplateVersion | 指定子模板版本 |
| ResourceGroupId | 指定子资源栈所属资源组 |

父模板不需要重新编写三个 ECS 的全部属性。固定模板版本可以减少后续修改带来的意外影响。

## 十三、资源组与资源栈的区别

Resource Group 是资源组，主要用于资源分类及权限管理；Stack 是资源栈，用于资源编排及生命周期管理；Template 描述资源配置。

```text
Resource Group（资源分类）
  |
  +-- Parent Stack（创建时指定资源组）
        |
        +-- Master01 Child Stack（父模板 ResourceGroupId）
        |     +-- ECS master01（子模板 ResourceGroupId）
        +-- Node01 Child Stack
        |     +-- ECS node01
        +-- Node02 Child Stack
              +-- ECS node02
```

父栈所属资源组通过控制台或 CreateStack API 指定；子栈所属资源组通过父模板中的 ResourceGroupId 指定；ECS 所属资源组通过各自子模板中的 ResourceGroupId 指定。本次方案显式配置资源组，便于后续自动化管理。资源组不是网络隔离组件。

## 十四、资源依赖与错峰创建

### 14.1 并行创建

如果三个子资源栈之间没有依赖关系，ROS 可以并行调度，整体部署速度较快，但不能控制节点的发起顺序。

```text
T+0s
  +-- master01
  +-- node01
  +-- node02
```

### 14.2 严格串行创建

ROS 支持资源级别的 DependsOn 属性，与 Type、Properties 同级，而不是写在 Properties 内。

```yaml
Node01:
  Type: ALIYUN::ROS::Stack
  DependsOn: Master01
  # Properties 略

Node02:
  Type: ALIYUN::ROS::Stack
  DependsOn: Node01
  # Properties 略
```

```text
Master01 创建成功 → Node01 创建成功 → Node02 创建成功
```

这种方案需要等待前一个资源创建成功才开始后一个资源，但 ROS 创建成功并不等于操作系统初始化完成，更不等于 Kubernetes API Server 已就绪。

### 14.3 错峰创建

本次希望按如下时间发起创建，不强制等待前一台 ECS 完全创建成功：

```text
T+0s     master01 开始创建
T+20s    node01 开始创建
T+40s    node02 开始创建
```

因此采用 Sleep 资源的设计方案：

```yaml
Wait20Seconds:
  Type: ALIYUN::ROS::Sleep
  Properties:
    CreateDuration: 20
```

CreateDuration 以秒为单位。将 Sleep 与 DependsOn 组合，可以近似控制各节点创建的发起时间。

## 十五、最终集群编排模板

文件：`k8s-cluster.yaml`。以下是本次错峰编排设计的脱敏版本，替换模板 ID 与资源组 ID 后使用。

```yaml
ROSTemplateFormatVersion: '2015-09-01'
Description: Restore Kubernetes cluster with staggered deployment.

Resources:
  # 01. 创建 Master 子资源栈
  Master01:
    Type: ALIYUN::ROS::Stack
    Properties:
      TemplateId: MASTER-TEMPLATE-ID
      TemplateVersion: v3
      ResourceGroupId: rg-REPLACE_ME

  # 02. 等待20秒
  Wait20Seconds:
    Type: ALIYUN::ROS::Sleep
    Properties:
      CreateDuration: 20

  # 03. 创建 Node01 子资源栈
  Node01:
    Type: ALIYUN::ROS::Stack
    DependsOn: Wait20Seconds
    Properties:
      TemplateId: NODE01-TEMPLATE-ID
      TemplateVersion: v2
      ResourceGroupId: rg-REPLACE_ME

  # 04. 等待40秒
  Wait40Seconds:
    Type: ALIYUN::ROS::Sleep
    Properties:
      CreateDuration: 40

  # 05. 创建 Node02 子资源栈
  Node02:
    Type: ALIYUN::ROS::Stack
    DependsOn: Wait40Seconds
    Properties:
      TemplateId: NODE02-TEMPLATE-ID
      TemplateVersion: v2
      ResourceGroupId: rg-REPLACE_ME
```

### 15.1 执行时间线

```text
ROS Parent Stack
        |
        +-- Master01 ---------------------> ECS
        |
        +-- Sleep 20s
        |       |
        |       +-- Node01 ---------------> ECS
        |
        +-- Sleep 40s
                |
                +-- Node02 ---------------> ECS
```

创建父栈前，需要确认三个固定私网 IP 均未被现有实例占用，避免和独立资源栈重复创建。选择正确地域、资源组与回滚设置后，在 ROS 控制台使用总模板执行一次创建栈操作即可。

### 15.2 注意事项

20 秒和 40 秒是人为设置的调度间隔，并不是 Kubernetes 的技术要求。两个 Sleep 与 Master01 可以并行调度，计时从各自资源实际开始执行时起算。因此该设计不能保证三次 ECS API 请求精确相差20秒，也不能保证 Master 创建失败时 Worker 不会发起创建。

通过已有镜像恢复的 Worker 通常可以重试连接 Kubernetes API Server，但如果需要严格判断服务就绪，应增加健康检查与状态判断机制。

本次已反馈集群基础设施成功构建；最终资源栈事件日志未留存于本文，实际错峰时间尚未独立统计。

## 十六、ROS 完整执行链路

```text
运维工程师
      |
      | 创建资源栈
      v
阿里云 ROS 控制台
      |
      | CreateStack API
      v
ROS Engine
      |
      | 解析 YAML / Resources / Properties
      | 分析资源依赖关系
      v
创建 Parent Stack
      |
      +-- Master01 Child Stack
      +-- Node01 Child Stack
      +-- Node02 Child Stack
      |
      v
调用 ECS OpenAPI
      |
      v
ECS 实例创建 / 自定义镜像 / 固定私网 IP 配置
      |
      v
ROS 记录资源状态
      |
      v
Stack 创建成功
```

这是基础设施创建的控制链路。Kubernetes 节点通信属于另一个层面：

```text
Worker kubelet
      |
      | HTTPS / Kubernetes API
      v
Master API Server :6443
      |
      v
Kubernetes 控制平面
```

ROS 不参与 Kubernetes 业务流量转发，也不负责 Pod 的运行调度。

## 十七、部署后验证

完成 ROS 资源编排后，应分别验证基础设施及 Kubernetes 状态。

### 17.1 ROS 资源验证

在父资源栈详情页检查父栈状态、三个子栈状态、ECS 实例 ID、资源创建事件、私网 IP、实例规格、抢占策略及实际错峰时间。

### 17.2 Linux 连通性验证

在 Ansible 管理服务器执行（地址为脱敏示例，复现前替换）：

```bash
for ip in 10.20.30.161 10.20.30.162 10.20.30.163
do
    echo "Checking ${ip}"
    ping -c 2 -W 2 "${ip}"
done
```

```bash
ssh root@10.20.30.161 hostname
ssh root@10.20.30.162 hostname
ssh root@10.20.30.163 hostname
```

SSH 连通性检查应保留正常的主机密钥校验；重建后如遇到主机密钥变化，应先通过可信途径核对身份，而不是盲目关闭校验。

### 17.3 Kubernetes 控制平面验证

在已经配置 Kubernetes 管理凭证的服务器执行：

```bash
kubectl get nodes -o wide
kubectl get --raw='/readyz?verbose'
kubectl get pods -n kube-system -o wide
```

### 17.4 业务工作负载验证

```bash
kubectl get pods -A -o wide
kubectl get deployment -A
kubectl get pvc -A
```

通过 ECS 自定义镜像恢复服务器，不代表所有 Kubernetes 业务与持久化数据都能自动恢复。还需关注 etcd 数据、证书有效期、容器运行时、节点注册状态、存储卷及镜像创建时间。本次阶段验收以 ROS 基础设施编排为主，上述 Kubernetes 检查为完整恢复的后续验收流程，不代表已经取得这些命令的实际结果。

## 十八、资源生命周期及风险管理

```text
创建模板 → 创建资源栈 → 创建云资源
                         |
                   更新 / 删除资源栈
                         |
                   更新 / 释放云资源
```

需要注意以下风险：

1. 创建前确认固定私网 IP 未被占用。
2. 确认指定可用区的实例规格与抢占式库存。
3. 创建失败时合理启用回滚机制。
4. 删除父栈可能同时删除全部子栈与 ECS，注意保留策略及残留资源。
5. 重要数据独立备份，不能仅依赖系统镜像。
6. 抢占式实例被外部回收后，需要处理原资源栈的实际状态。
7. 模板需要版本管理及敏感配置保护。
8. 实际费用通过账单验证，不能仅依赖 ROS 预估价格。

独立节点栈和父栈不能重复创建同一固定 IP 的节点。常驻 Ansible 节点及已有网络资源不应纳入本次删除范围。

## 十九、后续演进：集成 YunOps 智能运维平台

### 19.1 未来架构

```text
              YunOps Web UI
                     |
              YunOps Backend
               Python / Go
                     |
                ROS OpenAPI
                     |
              ROS Parent Stack
                     |
        +------------+------------+
        |            |            |
    master01       node01       node02
        |            |            |
        +------------+------------+
                     |
                Kubernetes
```

### 19.2 自动化恢复流程设计

```text
发现抢占式节点异常
         |
检查 ECS 实例真实状态
         |
确认实例已经被释放
         |
检查原资源栈及固定 IP
         |
调用 ROS API 重建缺失的 ECS
         |
检查 SSH 及系统状态
         |
检查 Kubernetes Node Ready
         |
检查业务工作负载
         |
记录恢复结果及发送告警
```

后续计划研究的 API：

| API | 作用 |
|---|---|
| CreateStack | 创建资源栈 |
| GetStack | 查询资源栈 |
| ListStacks | 查询资源栈列表 |
| ListStackResources | 查询栈内资源 |
| ListStackEvents | 查询资源栈事件 |
| UpdateStack | 更新资源栈 |
| DeleteStack | 删除资源栈 |

最终目标是将人工基础设施重建转化为可检测、可调度、可验证、可追溯的自动化恢复流程。该部分属于后续规划，本次尚未完成 API 集成及无人值守恢复。

## 二十、实验成果与总结

| 实验内容 | 状态 |
|---|---|
| ROS YAML 模板编写 | 完成 |
| 2C2G 抢占式实例创建 | 完成 |
| 正式 Master 抢占式实例创建 | 完成 |
| 固定私网 IP / 自定义镜像配置 | 完成 |
| 资源栈删除实验 | 已执行删除操作 |
| Worker 实例规格排查 | 完成 |
| 三节点独立模板建设 | 完成 |
| 嵌套资源栈一键编排 | 完成（实验反馈） |
| Sleep 与 DependsOn 错峰方案 | 完成设计 |
| 实际错峰间隔统计 | 待记录 |
| 实际账单成本统计 | 待统计 |
| Kubernetes 完整恢复验收 | 待补充 |
| ROS API 自动化调用 | 后续建设 |
| YunOps 自动化恢复集成 | 后续建设 |

整个技术演进过程：

```text
手动创建 ECS
      |
单台 ECS YAML 模板
      |
抢占式资源编排
      |
多节点独立模板
      |
Nested Stack
      |
一键部署集群基础设施
      |
后续 ROS API 自动化
      |
YunOps 基础设施自动恢复
```

本次实验将 Kubernetes 实验室基础设施从传统人工购买转化为基于 YAML 的声明式资源编排，并加深了对 IaC、资源依赖、资源生命周期与云平台 API 的理解。

基础设施即代码的价值不仅是将控制台操作转换为 YAML，更重要的是将人工经验转化为标准化、可重复、可管理的工程能力。

## 二十一、参考文档

- [阿里云 ROS 快速入门](https://help.aliyun.com/zh/ros/getting-started)
- [ROS 模板快速入门](https://help.aliyun.com/zh/ros/user-guide/getting-started-with-templates)
- [ALIYUN::ECS::InstanceGroup](https://help.aliyun.com/zh/ros/developer-reference/aliyun-ecs-instancegroup/)
- [ALIYUN::ROS::Stack](https://help.aliyun.com/zh/ros/developer-reference/aliyun-ros-stack)
- [ALIYUN::ROS::Sleep](https://help.aliyun.com/en/ros/developer-reference/aliyun-ros-sleep)
- [ROS 资源价格预估](https://help.aliyun.com/zh/ros/user-guide/estimate-resource-prices)
- [ROS CreateStack API](https://help.aliyun.com/zh/ros/developer-reference/api-ros-2019-09-10-createstack)
- [ROS 删除资源栈](https://help.aliyun.com/zh/ros/user-guide/delete-a-stack/)

---

**个人实验室 2.0 · IaC 基础设施自动化建设**

**技术积累：Cloud Native / DevOps / SRE / Platform Engineering / AI Infra**
