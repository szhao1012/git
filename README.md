# 武汉宝车纵剪排刀系统

基于 Python 标准库和 HTML/CSS/JavaScript 的本地纵剪排刀优化工具。系统支持 1–6 种成品规格，按利用宽度从大到小展示前 10 组方案，并提供桌面启动/停止窗口。可输入原卷宽度和卷重，结果会列出各成品规格及边料对应的重量。

## 运行源码

需要安装 Python 3.10 或更高版本，并确保安装了 Tkinter。

```powershell
python server.py
```

启动窗口后点击“启动服务”，本机通过 `http://127.0.0.1:8000` 访问；同一局域网设备通过运行电脑的内网 IP 和端口 8000 访问。关闭服务按钮会停止后台服务并释放端口。

页面的“生产参数”区域输入原卷宽度（mm）、卷重（kg）、规格数量及各成品规格宽度。优化结果按利用宽度由大到小列出前 10 组排刀组合。每条排刀计划下方显示各规格的宽度和对应总重量；边料宽度下方显示边料重量。

重量按宽度比例分配：某规格重量 = 原卷重量 ×（该规格宽度 × 排刀数量）÷ 原卷宽度；边料重量 = 原卷重量 × 边料宽度 ÷ 原卷宽度。因此各成品规格重量与边料重量之和等于原卷重量（显示时四舍五入到 0.01 kg）。

## 计算接口

`POST /api/optimize`，请求 JSON 示例：

```json
{
  "coil_width": 1250,
  "widths": [300, 200]
}
```

接口返回利用宽度最大的前 10 个组合，以及组合数量、边料宽度和利用率。规格宽度必须大于 0，规格数量为 1–6。卷重由页面在收到排刀组合后，按宽度比例计算各成品规格和边料重量。

## 打包 Windows EXE

安装 PyInstaller 后，在项目根目录运行：

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name "武汉宝车纵剪排刀系统" --add-data "index.html;." --add-data "styles.css;." --add-data "app.js;." --add-data "logo.png;." server.py
```

生成的 EXE 位于 `dist/`。图片 Logo 是网页运行所需资源，打包时需要一并加入。
