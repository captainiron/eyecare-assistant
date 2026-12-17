# 远眺 · 护眼助手 (EyeCare Assistant)

一款为 Windows 10 / 11 打造的轻量、温馨、不打扰日常工作的桌面远眺护眼小工具。默认每 **10 分钟** 在屏幕顶部居中轻柔滑出暖色磨砂灵动胶囊，引导你向远处眺望 **20 秒**，无需点击，自然完成并自动收起。

![顶部灵动胶囊效果](docs/preview_dynamic_pills.png)

![托盘快捷控制面板效果](docs/preview_tray_panels.png)

## 特性一览

- **顶部极简灵动胶囊**：屏幕顶部居中滑入，零遮挡编辑区与底部任务栏；60fps 呼吸光晕环与顺滑连续进度条，悬停展开「稍后 5 分钟 / 跳过本次 / 暂停 1 小时」，隐藏时停止动画零 CPU 占用。
- **绝不抢占输入焦点**：附加 Win32 `WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST`，提醒弹出与点击胶囊按钮时，打字、编码、聊天全程不丢焦点。
- **Win11 温暖磨砂玻璃美学**：实时桌面局部高斯模糊 + 暖阳浅色 / 柔夜深色双主题（自动跟随 Windows 深浅色切换），内嵌轻量化静态子集 **思源黑体（Noto Sans SC，总计仅 ~275 KB）**，在任何 Windows 10/11 电脑上显示一致。
- **超低后台资源占用**：面板延迟初始化、隐藏即释放磨砂截屏缓存、空闲 5 秒自动执行 Win32 工作集修剪；实测后台静默常驻总工作集仅 **~12 MB**、CPU **0%**。
- **全屏自动免打扰 & 锁屏智能重置**：结合 `SHQueryUserNotificationState` 与前台窗口几何检测，在 PPT 演示、全屏视频或游戏期间自动静默延后，退出全屏缓冲 15 秒后再温柔提醒；锁屏或离开电脑达到远眺时长后自动重置工作周期，解锁回归不误弹。
- **简洁快捷节奏设置**：托盘快捷面板提供提醒间隔预设（`5 / 10 / 20 / 30 / 45 分`）与远眺时长预设（`10 / 20 / 30 / 45 / 60 秒`），一键切换，跨午夜自动清零今日统计。
- **4 款空灵空谷混响提示音**：默认静音防打扰；内置 **玻璃竖琴 / 空谷云钟 / 钢片星光 / 月光泛音** 四款纯 Python 合成的低音量空灵柔音（带柔和空谷混响尾音，后台异步合成与原子缓存），可在面板中一键试听切换。
- **多屏高 DPI 精准适配**：托盘面板始终按托盘所在屏幕 DPI 贴齐右下角停靠，切换屏幕缩放率或收起重开时自动重建清晰层叠窗口，不偏移、不错乱。

## 快速开始

### 环境要求

- Windows 10 / Windows 11
- Python 3.10+（推荐 Python 3.12）

### 安装依赖并运行

```powershell
# 1. 创建独立虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 启动护眼助手（或直接双击 launch.vbs 无黑框静默启动）
.\.venv\Scripts\pythonw.exe main.py
```

常用启动参数：

- `.\.venv\Scripts\pythonw.exe main.py --demo`：启动后立即预览顶部灵动胶囊动效。
- `.\.venv\Scripts\pythonw.exe main.py --silent`：完全静默常驻右下角托盘（开机自启默认使用该模式）。

### 打包为独立 `.exe`

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1
```

构建完成后会在 `dist\远眺护眼助手.exe` 生成单文件可执行程序（约 `48 MB`，已自动内嵌静态子集思源黑体与程序图标，可在未安装 Python 的 Windows 10/11 电脑上直接运行）。

### 运行单元测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 项目结构

```text
eyecare/
  app.py                # 应用生命周期、单实例锁与事件协调
  assets/
    app_icon.ico        # 多分辨率暖色护眼程序图标
    fonts/              # 内嵌静态子集思源黑体 (NotoSansSC-Subset-*.ttf, ~275 KB, SIL OFL-1.1)
  core/
    config.py           # JSON 配置持久化与每日远眺统计
    messages.py         # 分时段暖心提示文案
    scheduler.py        # 确定性状态机、全屏免打扰与锁屏重置逻辑
  native/
    sound.py            # 4 款纯 Python 合成空灵空谷混响提示音
    win32_api.py        # 64位安全 Win32 封装：无焦点抢占、全屏/锁屏检测、主题监听、开机自启
  ui/
    dynamic_pill.py     # 顶部磨砂灵动胶囊
    glass_effect.py     # 高 DPI 桌面局部高斯模糊玻璃引擎
    theme.py            # 暖阳浅色 / 柔夜深色主题与内嵌字体加载
    tray_icon.py        # 动态绘制系统托盘图标与右键菜单
    tray_panel.py       # Win11 风格托盘快捷控制面板
scripts/
  build_exe.ps1         # PyInstaller 独立单文件打包脚本
  subset_font.py        # 思源黑体静态子集生成脚本（新增生僻文案时可重跑）
tests/                  # 单元测试与 UI 回归测试套件
launch.vbs              # 无黑框静默启动脚本
main.py                 # 程序入口
```

## 开源字体声明

本项目内嵌的 [NotoSansSC-Subset-*.ttf](eyecare/assets/fonts/NOTICE.txt)（思源黑体 / Noto Sans SC 静态子集）遵循 **SIL Open Font License 1.1 (OFL-1.1)** 开源协议。
