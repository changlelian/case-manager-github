# C++ 调用 API

程序按顺序列出项目、版本和用例。输入列表中的数字 ID 后，即可看到用例的测试步骤和预期结果。

## 运行前准备

先按[设置示例运行参数](external-testcase-api.md#设置示例运行参数)配置平台地址、外部 API Key 和用例库，再在同一个终端中运行。

以下编译命令适用于 Windows x64。需要 Visual Studio 2022 的「使用 C++ 的桌面开发」组件、CMake 和 vcpkg。使用 libcurl 发送请求，用 nlohmann/json 解析响应。

把下面两段分别保存到同一个目录，文件名为 `main.cpp` 和 `CMakeLists.txt`。

## 代码示例

~~~cpp
#include <curl/curl.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>

using Json = nlohmann::json;

std::size_t receive(char* data, std::size_t size, std::size_t count, void* buffer) {
    const auto bytes = size * count;
    static_cast<std::string*>(buffer)->append(data, bytes);
    return bytes;
}

int main() {
    try {
        const char* platform = std::getenv("TESTCASE_PLATFORM_URL");
        const char* key = std::getenv("TESTCASE_API_KEY");
        const char* libraryEnv = std::getenv("TESTCASE_LIBRARY");
        if (!platform || !*platform || !key || !*key)
            throw std::runtime_error("请先设置平台地址和 API Key。");
        std::string base = platform;
        while (!base.empty() && base.back() == '/') base.pop_back();
        const std::string library = libraryEnv ? libraryEnv : "case_library";

        std::unique_ptr<CURL, decltype(&curl_easy_cleanup)> curl(curl_easy_init(), curl_easy_cleanup);
        const std::string authorization = std::string("Authorization: Bearer ") + key;
        std::unique_ptr<curl_slist, decltype(&curl_slist_free_all)> headers(
            curl_slist_append(nullptr, authorization.c_str()), curl_slist_free_all);
        if (!curl || !headers) throw std::runtime_error("无法初始化 libcurl。");

        auto get = [&](const std::string& path) -> Json {
            const auto url = base + "/api/external/v1" + path;
            std::string body;
            curl_easy_setopt(curl.get(), CURLOPT_URL, url.c_str());
            curl_easy_setopt(curl.get(), CURLOPT_HTTPHEADER, headers.get());
            curl_easy_setopt(curl.get(), CURLOPT_TIMEOUT, 15L);
            curl_easy_setopt(curl.get(), CURLOPT_WRITEFUNCTION, receive);
            curl_easy_setopt(curl.get(), CURLOPT_WRITEDATA, &body);

            const auto result = curl_easy_perform(curl.get());
            if (result != CURLE_OK) throw std::runtime_error(curl_easy_strerror(result));
            long status = 0;
            curl_easy_getinfo(curl.get(), CURLINFO_RESPONSE_CODE, &status);
            if (status != 200)
                throw std::runtime_error("HTTP " + std::to_string(status) + "：" + body);
            return Json::parse(body).at("data");
        };

        auto choose = [&](const std::string& path, const char* label, const char* field) {
            const auto rows = get(path);
            if (rows.empty()) throw std::runtime_error(std::string("当前范围没有可选择的") + label);
            for (const auto& row : rows)
                std::cout << row.at("id") << ' ' << row.at(field).get<std::string>() << '\n';
            std::cout << "请输入" << label << " ID：" << std::flush;
            long long id = 0;
            if (!(std::cin >> id) || std::none_of(rows.begin(), rows.end(), [&](const auto& row) {
                    return row.at("id") == id;
                }))
                throw std::runtime_error("请输入列表中的 ID。");
            return std::to_string(id);
        };

        const auto project = choose("/projects?page_size=100", "项目", "name");
        const auto versions = "/projects/" + project + "/libraries/" + library + "/versions";
        const auto version = choose(versions + "?page_size=100", "版本", "name");
        const auto cases = versions + "/" + version + "/testcases";
        const auto caseId = choose(cases, "用例", "title");
        const auto detail = get(cases + "/" + caseId);
        std::cout << "标题：" << detail.at("title").get<std::string>()
                  << "\n测试步骤：\n" << detail.at("steps").get<std::string>()
                  << "\n预期结果：\n" << detail.at("expected").get<std::string>() << '\n';
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
~~~

~~~cmake
cmake_minimum_required(VERSION 3.21)
project(TestcaseApi LANGUAGES CXX)
find_package(CURL REQUIRED)
find_package(nlohmann_json CONFIG REQUIRED)
add_executable(testcase_api main.cpp)
target_compile_features(testcase_api PRIVATE cxx_std_17)
target_link_libraries(testcase_api PRIVATE CURL::libcurl nlohmann_json::nlohmann_json)
if(MSVC)
    target_compile_options(testcase_api PRIVATE /utf-8)
endif()
~~~

## 编译和运行

在两个文件的目录中运行以下命令。`VCPKG_ROOT` 应指向包含 `vcpkg.exe` 的安装目录。安装依赖及配置 CMake 的说明见 [Microsoft Learn](https://learn.microsoft.com/en-us/vcpkg/consume/classic-mode)。

~~~powershell
if (-not $env:VCPKG_ROOT) { $env:VCPKG_ROOT = Read-Host '输入 vcpkg 安装目录' }
& "$env:VCPKG_ROOT/vcpkg.exe" install curl nlohmann-json --triplet x64-windows
cmake -S . -B build -G 'Visual Studio 17 2022' -A x64 "-DCMAKE_TOOLCHAIN_FILE=$env:VCPKG_ROOT/scripts/buildsystems/vcpkg.cmake"
cmake --build build --config Release
chcp.com 65001
.\build\Release\testcase_api.exe
~~~
