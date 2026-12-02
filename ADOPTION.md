# 补光采用

工作台按 README 使用既有灯号、校灯、草稿、场次和动作首执。采用只关联一盏灯、一笔补光和一个同场景的新修订。

## 控台请求

`POST /adoptions` 接收以下 JSON 对象，字段均必填。

```json
{"request_id":"adopt-a","lamp":"L1","session":"S","adjustment_id":"A","seen_base":60,"lower":70,"upper":80,"revision":"r2"}
```

`session` 是该灯参与过的场次，修订的场景名取该场次的原启用出处。`revision` 与该场景的普通修订共用名称。`request_id` 沿用控台动作原号的唯一范围。`seen_base`、`lower`、`upper` 沿用底光的整数取值范围，`lower` 不得大于 `upper`。固定口径 `fixed` 的批准值为所见底光加指定补光的增量。现场口径 `onsite` 使用实办时的底光加指定补光的增量。批准区间两端都可采用。

`GET /adoptions?request_id=adopt-a` 查询原号。它可以凭已经发生的结果办结，查询本身不会让灯端再执行。已受理的请求在查询与重投时使用同一批准内容。

`GET /adoptions/policy` 公布本台通用的采用口径，返回 `{"policy":"fixed"}` 或 `{"policy":"onsite"}`。口径随控台服务启动确定（`desk.http` 的 `--adoption-policy`，缺省 `fixed`），运行期对所有采用请求一致。`fixed` 按所见底光核定固定候选值，实办底光变化即拒办；`onsite` 允许灯端采用落在批准闭区间内的实办值。

- HTTP 200 的 `status` 为 `applied`，包含 `request_id`、`policy`、`scene`、`revision`、`adjustment_id` 和 `receipt`。`policy` 为服务公布的 `fixed` 或 `onsite`。`revision` 是新修订，成功时已可经普通预览和启用使用。`receipt` 采用既有动作首执格式，`kind` 为 `adopt`，`parameters.adjustment_id` 指明所采用的补光，首执中的场次、场景和修订仍指原启用出处。
- HTTP 202 的 `status` 为 `pending`，包含 `request_id`，此时没有成功首执。尚待核回的修订通过 `/preview` 或以新场次调用 `/activate` 时沿用未签出修订的 HTTP 404。
- HTTP 409 表示冲突或明确拒办，附 `error`。已受理后明确拒办的原号可查回 `rejected` 及原拒办结果。已存在或被另一单待核占用的修订号发生冲突，待核时普通草稿同名同值也无法登记。
- 未知灯、场次、该灯的原补光号或查询原号返回 HTTP 404。无效字段或受理时无法满足校灯范围的批准区间返回 HTTP 400。

### 拒办与校验代码

- 受理前：`invalid_adoption_interval`（区间非 0 至 100 整数或 `lower` 大于 `upper`）、`invalid_base`（`seen_base` 非 0 至 100 整数）、`invalid_identifier`（标识非法）、`outside_calibrated_range`（批准区间任一端不在受理时校灯闭区间内）。
- 引用类：`unknown_fixture`、`unknown_session`、`lamp_not_in_session`、`unknown_adjustment`、查询原号 `unknown_request` 均为 404。
- 灯端实办明确拒办（409，可复查）：`session_changed`（场次已换）、`adjustment_not_active`（指定补光已撤除）、`adoption_base_changed`（固定口径下实办底光不再等于所见底光）、`adoption_out_of_range`（候选值超出批准闭区间）。
- 原号冲突：`request_conflict`（同号异参，或与控台既有动作原号重名）、修订号冲突：`revision_conflict`（含待核占用）。

## 排练演练

启用 `opening/warmup` 的 `L1` 为60，场次为 `S`。增加 `A=+10`、`B=+40`，按上面的请求申请采用。无其他动作时首执底光与 `opening/r2` 的预览底光均为70，示值100，在用补光只余B。撤B后示值为70。场次 `S` 的交班只增加一条采用动作，原启用出处仍为 `opening/warmup`。

同样的申请在首次送达灯端前若发生手调，底光变为65时，固定口径拒办并释放 `r2`，现场口径采用并签出75。若在首次送达前已撤A、已换场次或底光变为75使候选值达到85，则两种口径均拒办，无采用首执。

首次送达前失答时，查单仍待核，灯端尚无采用动作，`r2` 不可预览、启用或用作普通草稿号。实办为70后失答时，交班已能见到采用动作。在查回实办首执前，`r2` 仍不可用。随后手调至55并重开两端，同参复领仍签出70，当前底光仍为55。异参重投冲突，交班只有一次采用。

## 请求夹具

`python3 -B adoption_fixture.py` 跑一次V1普通灯务对照。它核对手调和撤单间的实际合计及动作、普通草稿的可见性，以及断送、丢答和重开后的普通撤单结果。

`AdoptionRehearsal` 可按原 `Rehearsal` 的用法启动环回服务。`prepare(rig)` 备妥上面的场次与补光，目标修订 `r2` 仍可申请。`lose_lamp_post("before")` 断送下一次经中转的灯端 POST，`lose_lamp_post("after")` 转发该请求并在灯端响应后丢弃回复。两者均可用 `path` 限定命中的请求路径。`restart()` 使用原有两个库重开服务。

根目录 `.pointwise-runtime.json` 沿用 version 1 和 kind `cli`。本工程仅依赖 Python 3.11 标准库，无安装步骤，因此 `setup` 保留为空数组；`verify` 与 `demo` 各为一个参数数组，分别沿用 `check_project.py` 与 `tests.support`，采用用例已纳入 `tests/` 的 unittest 发现范围。核验检查实际业务结果，演示显示真实请求结果。原回归和普通灯务演示的命令见 README。
