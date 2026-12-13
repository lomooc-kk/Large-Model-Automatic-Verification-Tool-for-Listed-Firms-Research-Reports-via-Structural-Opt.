"""核验 OpenViking 回读记录。此处只判断证据能否被采用。"""

from evidence import original_ok


def accept(log, fact):
    """防止仅标注 provider、回退结果、没有回读的搜索命中被当成采信。"""
    block = fact["eid"].removesuffix("-同比")
    # 与本地导出器的发行人目录一致，不能用其他公司的回读记录代替。
    expected_uri = f"viking://resources/research-reports/{fact['ticker']}/document.md"
    if not isinstance(log, dict) or any(
        not isinstance(log.get(k), list) for k in ("returned", "verified", "reads")
    ):
        return False
    return (
        log.get("provider") == "openviking"
        and log.get("used") is True
        and log.get("status") in ("ok", "partial")
        and log.get("ticker") == fact["ticker"]
        and log.get("period") == fact["period"]
        and block in log["returned"]
        and fact["eid"] in log["verified"]
        and any(
            isinstance(r, dict)
            and r.get("provider") == "openviking"
            and r.get("status") == "ok"
            and r.get("used") is True
            and r.get("block") == block
            and r.get("uri") == expected_uri
            for r in log["reads"]
        )
        and original_ok(fact)
    )
