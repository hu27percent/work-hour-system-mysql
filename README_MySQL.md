# 工时管理系统 V3.0 (MySQL 托管版)

本分支/版本是将原本基于 Supabase (PostgreSQL) 的工时管理系统迁移至**新网云虚拟主机 MySQL 数据库**的独立版本。

---

## 💻 本地运行与配置指南

### 1. 安装项目依赖
在项目根目录下打开终端，执行以下命令安装运行所需的 Python 库：
```bash
pip install -r requirements.txt
```

### 2. 配置本地凭据
本地开发和运行时，Streamlit 会自动读取根目录下的 `.streamlit/secrets.toml` 文件。
请确保该文件存在并包含以下连接新网 MySQL 的正确配置：
```toml
[mysql]
host = "my3909246.xincache1.cn"
port = 3306
user = "my3909246"
password = "e5M5q2u3"
database = "my3909246"
```
*(注意：请勿将 `secrets.toml` 提交到公开的 Git 仓库中。)*

### 3. 本地启动应用
在终端运行以下命令：
```bash
streamlit run app.py
```
启动后，浏览器会自动打开 `http://localhost:8501`。

---

## 🗄️ 数据库说明
该系统使用新网 MySQL 5.0+ 进行数据托管：
*   **数据库名**：`my3909246`
*   **表结构设计**：
    *   `users`：系统用户表，保存登录账户（`username`）、明文密码（`password`）、姓名与角色等。
    *   `projects`：项目立项表，包含项目名称、工番、客户、以及分项预算工时。
    *   `work_logs`：工时填报日志表，记录每个用户每日填报的具体项目、时长及详细内容。
    *   `config_options`：系统下拉菜单选项表，支持配置工作内容、设备名称、系统名称等菜单数据。

---

## 🚀 Streamlit Cloud 云端部署步骤

如果您需要将该系统部署至公网，供多人在线登录使用：

1.  **在 GitHub 上创建一个新的 Git 仓库**（例如命名为 `work-hour-system-mysql`）。
2.  **将本地修改后的项目推送（Push）至该新仓库**。
3.  **在 Streamlit Cloud 关联并部署**：
    *   登录 [Streamlit Share 控制台](https://share.streamlit.io/)，点击 **New app**。
    *   选择您刚刚新建的 GitHub 仓库，主分支选择 `master` 或 `main`，主程序入口选择 `app.py`。
4.  **配置云端 Secrets 变量**：
    *   在 Streamlit 部署面板右侧，点击 **Settings -> Secrets**。
    *   在文本框内填入上述的 `[mysql]` 数据库连接配置信息。
    *   保存后重启（Reboot）App，系统即可自动连接至新网 MySQL 并上线！
