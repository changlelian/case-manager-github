# PHP 调用 API

程序按顺序列出项目、版本和用例。输入列表中的数字 ID 后，即可看到用例的测试步骤和预期结果。

## 运行前准备

先按[设置示例运行参数](external-testcase-api.md#设置示例运行参数)配置平台地址、外部 API Key 和用例库，再在同一个终端中运行。

使用 PHP 8 CLI 和 cURL 扩展。运行 `php --ri curl` 确认扩展已启用。将代码保存为 `testcase_api.php`，在终端运行 `php testcase_api.php`。

## 代码示例

~~~php
<?php

try {
    $platform = getenv('TESTCASE_PLATFORM_URL');
    $key = getenv('TESTCASE_API_KEY');
    $library = getenv('TESTCASE_LIBRARY') ?: 'case_library';
    if (!$platform || !$key) {
        throw new RuntimeException('请先设置平台地址和 API Key。');
    }
    $base = rtrim($platform, '/') . '/api/external/v1';

    $get = function (string $path) use ($base, $key): array {
        $curl = curl_init($base . $path);
        curl_setopt_array($curl, [
            CURLOPT_HTTPHEADER => ["Authorization: Bearer $key", 'Accept: application/json'],
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_TIMEOUT => 15,
        ]);
        $body = curl_exec($curl);
        if ($body === false) {
            throw new RuntimeException(curl_error($curl));
        }

        $status = curl_getinfo($curl, CURLINFO_RESPONSE_CODE);
        if ($status !== 200) {
            throw new RuntimeException("HTTP {$status}：{$body}");
        }
        return json_decode($body, true, 512, JSON_THROW_ON_ERROR)['data'];
    };

    $choose = function (string $path, string $label, string $field) use ($get): string {
        $rows = $get($path);
        if (!$rows) {
            throw new RuntimeException("当前范围没有可选择的{$label}。");
        }

        $ids = [];
        foreach ($rows as $row) {
            $ids[] = (string) $row['id'];
            echo "{$row['id']} {$row[$field]}\n";
        }
        echo "请输入{$label} ID：";
        $selected = trim((string) fgets(STDIN));
        if (!in_array($selected, $ids, true)) {
            throw new RuntimeException('请输入列表中的 ID。');
        }
        return $selected;
    };

    $project = $choose('/projects?page_size=100', '项目', 'name');
    $versions = "/projects/$project/libraries/$library/versions";
    $version = $choose("$versions?page_size=100", '版本', 'name');
    $cases = "$versions/$version/testcases";
    $caseId = $choose($cases, '用例', 'title');
    $detail = $get("$cases/$caseId");
    echo "标题：{$detail['title']}\n";
    echo "测试步骤：\n{$detail['steps']}\n";
    echo "预期结果：\n{$detail['expected']}\n";
} catch (Throwable $error) {
    fwrite(STDERR, $error->getMessage() . PHP_EOL);
    exit(1);
}
~~~
