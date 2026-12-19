# CodeTrace 复盘报告 · luogu/P1216

- 题目：P1216 [IOI 1994] 数字三角形 Number Triangles
- 平台：luogu
- 提交 ID：luogu:9f3a1c2e7b40
- verdict：RE（原始：Runtime Error）
- 提交时间：2026-11-23T21:14:33+08:00
- 语言：C++14
- 标签：动态规划, 线性 DP, 数组
- Git commit：`a1b2c3d`
- 报告生成：2026-11-23T21:52:18+08:00

## 结论摘要

当前 verdict 为 RE，共 2 次尝试；已生成并预验证 diff 补丁（来源：history）；自备样例全部通过，但未覆盖完整测试数据。

## 尝试链与标签压力

#1 WA → #2 RE

- #1 WA · 2026-11-23 20:41:07
- #2 RE · 2026-11-23 21:14:33 ← 当前

| 标签 | 提交数 | AC | 失败率 |
| --- | ---: | ---: | ---: |
| 动态规划 | 12 | 5 | 58% |
| 线性 DP | 8 | 3 | 62% |
| 数组 | 6 | 2 | 67% |

## 嫌疑区间

| 行区间 | 类型 | 置信度 | 提示 |
| --- | --- | ---: | --- |
| L16-L18 | index | 0.60 | 检查数组下标是否越界 |

运行时 stderr 末 20 行：

```text
==20431==ERROR: AddressSanitizer: heap-buffer-overflow on address 0x60300000eff4
READ of size 4 at 0x60300000eff4 thread T0
    #0 0x000000401456 in main /tmp/codetrace/sandbox/main.cpp:17
    #1 0x7f2c1a2b4082 in __libc_start_main (/lib/x86_64-linux-gnu/libc.so.6+0x24082)
SUMMARY: AddressSanitizer: heap-buffer-overflow /tmp/codetrace/sandbox/main.cpp:17 in main
```

## 候选补丁

来源：history · 模型：- · 格式：diff

```diff
--- a/luogu/P1216/2026-11-23_20_41_07_4e2b90.cpp
+++ b/luogu/P1216/2026-11-23_21_36_02_1b7d5e.cpp
@@ -15,7 +15,9 @@
     for (int i = 1; i < n; ++i) {
         for (int j = 0; j <= i; ++j) {
-            a[i][j] += max(a[i - 1][j], a[i - 1][j - 1]);
+            int left = (j > 0 ? a[i - 1][j - 1] : 0);
+            int up = (i - 1 >= 0 ? a[i - 1][j] : 0);
+            a[i][j] += max(left, up);
         }
     }
```

## 沙箱对照

- runner：local（弱隔离：临时目录 + 清空环境变量 + 超时强杀）
- 样例：0/3 → 3/3
- verdict：RE → AC
- 说明：样例全部通过；未覆盖洛谷完整测试数据，仍需人工确认边界

## 原始代码

```cpp
#include <bits/stdc++.h>
using namespace std;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int n;
    cin >> n;
    vector<vector<int>> a(n + 1, vector<int>(n + 1, 0));
    for (int i = 0; i < n; ++i) {
        for (int j = 0; j <= i; ++j) {
            cin >> a[i][j];
        }
    }
    for (int i = 1; i < n; ++i) {
        for (int j = 0; j <= i; ++j) {
            a[i][j] += max(a[i - 1][j], a[i - 1][j - 1]);
        }
    }
    int ans = 0;
    for (int j = 0; j < n; ++j) ans = max(ans, a[n - 1][j]);
    cout << ans << '\n';
    return 0;
}
```

## 下一步建议

- 逐块审查 diff，确认后应用为本地 fix commit
