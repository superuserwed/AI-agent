"""Check an already-activated Choice SDK session, without saving credentials."""
from EmQuantAPI import c


def main():
    result = c.start("", lambda message: 1)
    if result.ErrorCode:
        print(f"Choice API 登录失败；错误码：{result.ErrorCode}")
        if result.ErrorCode == 10001014:
            print("接口提示：需要先使用官方 LoginActivator 完成激活。")
        return 1
    try:
        data = c.css("600519.SH", "open,close", "TradeDate=20261210,Ispandas=0")
        if data.ErrorCode:
            print(f"Choice API 已登录，但数据请求失败；错误码：{data.ErrorCode}")
            return 1
        print("Choice API 登录并查询成功；返回数据：", data.Data)
        return 0
    finally:
        c.stop()


if __name__ == "__main__":
    raise SystemExit(main())
