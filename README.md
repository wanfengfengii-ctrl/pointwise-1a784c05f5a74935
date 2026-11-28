# 榆桥社区广播剧排演服务

《晚班电车》的录音员从左右输入取得试声和逐拍整数采样。演员甲、乙在排演中换位，场记在散场保存节目声与录拍索引。演员可在录音端离线时向接收端领取个人返听，晚到的交件仍归原拍。

## 运行

需要 Python 3.11 标准库。由项目根目录运行完整回归与确定性演示。

```sh
python3 -B check_project.py
python3 -B demo.py
```

指定拍留白另见 `BLANK_BEAT.md`。完整核验与演示在保留原回归之外还覆盖留白两种先后、失答续办和共同出处。

```sh
python3 -B verify_all.py
python3 -B demo_all.py
```

日常使用时分别启动两个本机服务。数据库路径的父目录应已存在。服务监听 `127.0.0.1`，通过 `READY` 行报告实际端口。端口 `0` 表示自动分配。重复启动会保留库内用户数据、正式编号和接收记录。样例仅由演示显式录入独立临时库。

```sh
python3 -B -m studio.session.http_service recording --db production.sqlite --port 8765
python3 -B -m studio.session.http_service listening --db listening.sqlite --port 8766
```

## 一次排演

1. 录音员将左右试声 `8,8` 登记为本次校样素材。
2. 核对预听为 `10` 后冻结校样，保存冻结号。
3. 用该号开场，初始左通道归甲，右通道归乙。
4. 第 1 拍录入 `8,8`，保存节目声 `10` 与录拍出处。
5. 换为左乙右甲，第 2 拍录入 `8,5`，保存节目声 `10` 及新的当拍出处。
6. 转交两拍正式绑定、节目摘要、第 1 拍右路及第 2 拍两路，第 1 拍左路留待补送。
7. 录音端离线后，甲领取 `[8,8]`。乙待件。重开接收端，重投第 2 拍左路后乙仍待件。补到第 1 拍左路后乙领取 `[8,5]`。
8. 场记使用原排演号关场，得到节目 `[10,10]`、两条实录索引和归档号。
9. 重开后按归档号和签件号复领固定结果，核对与实际录拍的出处一致。

## 计算与错误

采样是有符号整数，按 `left` 和 `right` 提交。空值、布尔、浮点、字符串和缺少一路均返回 `400`。两路先求和，随后把总和夹到 `[-10,10]`，例如 `14 + (-8)` 得 `6`，`-8 + (-8)` 得 `-10`。返听先排除录拍时属于本人席位的全部通道。正式绑定证明无需保留输入时，返听为 `0`。拍号为正整数，拍窗包含 `first` 和 `last` 两端。归档按数字拍序只列实录，返听窗口中缺证据的拍位保持待件。

JSON 请求正文采用 UTF-8，单次最多 64 KiB。成功返回 `200`，返听待件返回 `202`，响应含 `first_missing` 且无签件号。无效输入返回 `400`，未知资源返回 `404`，状态或材料冲突返回 `409`，持久化失败返回 `500`。错误体为 `{"error":"错误代码"}`。

## 录音端接口

| 请求 | JSON 输入与结果 |
| --- | --- |
| `POST /proofs/drafts` | `label`、`samples`，返回待冻结 `draft_id` 和 `preview`。 |
| `POST /proofs/freeze` | `draft_id`，返回 `proof_id`、原素材与预听。重投同一草稿复领同版。 |
| `POST /proofs` | `label`、`samples`，原子完成登记与冻结。 |
| `GET /proofs/{proof_id}` | 读取固定校样，同标识的新试声另建版本。 |
| `POST /sessions` | `proof_id`、`binding`，返回 `session_id` 与初始绑定。两个固定席位写作 `甲`、`乙`，开场时各占一路。 |
| `GET /sessions/{session_id}` | 读取冻结校样引用、初始绑定和封录状态。 |
| `POST /routes` | `session_id`、`binding`，其中 `binding` 是左右标签到本场席位的映射。返回 `effective_beat`。换位可把两路交给同一席，未落拍的同一生效边界可重设。 |
| `POST /takes` | `session_id`、`beat`、`samples`，返回 `program`、原采样及 `origin`。开放期间同参重投读原拍，异参重投及封录后的录拍均冲突。 |
| `POST /blank-beats/prepare` | `session_id`、`beat`、`proposal_id`。为尚未实录的指定拍申请留白资格；接收台持久备妥返回 `200` 与 `ready`，无法确认备妥返回 `202` 与 `pending`。 |
| `GET /sessions/{session_id}/takes/{beat}/delivery` | 提取已提交原拍的独立交件，封录后仍可提取。正式留白拍的实录交件查询为 `404`。 |
| `POST /closeouts` | `session_id`，返回 `archive_id`、`program`、`beats` 和 `origins`。封录与归档同事务，重投复领同一快照。指定拍未核实终局时返回 `202` 与 `pending`。 |
| `GET /archives/{archive_id}` | 按原号取回冻结节目及逐拍索引。 |

`samples` 使用 `{"left":8,"right":5}` 形式。`origin` 携带 `session_id`、`beat`、`take_id`、`proof_id` 和当拍 `binding`。正式留白的出处改为 `kind: "blank"`、`session_id`、`beat`、`proof_id`、`proposal_id` 与 `blank_receipt_id`。

## 接收端接口

| 请求 | JSON 输入与结果 |
| --- | --- |
| `POST /deliveries` | 提交录音端返回的单件对象，返回稳定 `delivery_id`。交件共有版本 `version: 1`、`session_id`、`beat`、`take_id` 与 `kind`。正式 `binding` 件带 `proof_id` 和绑定，`channel` 件带 `channel` 和原始 `sample`，`program` 件带节目值 `program`。 |
| `POST /listen` | `session_id`、`seat`、`first`、`last`。已签返回 `receipt_id`、有序 `samples` 和 `origins`，同窗重领读取原件。正式留白以 `0` 进入返听。 |
| `GET /receipts/{receipt_id}` | 仅凭接收库按原号复领签件。 |
| `POST /blank-beats/prepare` | 录音台转来的留白申请，凭本库持久备妥，返回与录音台一致的 `ready`。 |
| `POST /blank-beats/confirm` | `proposal_id`、`request_id`。备妥且仍具留白资格时离线签出，返回 `blank` 与完整 `origin`；已签后按原请求号同参复领，异参或争领返回 `409`。 |
| `POST /blank-beats/reserve-take` | 录音台补录前裁决指定拍：无申请时 `unmanaged`，可补录时占用并返回 `take_id`，已留白返回 `409`，异参返回 `409`。 |
| `GET /blank-beats/{proposal_id}` | 读取指定拍申请的当前裁决。 |
| `GET /blank-beats/session/{session_id}` | 读取该场指定拍是否已终局核实。 |

接收端按正式绑定确立原拍与排演拍位的关系。通道先到时可以暂存，身份吻合且正式绑定到达后才计入证据。接收端可以确认一个席位的整窗时立即签发。本席无所需材料的拍位会待件，合法格式的排演号尚未收到证据时也可提交窗口。格式正确的绑定件和通道件由本机录音员从已提交实录提取和转交。

```sh
python3 -B -m studio.session.http_service relay --recording-port 8765 --listening-port 8766 --session-id SESSION_ID --beat 1
```

`relay` 可重复加 `--part program`、`--part binding`、`--part left` 或 `--part right` 来选择本次送件。省略时转交整拍。接收端以收件号处理重投，允许按原件补送。
