# 贡献指南

[English](../../CONTRIBUTING.md) | **简体中文**

[架构](architecture.md) · [数据约定](data.md) · [Pi 工具](agent.md) · [测试记录](validation.md)

## 修改哪个项目

模型 Pack、数据导入、Pi 工具和任务页面都在这里开发。涉及 Clay 语料、CPU 依赖、Milvus、上游 SDK 集成或 Maritime 检测器的改动，请到 [GeoNeMo AMD CPU](https://github.com/zane-su/geonemo-amd-cpu/blob/main/README.zh-CN.md) 提交。如果两个项目的接口都要改，请在变更说明中写明兼容的平台版本。

## 开发时注意什么

- **模型。** 参考 [SAM](../../geoext/lab/sam_part.py) 增加 `*_part.py`，定义[输入参数](../../geoext/earth/contracts.py)并[注册](../../geoext/earth/registration.py)模型。补齐就绪检查、独立推理环境、结果文件校验和对应的 Skill。
- **数据。** 更新样本时保留旧版本。区分未知标注、无效标注、已标注但无目标和模型未检出。检查同一地点的不同日期是否跨越了训练、验证和测试划分。增加质量指标时注明分母和缺失值的含义。
- **MCP。** 一个工具完成一项操作，返回下一步可以引用的任务号或结果。将固定调用顺序留在回归测试和指定案例中，让 Pi 根据查询结果选择后续操作。新增工具默认放入完整模式，确认权限后再考虑加入只读模式。
- **界面。** 页面要能显示运行中、失败、访问被拒绝和文件缺失或损坏等状态。结果旁保留传感器、原始数据、父任务和指标定义。小问题优先用合成样本复现。

## 提交前运行检查

刚检出源码即可运行 `bash scripts/check.sh basic`。安装后按[测试说明](validation.md)选择相关用例。暂存本次修改后运行以下命令。

```bash
git diff --cached --check
bash scripts/check.sh source
```

在 Git 工作区中，`source` 检查暂存内容。在新解压的源码目录中，它检查整棵文件树。验证记录包含运行代码、依赖锁、Skill 和测试的摘要。改动这些文件后，请重跑相关联测，再用 [snapshot.py](../../scripts/snapshot.py) 生成结果并复核。

更新 README 截图时，先检查画面中有无个人信息、任务编号、路径或凭据。将审核过的 PNG 放入 `docs/screenshots/`，在仓库根目录运行 `LC_ALL=C sha256sum docs/screenshots/*.png > docs/screenshots.sha256`，再检查暂存内容。

提交说明里请写明修改目的、涉及的接口、已验证的场景和未运行的测试。原创贡献采用 [MIT](../../LICENSE)。引用或改编第三方代码时，请保留来源和相应声明。
