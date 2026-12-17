# C# 调用 API

程序按顺序列出项目、版本和用例。输入列表中的数字 ID 后，即可看到用例的测试步骤和预期结果。

## 运行前准备

先按[设置示例运行参数](external-testcase-api.md#设置示例运行参数)配置平台地址、外部 API Key 和用例库，再在同一个终端中运行。

使用 .NET 8 或更高版本 SDK。运行 `dotnet new console -o TestcaseApi`，把 `TestcaseApi/Program.cs` 的内容替换为下方代码，再运行 `dotnet run --project TestcaseApi`。

## 代码示例

~~~csharp
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;

Console.OutputEncoding = Encoding.UTF8;
using var handler = new HttpClientHandler { AllowAutoRedirect = false };
using var client = new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(15) };

try
{
    var platform = Environment.GetEnvironmentVariable("TESTCASE_PLATFORM_URL")
        ?? throw new InvalidOperationException("请先设置平台地址。");
    var key = Environment.GetEnvironmentVariable("TESTCASE_API_KEY")
        ?? throw new InvalidOperationException("请先设置 API Key。");
    var library = Environment.GetEnvironmentVariable("TESTCASE_LIBRARY") ?? "case_library";
    client.BaseAddress = new Uri(platform.TrimEnd('/') + "/api/external/v1/");
    client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", key);
    client.DefaultRequestHeaders.Accept.ParseAdd("application/json");

    async Task<JsonElement> Get(string path)
    {
        using var response = await client.GetAsync(path);
        var body = await response.Content.ReadAsStringAsync();
        if (!response.IsSuccessStatusCode)
            throw new HttpRequestException($"HTTP {(int)response.StatusCode}：{body}");

        using var json = JsonDocument.Parse(body);
        return json.RootElement.GetProperty("data").Clone();
    }

    async Task<long> Choose(string path, string label, string field)
    {
        var rows = await Get(path);
        if (rows.GetArrayLength() == 0)
            throw new InvalidOperationException($"当前范围没有可选择的{label}。");

        var ids = new HashSet<long>();
        foreach (var row in rows.EnumerateArray())
        {
            var id = row.GetProperty("id").GetInt64();
            ids.Add(id);
            Console.WriteLine($"{id} {row.GetProperty(field).GetString()}");
        }

        Console.Write($"请输入{label} ID：");
        if (!long.TryParse(Console.ReadLine(), out var selected) || !ids.Contains(selected))
            throw new InvalidOperationException("请输入列表中的 ID。");
        return selected;
    }

    var project = await Choose("projects?page_size=100", "项目", "name");
    var versions = $"projects/{project}/libraries/{library}/versions";
    var version = await Choose(versions + "?page_size=100", "版本", "name");
    var cases = $"{versions}/{version}/testcases";
    var caseId = await Choose(cases, "用例", "title");
    var detail = await Get($"{cases}/{caseId}");
    Console.WriteLine($"标题：{detail.GetProperty("title").GetString()}");
    Console.WriteLine($"测试步骤：\n{detail.GetProperty("steps").GetString()}");
    Console.WriteLine($"预期结果：\n{detail.GetProperty("expected").GetString()}");
    return 0;
}
catch (Exception error)
{
    Console.Error.WriteLine(error.Message);
    return 1;
}
~~~
