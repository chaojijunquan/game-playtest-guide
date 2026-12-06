# Poki、iOS、微信清单

缺 soak、缺字段、缺 veto，都记 `untested` 并阻断。不要把空表写成 pass。

## Poki

在通用否决之外核对：

- `external_requests`
- `sdk_event_violation`
- `desktop_16_9_not_filled`
- `adblock_or_incognito_unplayable`
- `iap_or_third_party_ads`
- `reward_ad_ui`
- `splash_brand`
- `no_static_thumbnail`

A6 底线是 4.0。首屏应尽快进入有反馈的操作，而不是停在标题页。平均时长目标按平台终审习惯理解：一般品类约 5 分钟，经营模拟更长。这些市场目标不是加权分本身。

## iOS

额外否决：

- `placeholder_content`
- `remote_resources`
- `privacy_policy_missing`
- `att_tracking`
- `non_iap_unlock`
- `metadata_other_platform`
- `china_storefront_without_license`
- `duplicate_bundle_id`

触控热区最低 44pt，正文对比度最低 4.5:1，最小字号按 12px 记。中文界面若被标成只支持中文且目标不是中文区，`chinese_only_ui` 命中。

## 微信

上架档 `wechat` 与买量前档 `wechat_ua` 分开。两档都不查 `chinese_only_ui`。

除通用项外，按顺序核对第 22～32 条所对应的记录：正常负载报错、相似代码或一眼像、没有设计过的界面或音效、主包超过 4MB 或远程包、内购入口、诱导分享、广告违规、名称违规、类目违规、缺年龄提示或隐私说明、博彩要素。

`evidence.wechat.perf_score` ≥ 80，`main_package_mb` ≤ 4。任一为空都是未测。玩法组小计只在买量前档有单独意义；上架档该检查为不适用，但不因此放行其他未测项。
