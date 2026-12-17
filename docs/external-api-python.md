# Python 调用 API

程序按顺序列出项目、版本和用例。输入列表中的数字 ID 后，即可看到用例的测试步骤和预期结果。

## 运行前准备

先按[设置示例运行参数](external-testcase-api.md#设置示例运行参数)配置平台地址、外部 API Key 和用例库，再在同一个终端中运行。

使用 Python 3 标准库。保存为 `testcase_api.py`，在终端运行 `python testcase_api.py`。

## 代码示例

~~~python
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def main():
    platform = os.environ["TESTCASE_PLATFORM_URL"].rstrip("/")
    key = os.environ["TESTCASE_API_KEY"]
    library = os.getenv("TESTCASE_LIBRARY", "case_library")

    def get(path):
        request = Request(platform + "/api/external/v1" + path)
        request.add_unredirected_header("Authorization", f"Bearer {key}")
        request.add_header("Accept", "application/json")
        with urlopen(request, timeout=15) as response:
            return json.load(response)["data"]

    def choose(path, label, field):
        rows = get(path)
        if not rows:
            raise ValueError(f"当前范围没有可选择的{label}。")
        for row in rows:
            print(row["id"], row[field])
        selected = int(input(f"请输入{label} ID："))
        if not any(row["id"] == selected for row in rows):
            raise ValueError("请输入列表中的 ID。")
        return selected

    project = choose("/projects?page_size=100", "项目", "name")
    versions = f"/projects/{project}/libraries/{library}/versions"
    version = choose(versions + "?page_size=100", "版本", "name")
    cases = f"{versions}/{version}/testcases"
    case_id = choose(cases, "用例", "title")
    detail = get(f"{cases}/{case_id}")
    print("标题：", detail["title"])
    print("测试步骤：\n" + detail["steps"])
    print("预期结果：\n" + detail["expected"])


if __name__ == "__main__":
    try:
        main()
    except HTTPError as error:
        raise SystemExit(f"HTTP {error.code}：{error.read().decode('utf-8', errors='replace')}")
    except URLError as error:
        raise SystemExit(f"连接失败：{error.reason}")
    except KeyError as error:
        raise SystemExit(f"缺少环境变量或响应字段：{error}")
    except ValueError as error:
        raise SystemExit(str(error))
~~~
