# 面向先知社区的ai问答机器人

## Xianzhishequ Crawler

A robust crawler for xz.aliyun.com, designed to bypass WAF and Captchas.

### Architecture

- **Client (Go)**: Main crawler logic. Uses standard HTTP requests for speed.
  - Handles WAF (acw_sc__v2) using `goja` (JS execution).
  - Manages SQLite database and file storage.
  - Converts HTML to Markdown.
  - Delegates complex Captchas (Slider) to the Python service via gRPC.
- **Server (Python)**: Captcha solver service.
  - Uses `camoufox` (stealth browser) to solve slider captchas.
  - Returns valid cookies/content to the Go client.
- **Communication**: gRPC (Protocol Buffers).

### Prerequisites

1.  **Go** (1.21+)
2.  **uv** (Python package manager)
    - Install: `curl -LsSf https://astral.sh/uv/install.sh | sh`
3.  **Protobuf Compiler (`protoc`)**:
    - Linux (Debian/Ubuntu): `sudo apt install protobuf-compiler`
    - MacOS: `brew install protobuf`
    - Windows: Download from GitHub releases and add to PATH.

### Setup

1.  Install dependencies and tools:
    ```bash
    make setup
    ```
    This will use `uv sync` to install Python dependencies and `go mod tidy` for Go.

2.  Generate gRPC code:
    ```bash
    make proto-py
    make proto-go
    ```

### Running

1.  Start the Python Captcha Solver Server:
    ```bash
    make run-server
    ```

2.  Start the Go Crawler Client (in a new terminal):
    ```bash
    make run-client
    ```

### Project Structure

- `client/`: Go source code.
- `server/`: Python source code.
- `proto/`: Protocol Buffer definitions.
- `articles/`: Downloaded articles and images.
- `crawler.db`: SQLite database.

## Agent

Agent部分位于agent文件夹中。

### 项目结构

- `agent/config`: 配置文件夹，包含agent的配置文件。
- `agent/embedings`: 词嵌入部分代码
- `agent/llm_client_wrapper`: LLM客户端包装器代码
- `agent/qdrant`: qdrant向量数据库，包含已经处理好后的向量数据，需要将此文件夹挂载到qdrant容器中
- `agent/qdrant_client_wrapper`: qdrant客户端包装器代码
- `agent/rag`: RAG相关代码
- `agent/main.py`: 使用fastapi搭建的API服务，提供接口供外部调用

### 运行

1.  安装依赖：
```bash
pip install -r requirements.txt
```
2. 使用dockerdesktop运行qdrant容器，并将`agent/qdrant`文件夹挂载到容器中
3. 安装ollama，并安装相应的模型
4.运行API服务：
```bash
uvicorn agent.main:app --host 0.0.0.0 --port 9000 
```
5.运行openwebui容器，并在容器中配置好相应端口
