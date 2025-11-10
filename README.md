# TDF Streamlit 仪表盘分享包

该压缩包包含可运行的 Streamlit 仪表盘和所需数据库文件。

## 目录结构（GitHub 仓库）
- `dashboard/`
  - `app.py` 仪表盘主程序
  - `requirements.txt` 依赖清单
  - `e_points.json` E1–E15 说明文本
- `final report/`
  - `final_report.db` SQLite 数据库
  - `Schema_Group33.sql` 数据库 schema（备用）
  - `Data_Group33.sql` 数据库数据插入（备用）
- `requirements.txt`（位于仓库根，引用 `dashboard/requirements.txt`，便于云端部署识别）
- `.gitignore`（忽略本地虚拟环境与缓存文件）

## 环境要求
- Python 3.10+（建议 3.12）
- 可访问互联网以安装依赖

## 安装与运行
1. 在解压后的目录中创建虚拟环境：
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
2. 安装依赖：
   ```bash
   pip install -r dashboard/requirements.txt
   ```
3. 启动应用：
   ```bash
   streamlit run dashboard/app.py
   ```
   默认地址为 `http://localhost:8501/`；如需要指定端口：
   ```bash
   streamlit run dashboard/app.py --server.port 8502
   ```

### 一键启动脚本（推荐）
- macOS/Linux：
  ```bash
  chmod +x run.sh
  ./run.sh               # 默认端口 8501
  ./run.sh 8502          # 指定端口
  ```
- Windows：
  ```bat
  run.bat                # 默认端口 8501
  run.bat 8502           # 指定端口
  ```

## 常见问题
- 端口占用：更换为未占用端口（示例 8502）。
- 数据库初始化：程序会优先使用 `final_report.db`；若损坏或丢失，会尝试按 `Schema_Group33.sql` 与 `Data_Group33.sql` 初始化。
- macOS 阻止运行：若出现 Gatekeeper 提示，确保在终端中运行上述命令即可。

## 使用说明
- 侧边栏选择 `View` 可在 `Overview` 与 `Evaluation E1–E15` 间切换。
- 数据筛选与自动播放位于左侧，可按需选择。

## 演示脚本文档
- 界面已移除 E1–E15 的文字解释，改用独立脚本文档：`E1-E15_script.md`
- 请在展示时参考该文档逐项说明，页面保留全部交互与图表，便于配合口播讲解。

---

## 部署到 Streamlit Community Cloud（推荐，生成固定 URL）
1. 将 `tdf_dashboard/` 作为一个 GitHub 仓库推送（见下文推送命令）。
2. 打开 https://share.streamlit.io/ 登录（使用 GitHub 账户）。
3. 点击 “New app”，选择刚推送的仓库与分支，入口文件填写：`dashboard/app.py`。
4. 等待构建完成后，会生成一个固定的公共 URL，直接分享即可。

注意事项：
- 云端会自动读取仓库根的 `requirements.txt`；本仓库根已提供引用到 `dashboard/requirements.txt`。
- 如数据库较大或变动频繁，可改为云端启动时下载（例如从公开链接）或放到对象存储（S3/GCS），再在代码里读取。

## 部署到 Render/Railway（可自定义域名）
基本配置示例（以 Render 为例）：
- Build Command：`pip install -r requirements.txt`
- Start Command：`streamlit run dashboard/app.py --server.address 0.0.0.0 --server.port $PORT`
- 连接 GitHub 仓库后，一键部署，平台会提供一个固定 URL。

---

## 推送到 GitHub（命令行示例）
在 `tdf_dashboard/` 目录下执行：
```bash
git init
git add .
git commit -m "Initialize TDF Streamlit dashboard repo"

# 将默认分支设置为 main（如你的 Git 使用 master 可跳过这步）
git branch -M main

# 在 GitHub 上手动创建一个空仓库（例如 rensong/tdf-dashboard），复制仓库地址
git remote add origin https://github.com/<your-username>/tdf-dashboard.git

# 推送到远程仓库
git push -u origin main
```

推送完成后，即可按上面的部署说明在 Streamlit Cloud 或 Render 上选择该仓库进行部署，获取分享 URL。

