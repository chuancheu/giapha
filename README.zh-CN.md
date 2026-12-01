[Tiếng Việt](README.md) · [English](README.en.md) · **简体中文**

<p align="center"><img src="docs/images/icon.png" width="96" alt="icon"></p>

# 家谱创建软件（Phần mềm tạo lập gia phả）

[![CI](https://github.com/chuancheu/giapha/actions/workflows/ci.yml/badge.svg)](https://github.com/chuancheu/giapha/actions/workflows/ci.yml)
[![License: PolyForm NC](https://img.shields.io/badge/license-PolyForm%20Noncommercial-orange.svg)](LICENSE)

> **本软件完全免费发布**：不出售、不收费、无广告。
> 如果有人向您收取本软件的费用，请告知作者。

用于编制家谱的桌面软件。数据保存在您自己的电脑上（**本地优先**），并采用**端到端加密**。
每个家谱只需**一个密钥，编辑人数不限**；无需账号、手机号或 Zalo。
界面支持**越南语、英语、中文**。

![截图](docs/images/screenshot-zh.png)

## 功能

- **谱系图**：缩放/拖动，三种视图（整个家谱、后代、祖先），可导出 **PNG / 矢量 PDF**。
- **一个家谱一个密钥**：持有密钥的人都能编辑；另有只读密钥。采用 AES-256-GCM 加密。
- **连线上的关系备注**：正室、二房、已离婚、养子、嗣子等。
- **提醒补充父母**：没有父母记录的人物上有 ↑ 按钮；可确认“这是最上一代”。
- **撤销 / 重做**（Ctrl+Z / Ctrl+Y），适用于所有编辑，并像普通编辑一样同步。
- **安全的密钥申请/授予**：发送（不保密的）申请码，收回只为您的电脑加密的授权码；无需在聊天中发送明文密钥。[详情](docs/KEY-SHARING.md)
- **人物头像照片**（自动缩小，并与数据一起加密）。
- **可选同步**：通过中继服务器（默认关闭），或用 `.gpsync` 同步包分享。
- **合并重复人物**、**数据检查**（子女早于父母出生、亲子关系循环等）、不带声调符号也能搜索。
- 使用 SQLite 存储；多台电脑同时编辑，结果最终一致且不会丢失数据。

## 安装与运行

**最简单（Windows）：** 在 [Releases](../../releases) 下载 `giapha-<版本>-windows.zip`，解压后运行 `giapha.exe`。

**从源码运行**（Python >= 3.10）：

```bash
pip install -e ".[gui]"
python run.py                 # 启动应用（或：python run.py sample.gpa）
python examples/make_sample.py sample.gpa   # 生成 21 人的示例家谱
```

在 Windows 上若 `python` 无法识别，请使用 `py -m pip ...` 和 `py run.py`。
在 *帮助 → 语言* 中切换语言（需重启），或设置环境变量 `GIAPHA_LANG=zh`。

**自行打包 .exe：** 在 Windows 上运行 `scripts\build_exe.bat`，输出在 `dist\giapha\`。
也可以向 GitHub 推送 `v0.8.0` 标签：`release.yml` 工作流会自动构建并把压缩包附到 Release。

## 分享家谱

1. **创建家谱**：应用会生成一个**密钥**，请妥善保存。丢失密钥就无法与他人同步。
   `.gpa` 文件本身也包含密钥，请像保护数据一样保护它。
2. 邀请亲属最安全的方式：对方选择**申请加入密钥…**并把申请码发给您；您选择 *家谱 → 为他人授予密钥…* 并把授权码发回（[详情](docs/KEY-SHARING.md)）。也可在 *家谱 → 密钥…* 查看密钥后自行发送。
3. 对方选择**用密钥加入**，然后通过 **`.gpsync` 同步包**（文件 → 导出/导入同步包）经邮件、U 盘或聊天软件交换数据，
   或开启通过服务器的**同步**（[服务器说明](docs/SERVER.md)，越南语）。

## 运行测试

```bash
pip install -e ".[dev]"
python -m pytest -q          # 约 243 个测试；界面以离屏模式运行（QT_QPA_PLATFORM=offscreen）
```

## 文档

- [架构与设计决策](docs/ARCHITECTURE.md)（越南语）· [中继服务器](docs/SERVER.md) · [翻译指南](docs/TRANSLATING.md)
- [更新日志](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md) · [安全](SECURITY.md)

## 尚未完成

重复家谱提示界面（需要服务器端索引）、每人多张照片、GEDCOM/Excel 导入导出。
已在 Linux 上自动测试；Windows/macOS 在 CI 中运行，但尚未完整手动测试。

## 作者

**Phan Huỳnh Long** · TikTok / YouTube / Telegram：**kudenkudo** · Facebook：**chuancheu**

采用 [PolyForm Noncommercial 1.0.0](LICENSE) 许可证：**可免费用于非商业目的**（家庭、宗族、个人、研究、学校、慈善机构），可复制、修改和分享。**未经作者许可，不得出售、收费或用于商业用途。** 再分发时请保留 `LICENSE` 文件。本软件属于源码可见，并非 OSI 定义的开源软件。
