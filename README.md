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

## 长抄本分片补入与词位检索

长抄本单段最多两万词，按 `(episode, ordinal)` 登记。登记时先写总词数 `word_count`，之后分片按**起始词位**乱序补入，系统据此计算缺口。

```bash
# 1. 登记总词数
POST /api/transcripts
{"episode":"LX-300","ordinal":1,"speaker":"YAN","start_ms":0,"end_ms":90000,"word_count":1200}

# 2. 任意顺序补入分片（start_word 为原稿一到词位）
POST /api/transcripts/LX-300/1/shards
{"start_word":801,"transcript":"..."}

# 3. 查看覆盖与缺口；收齐前 index / search 返回 409 并列出缺口
GET /api/transcripts/LX-300/1

# 4. 收齐后建索引（幂等）
POST /api/transcripts/LX-300/1/index

# 5. 复用已建索引检索；命中按原稿词位给出，跨分片短语只报一次
POST /api/transcripts/LX-300/1/searches
{"terms":["river","watch"],"distances":[1]}

# 6. 下载证据
GET /api/transcript-searches/{id}/export
```

关键保证：

- **缺口可查**：分片可乱序到达，`coverage.gaps` 按词位区间列出未覆盖的词；收齐且建好索引前 `ready_for_search` 为 false，检索返回 409。
- **冲突整片拒收**：同一 `start_word` 并发补入而字词不同时，以 `(episode, ordinal, start_word)` 唯一约束与行锁串行化，先到者胜；后到者整片 409 拒收，不会写入任何词，也不会与已存数据混拼。
- **重试不增副本**：相同 `start_word` 且逐词相同的分片按校验和识别为重复，`duplicate:true`、写入 0 词，不新增分片回执。
- **不漏报**：`tsvector` 在 16383 词后丢弃词位，因此索引用 512 词、重叠 128 词的分块。每块词位完整保留，重叠保证跨界短语至少在一个块内完整可枚举；GIN 只挑选候选块，命中顺序与距离在 Python 中按原稿词位精确复核，不做整稿通读补漏。
- **同段跨片只报一次 / 相邻两段分开查**：命中以原稿绝对词位去重；每个 `(episode, ordinal)` 独立索引与检索，相邻段不会拼接。

`tsvector` 的词位上限（16383）以及分块参数都以常量写在 `backend/src/domain/longform.py`，并有断言保证重叠足以跨过最长短语跨度（6 词、5 个间距，最大 76 词位）。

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
