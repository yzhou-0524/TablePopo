# 🐱 猫咪桌宠工坊 — 微信小程序 Demo

用于验证「上传宠物照片 → 生成卡通形象 → 输入性格爱好生成专属行为 → 模拟桌面互动试玩 → 导出 Windows 一键安装 `.exe`」完整交互与视觉风格的微信小程序原型。

## 🚀 在微信开发者工具中运行（30 秒）

1. 打开 **微信开发者工具**。
2. 点击 **导入**（或新建 → 导入项目）：
   - **目录**：选择 `D:\Personal\TablePopo\miniprogram-demo`
   - **AppID**：填入你刚注册的小程序 AppID（或点「测试号」先直接体验）
   - **后端服务**：选择「不使用云服务」
3. 点击 **导入**，即可在左侧模拟器里完整体验全部 4 个页面！

## 📱 页面与流程

1. **首页 (`pages/index/index`)**：卡通主视觉 + 互动吉祥物 Popo + 3 步流程说明 + 历史草稿列表。
2. **定制页 (`pages/create/create`)**：上传宠物照片（支持相册/拍照或示范猫 Popo）→ 生成卡通形象与 8 套动作预览 + 3 种画风切换；点选或输入性格/爱好文本 → 实时解析并生成对应的桌宠行为清单。
3. **试玩预览页 (`pages/preview/preview`)**：内置模拟 Windows 电脑桌面，支持切换冬/夏/日常季节，实时点按试玩「摸摸头、戳一戳（飞机耳/轻咬）、抱起来（冬天贴贴/夏天拒抱挣脱）、敲键盘、晃鼠标、抛冻干」及定制开机欢迎语。
4. **导出 EXE 页 (`pages/export/export`)**：模拟云端打包进度，输出 `<宠物名>桌宠_一键安装.exe` 信息卡，支持一键复制真实可下载安装的 `PopoDesktopPet_Setup.exe` 直链及专属行为配置 JSON。

## 🛠️ 后续接入真实云端（从 Demo 升级正式版）

- **真实照片卡通化**：在 `pages/create/create.js` 的 `_runDemoAvatarGeneration` 接入后端生图 API（参考 [scripts/process_sprites.py](../scripts/process_sprites.py) 绿幕自动抠图 + 对齐）。
- **千人千宠动态打 EXE**：在 `pages/export/export.js` 将 `buildExportConfig(pet)` 输出的 JSON 与新生成立绘发往 Windows 构建机（复用 [scripts/build_installer.py](../scripts/build_installer.py) + [installer/TablePopo.iss](../installer/TablePopo.iss)），自动返回专属 `.exe` 下载链接。
