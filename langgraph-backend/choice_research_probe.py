"""Read-only Choice information-sector discovery; no broker-report claim by name alone."""
from datetime import datetime, timedelta, timezone

from EmQuantAPI import c


def main():
    login = c.start("", lambda message: 1)
    if login.ErrorCode:
        print(f"Choice 登录失败：{login.ErrorCode}")
        return 1
    try:
        data = c.cfnquery("")
        print(f"资讯板块目录：错误码 {data.ErrorCode}")
        if data.ErrorCode:
            return 1
        candidates = [row for row in data.Data.values() if isinstance(row, (tuple, list)) and any(word in str(row) for word in ("研报", "研究报告", "券商"))]
        print(f"明确包含研报或券商名称的板块：{len(candidates)}")
        for row in candidates[:20]:
            print(row)
        # Institution research is a related sector; it is not proven to be a broker-report feed.
        if "C000019002" in data.Data:
            today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d")
            result = c.cfn("C000019002", "sectornews", 2, f"endtime={today},count=5")
            print(f"‘机构研究’资讯板块读取：错误码 {result.ErrorCode}，{result.ErrorMsg}")
            if not result.ErrorCode:
                print(f"返回条目：{sum(len(rows) for rows in result.Data.values())}")
            return 1 if result.ErrorCode else 0
        return 0
    finally:
        c.stop()


if __name__ == "__main__":
    raise SystemExit(main())
