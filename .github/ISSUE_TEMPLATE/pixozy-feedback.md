---
name: Pixozy Model / Launch Defect Feedback
about: 反馈模型导出、导入、前台预览、生产稿或 Skills 规则误报/漏报问题（请勿提交隐私信息或原始素材 ZIP）
title: "[Feedback] "
labels: ["feedback"]
---

> 💡 **推荐使用自动化脱敏收集脚本一键生成本 Issue**：
> ```bash
> python3 skills/pixozy-pod-model-builder/scripts/collect_pixozy_feedback.py \
>   --zip ./raw-export.zip \
>   --category export-bug \
>   --source-platform Gossby \
>   --target-platform Shoplazza \
>   --summary "简要描述异常现象"
> ```
> 脚本会自动脱敏（清除邮箱、本地路径、店铺子域名、URL 签名参数与密钥）、计算去重指纹，并生成预填 GitHub Issue 链接。

## 一、基础与环境信息
- 反馈分类：`export-bug` / `import-bug` / `preview-mismatch` / `production-mismatch` / `csv-launch` / `skill-rule-gap` / `false-positive`
- 初步定位阶段：`1-source` / `2-collector` / `3-tools-zip` / `4-admin-import` / `5-campaign-storefront` / `unknown`
- Skills 版本：`v2.1.0`
- 来源平台（如 Gossby / Duckbe / Macorner）：
- 目标店铺平台（Shopify / Shoplazza / Shopline）：
- 采集插件版本：
- 参考商品链接：

## 二、现象与预期
- **实际表现**：
- **预期效果**：

## 三、自动化诊断摘要（已脱敏）
（粘贴 `diagnose_and_fix_pixozy_zip.py` 或 `collect_pixozy_feedback.py` 输出的兼容性摘要与关键错误/告警）

## 四、四阶段排查定位
| 阶段 | 观察结果 |
| :--- | :--- |
| 1. 来源站点 | |
| 2. 采集助手 | |
| 3. Pixozy Tools 导出 ZIP | |
| 4. Admin 导入 JSON / 营销活动 | |

## 五、隐私保护提醒
- ❌ 切勿在公开 Issue 中粘贴店铺后台账号、客户信息、API Token 或私有店铺域名。
- 📦 如需提供原始导出 `.zip`、修复对照 `.zip` 或 Admin `artwork.json`，请通过**私下渠道**发给开发团队。
