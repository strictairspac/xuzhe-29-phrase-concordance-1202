# 流弦广播·节目口播语句检索

基础设施 / 数据库 · GIN 全文索引与有序词位短语 · 小型纯后端服务

流弦广播 11 人节目制作组从英文录音逐字稿中定位固定口播、授权提示和待重录句。上游交付节目分段抄本及时间码，制作助理登记精确短语或指定词位差，下游剪辑师按命中段落和词位回听。以往的关键词查找会把倒序共现当作命中、把分段两侧拼接成一句，并且无法区分某段的两次独立朗读。

## 模块

1. 节目段落与时间码
2. 口播词位规则
3. GIN 短语检索与校准
4. 剪辑回听交接

## 核心机制

PostgreSQL 在独立的段落向量上执行布尔候选和有序词位短语检索，用 EXPLAIN 记录实际计划选择，并由 Python 按首词偏移枚举同段所有命中位置。

抄本使用已经规范化的 ASCII 英文词，以空格分词，搜索忽略大小写，距离按词位准确计算。最大 240 个段落，每段 180 个词。证据的毫秒时间码对应整段，词位从 1 开始。GIN 计划用于确认短语谓词路径，关闭顺序扫描后的 EXPLAIN 不作为吞吐量或生产时延数据。

## 启动

```bash
cp .env.example .env
docker compose up --build -d --wait
docker compose exec -T backend python -m scripts.seed_demo
```

API 网关 `http://127.0.0.1:18268`。直接后端端口为 `19268`，数据库端口为 `17768`。
查看 `/health`、`/api/profile` 和 `/openapi.json`。各端口默认仅监听本地回环地址。

| 服务 | 职责 |
|---|---|
| gateway | NGINX API 反向代理 |
| backend | Python 3.11、FastAPI、Pydantic、SQLAlchemy |
| worker | SQL 持久队列、业务执行和运行证据 |
| db | PostgreSQL 16 / 输入、任务、证据和审计 |
| redis | Worker 心跳与依赖健康 |

## 演示权限

三个账户共用本地演示密码 `Xuzhe-lab-2026`。关闭 `SEED_DEMO` 后启动时跳过演示种子。
如需接入其他客户端，使用实际配置覆盖示例签名密钥及数据库口令。

| 账户 | 能力 |
|---|---|
| `viewer@demo.local` | 读取输入、任务和下载已完成证据 |
| `operator@demo.local` | 读取并提交输入和执行任务 |
| `admin@demo.local` | 以上权限及读取审计记录 |

## 业务交班剧本

1. 访问 `http://127.0.0.1:18268/health`，确认数据库与 worker 就绪。
2. POST `/api/auth/login` 取得操作员 JWT。随后的鉴权请求使用 `Authorization: Bearer <access_token>`。
3. GET `/api/batches` 获取交班样本 ID，再 GET `/api/batches/{id}` 读取输入和校验和。
4. POST `/api/batches` 保存这次交班快照，请求示例如下。
5. POST `/api/runs` 携带 `{"input_id":"<新批次 ID>"}` 创建后台执行。
6. GET `/api/runs/{id}` 直到状态为 `succeeded`。从 LX-120 录音导入分段时间码。核查 OPENING 在首段有两个同序命中，倒序、隔词和跨段冒用被排除，再将词位交给剪辑师。
7. GET `/api/runs/{id}/export` 下载 JSON。管理员可以从 `/api/audit` 查到创建、排队和完成记录。

```json
{
  "label": "交班验证",
  "data": {
    "segments": [
      {
        "episode": "LX-120",
        "ordinal": 1,
        "speaker": "YAN",
        "start_ms": 12000,
        "end_ms": 15400,
        "transcript": "river watch river watch returns"
      },
      {
        "episode": "LX-120",
        "ordinal": 2,
        "speaker": "YAN",
        "start_ms": 16000,
        "end_ms": 18200,
        "transcript": "River evening watch tonight"
      },
      {
        "episode": "LX-120",
        "ordinal": 3,
        "speaker": "MI",
        "start_ms": 19000,
        "end_ms": 20900,
        "transcript": "watch river"
      },
      {
        "episode": "LX-120",
        "ordinal": 4,
        "speaker": "YAN",
        "start_ms": 21000,
        "end_ms": 22900,
        "transcript": "along the river"
      },
      {
        "episode": "LX-120",
        "ordinal": 5,
        "speaker": "YAN",
        "start_ms": 22900,
        "end_ms": 25200,
        "transcript": "watch the shore"
      },
      {
        "episode": "LX-121",
        "ordinal": 1,
        "speaker": "MI",
        "start_ms": 1000,
        "end_ms": 3200,
        "transcript": "river watch tonight"
      }
    ],
    "cues": [
      {
        "code": "OPENING",
        "terms": [
          "River",
          "Watch"
        ],
        "distances": [
          1
        ],
        "episode": "LX-120"
      },
      {
        "code": "EVENING",
        "terms": [
          "river",
          "watch",
          "tonight"
        ],
        "distances": [
          2,
          1
        ],
        "episode": "LX-120"
      },
      {
        "code": "ALL-SHOWS",
        "terms": [
          "river",
          "watch"
        ],
        "distances": [
          1
        ]
      }
    ]
  }
}
```

## 目录与配置

- `backend/src/domain/` 包含业务规格、输入、样本和机制实现。
- `backend/src/routes/`、`services/`、`repositories/` 对应接口、执行和存取。
- `backend/src/models.py` 定义用户、批次、任务、运行证据与审计表。
- `backend/src/constants.py` 和 OpenAPI 定义角色与运行状态。任务状态依次为 queued、running、succeeded 或 failed。
- `.env.example` 包含回环端口、数据库驱动、Redis 地址、JWT 与 seed 配置。
- 开发时可以用 `docker compose up -d --build backend worker` 单独迭代 Python 服务。BI 或其他下游可读取导出的 JSON。
- 停止并清除本次演示数据使用 `docker compose down -v --remove-orphans`。

## 许可证

本批项目使用 MIT License，见 LICENSE。
