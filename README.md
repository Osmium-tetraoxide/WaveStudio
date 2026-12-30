<p align="center">
  <img src="apps/desktop/build/icon.png" width="128" alt="WaveStudio Icon" />
</p>

<h1 align="center">WaveStudio</h1>

<p align="center">
  <strong>Windows 论文级波函数分析、光追渲染与反应路径桌面工作站（BYOB 零版权风险架构）</strong><br/>
  <em>Windows publication-grade wavefunction analysis, ray-traced visualization, reaction path / IRC profile &amp; FastMCP workstation</em>
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%20x64-0078D6?style=flat-square" />
  <img alt="Stack" src="https://img.shields.io/badge/stack-Electron%20%2B%20React%20%2B%20FastAPI%20%2B%20FastMCP-0EA5E9?style=flat-square" />
  <img alt="License" src="https://img.shields.io/badge/license-MIT-22C55E?style=flat-square" />
</p>

---

## ✨ 项目简介 | Overview

**WaveStudio** 将 **Multiwfn** 波函数分析引擎、实时正交 3D/2D 科学视口、无头 **VMD 2.0 + TachyonInternal** 论文级光追、纯 Python / VMD 双档 **反应路径与 IRC 能垒图**、**论文多子图拼版器** 与内置 **FastMCP AI 协同接口** 整合进同一个原生 Windows 桌面窗口。

- **输入零拷贝**：直接读取本机 `.chk / .fch / .fchk / .wfx / .molden / .out / .log`（含非英文路径轻提示）。
- **输出隔离**：每次任务独立分配 `runs/` 子目录作为工作目录，避免 `density.cub` 等文件互相覆盖或污染原始算例目录。
- **静默调度**：Windows 下统一使用 `CREATE_NO_WINDOW`，彻底消除黑框闪烁，支持 WebSocket 实时推日志与一键取消进程树。

---

## 🚀 核心功能一览 | Features

| 模块 | 主要能力 |
|---|---|
| **Module 1｜分子轨道** | HOMO / LUMO / 指定轨道实时正交等值面预览 + 一键生成 **2×2 / 横向阶梯 4 联前线轨道组图** |
| **Module 2｜表面静电势 (ESP)** | `cubegen` 极速加速、极值点 (`Vs,min` / `Vs,max` / `MPI`) 解析、自适应色标范围与 **连续透明度调节** |
| **Module 3｜弱相互作用** | NCI-RDG / IGMH 3D 填色等值面 + 交互式 BGR 散点图 |
| **Module 4｜激发态分析** | 空穴-电子 3D、TDDFT 汇总表、TDM 跃迁密度热图 (`18→2`)、IFCT Hirshfeld 电荷转移矩阵 (`18→8`) |
| **Module 5｜成键、电荷、AIM & CDFT** | Hirshfeld / ADCH / CM5 电荷、Mayer / LBO (`9→8`) / NAdO 键级（**支持逐键单独标注**）、完整 AIM 拓扑（BCP/RCP/CCP + 键径）、空间格点与差分密度 (`5/13`)、CDFT 福井函数/双描述符 (`22→2 / 22→6`)、2D 平面填色等高线 (`4`) |
| **Module 6｜光谱与态密度** | UV-Vis / ECD / IR（支持实验谱叠加、重展宽与峰标注），以及 **DOS / PDOS / OPDOS / Fermi 能级 / d 带中心 / COHP & ICOHP** |
| **Module 7｜反应路径 / IRC 能垒图** | **IRC 连续模式**（严格 `R+IRC+P` 端点 Kabsch RMSD + `|ΔE|` 校验与自动翻转）、**电化学阶梯平台模式**（文件或手动 `kcal/mol`/`eV`）、**多步无缝拼接**、**多路径同图对比**、**双档 3D 关键结构**（Python 快速预览 / VMD 2.0 批量光追 + 红色 3D 虚线键 + **`Å` 活性键长徽标** + 全局/逐点视角旋转） |
| **3D IRC 轨迹播放器** | 将 Gaussian IRC 全部帧一键载入 3D 视口播放（动态成键/断键、拖动进度、一键跳 TS、倍速控制、导出当前帧 `.xyz`） |
| **论文多子图拼版器** | 一键收入光追图 / 2D 谱图 / 反应路径图 / 本地图片，`auto / 1×2 / 2×2 / 2×3` 布局，`(a)(b)(c)` 序号标注，导出 **PNG / PDF / SVG**（300/600 DPI） |
| **工程复现、批处理与 AI 协同** | `.mwproj` 快照（含 `reaction_profile`）、同系物批处理队列、Blender AI 精修交接包与提示词、`runs/` 磁盘缓存统计与清理、内置 **FastMCP** (`127.0.0.1:<port>/mcp`) |

---

## ⚖️ BYOB 版权零风险声明 & 学术引用

- 本仓库及安装包**严禁且不包含** `Multiwfn.exe`、`vmd.exe`、`tachyon_WIN32.exe`、`formchk.exe`、`cubegen.exe` 或 `blender.exe`。
- 首次启动 WaveStudio 时，请在「设置」页指定您本机已安装的外部引擎路径（配置仅保存在本地 `%APPDATA%\WaveStudio\config.json`）。
- 每次分析与出图后，软件会根据实际调用的模块自动生成对应的 **`citations.bib`**，方便论文引用。

---

## 📦 快速开始 | Quick Start

### 终端用户（推荐）
1. 前往 [**Releases**](https://github.com/Osmium-tetraoxide/WaveStudio/releases) 下载最新 Windows x64 安装包 `WaveStudio-0.1.0-Setup.exe`。
2. 双击安装并启动 **WaveStudio**。
3. 首次打开在设置页选择本机 `Multiwfn.exe`、`vmd.exe`（以及可选的 Gaussian 工具目录 `g16w_dir`），保存体检后即可使用。

### 开发者构建 | Development

环境要求：Windows 10/11 x64、Python 3.12 (`uv`)、Node.js 20+ (`pnpm`)。

```powershell
# 1. 安装 Python 后端依赖
uv sync

# 2. 校验契约 Schema 并运行测试
.\.venv\Scripts\python.exe schemas\validate_schemas.py
.\.venv\Scripts\python.exe -m pytest -q

# 3. 安装前端依赖并启动桌面端开发模式
Set-Location apps\desktop
pnpm install
pnpm run dev

# 4. 打包 Python 后端 & Windows 安装包
Set-Location ..\..
.\.venv\Scripts\pyinstaller.exe --clean --noconfirm packaging\wavestudio_backend.spec
Set-Location apps\desktop
pnpm run dist:win
```

---

## 📄 开源协议 | License

本项目基于 [MIT License](LICENSE) 开源。
