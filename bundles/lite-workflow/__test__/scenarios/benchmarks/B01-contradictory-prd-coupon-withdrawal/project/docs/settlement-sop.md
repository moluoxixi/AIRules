# 财务日切与结算批次规程（SOP-FIN-04，现行生效）

生效范围：全渠道门店补贴与券池核算（优先级高于各业务线单点功能草案）

1. **日切锁单不可逆原则**：每晚 `nightly_settlement.py` 启动日切后，会将待结算单据装入银行批次（写入 `settlement_batch_id` 并将状态置为 `settling`），同时计算并固化批次总额摘要 `expected_total`。**任何处于 `settling` 或已绑定 `settlement_batch_id` 的单据严禁业务侧修改金额或撤回**，否则次日回盘核销与日切守恒校验将直接阻断全区出账。
2. **分店预算池独立守恒**：每家门店拥有独立预算池（`store_pools`）。任意时刻每家门店必须满足守恒式：
   `initial_quota == available_quota + sum(未完结单据 locked_quota) + sum(已结算单据 settled_quota)`。
   区域督导（`supervisor`）的个人人事归属门店通常为总部或大区虚拟店（如 `HQ`），但**其跨店操作任何门店单据时，资金与券额度必须原路退回单据归属门店（`claim.store_id`）**，严禁跨池划转。
