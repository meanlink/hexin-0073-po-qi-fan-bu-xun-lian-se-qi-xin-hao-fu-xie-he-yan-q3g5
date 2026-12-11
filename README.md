# 泊旗 · 帆布训练色旗信号覆写核验

西港纪念馆的四名志愿者用模拟旗卡做图案排序教学。纸本课程能记颜色和图章，却常遗漏布面覆盖，以及台前看到次序与教案不同的问题。本 API 结合人工图案表的词袋分类和实际摆位的几何叠盖，保存两次范例和教员见证。旗序和类别均为虚拟课堂内容。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18502/health
curl -fsS http://127.0.0.1:18502/openapi.json
```

网关、后端、PostgreSQL 为 18502、19502、18002，Redis 保存 Worker 心跳。端口、数据库口令、JWT 与 seed 在环境文件配置。backend/domain 是业务，backend/migrations 为关系和约束，重复 seed 不改摆位和见证历史。宿主设置 DATABASE_URL、REDIS_URL、JWT_SECRET、PROJECT_ID，运行 uvicorn main:app 和 python -m core.queue_worker。许可见 LICENSE。

| 账号 | 演示密码 | 职责 |
|---|---|---|
| admin | admin-hexin-demo | 建课程现场、独立见证可见顺序 |
| operator | operator-hexin-demo | 摆卡、更换位置、后台判读 |
| viewer | viewer-hexin-demo | 查课程牌、分类和被退回的摆放 |

用 POST /auth/login 获取 Bearer 凭证。角色在 core/access.py 与迁移 001，旗色、图章和类别见 catalog.py 与迁移 010/020，见证与退位见 evidence.py 与迁移 030，改摆单见 rearrangements.py 与迁移 040。

## 教室剧本

1. 12:30 GET /decks/DECK-C26 查七枚课程卡。GET /teaching-cues 查看三类各四份手写参考。
2. 12:40 POST /scenes/SCENE-F02/arrangements 填 placements，每项有 flag_code、left_cm、right_cm。将三枚卡的区间摆在 0–32、24–52、55–82。
3. 12:45 POST /scenes/SCENE-F02/reading，查 GET /jobs/{id}。虽然预计类别 entry 正确，第一和第二枚遮 8 cm，退回摆位。
4. 12:50 改位为 0–22、25–48、53–75，第二次跑任务通过后进入待见证。
5. 13:00 教员向 POST /scenes/SCENE-F02/witness 提交最新 turn_id 和 read_flags。颠倒或沿用旧版都会拒绝。
6. 13:10 GET /scenes/SCENE-F02 查到退回那版及签收那版，台前按签过的可见次序展示。

## 改摆单

判读退回后，operator 向 POST /scenes/SCENE-F02/rearrangements 申请一张改摆单（可带 turn_id，省略即指现在台上的摆位）。同一退回摆位只出一张单，重复申请返回原单。单上给出**一种**能在课间做成的具体摆法：

* `swap`（停讲两次）：对调台上两面旗，牌还给隔壁课；
* `borrow`（停讲一次）：用同副牌一枚未上台的备用旗换下台上的一面，隔壁少一面可用。

两种代价都可接受时取停讲较少者。该摆法须过原判读门槛：类别等于课程目标、贝叶斯置信度 ≥ 0.75、且无任何遮盖。两种都过不了则 `feasible=false`、`placements=[]`，即无解。GET /scenes/{code}/rearrangements/{id} 看单不改台上摆位与退回记录，GET /scenes/{code} 也会列出本课全部改摆单。

POST /scenes/{code}/rearrangements/{id}/adopt 才把单上摆法落到台上，生成新的 turn。采纳在同一事务里锁课程，两位老师同时提交只登记一次；重复采纳返回同一个 turn。单子只对签发时的那一版生效：课程已另行改摆后再拿旧单来采纳会拒绝，不动台上的旗。从申请改摆到查到单子在本机 24 堂课三旗流程下不超过 250 毫秒。

## 分类

将每枚旗的色、图案、序号以及相邻色对编码成离散词频，DictVectorizer 输入加权平滑参数 0.65 的多项式朴素贝叶斯。置信度要求 0.75。覆盖计算直接用任意两旗的区间相交长度，即使分类匹配也退回遮盖的布局。见证人在独立阅读后提交全顺序。

教案整套复印多份录入时，同页只在训练前计一次：重复页既不带新信息，又会借固定平滑先验改变后验。去重后每种摆法的判读把握和过关结果都与单册一致，配方摘要也不随份数变化。
