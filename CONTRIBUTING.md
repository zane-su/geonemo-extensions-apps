# 贡献与验证

[项目职责](docs/architecture.md) · [数据约定](docs/data.md) · [Agent 工具](docs/agent.md) · [验证范围](docs/validation.md)

## 选择修改位置

- 上游 SDK、标准服务、基础 Clay 语料、CPU 依赖、Milvus 和 Maritime 实际执行器的变更属于第一仓。改变跨仓接口时，记录所用平台基线及向前兼容条件。
- 新增实验模型需要增加一个 `*_part.py`、能力与就绪检查、输入约束、隔离推理、文件校验和独立 Skill。可以对照 [SAM](geoext/lab/sam_part.py)、[任务输入](geoext/earth/contracts.py)和[注册](geoext/earth/registration.py)。
- 数据接入保持版本不可变，严格区分未知、无效、空标注与未检出。检查训练、验证、测试以及同地点跨期泄漏。新质量字段需注明分母和缺失语义。
- MCP 工具只承接明确的单项操作。新增工具先按完整模式处理，逐项判断能否放进只读表。保留模型按返回结果自主选工具的能力。固定调用次序只放在指定案例或回归测试。
- 每个展示组件要能处理缺失、仍在运行、失败、输出已损坏和调用被拒绝的情况。保留传感器、原始数据、父任务和评估口径。尽量用合成输入复现小问题。

## 检查

无需安装即可运行 `bash scripts/check.sh basic`。安装后按[验收说明](docs/validation.md)选择相关测试。提交阶段运行以下命令。

```bash
git diff --cached --check
bash scripts/check.sh source
```

`source` 核对暂存内容。在没有 Git 的全新解压目录中核对完整文件树。它要求验证记录和运行代码、锁文件、Skill、测试保持一致。修改业务代码后请完成对应联测，再根据 [snapshot.py](scripts/snapshot.py) 生成并复核摘要。不要为了让检查通过而只修改摘要里的哈希。

说明修改目的、涉及的接口和实测范围。环境缺少模型或数据时，请明确标出未执行项。原创贡献采用本仓 MIT 许可，引用或修改第三方代码必须保留来源与必要声明。
