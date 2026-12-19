"""Offline demo data following the exact same archive path as real submissions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .models import Submission, parse_datetime

_BASE = datetime(2025, 1, 10, 9, 0, tzinfo=timezone.utc)

_CPP_WA = """#include <bits/stdc++.h>
using namespace std;
int main() {
    int t; cin >> t;
    while (t--) {
        int n, k; cin >> n >> k;
        vector<int> a(n);
        for (int i = 0; i < n; i++) cin >> a[i];
        sort(a.begin(), a.end());
        int ans = a[n - 1];
        for (int i = 1; i < n; i++) ans += min(a[i], k);
        cout << ans << endl;
    }
    return 0;
}
"""

_CPP_AC = """#include <bits/stdc++.h>
using namespace std;
int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int t; cin >> t;
    while (t--) {
        int n, k; cin >> n >> k;
        vector<long long> a(n);
        for (int i = 0; i < n; i++) cin >> a[i];
        sort(a.begin(), a.end());
        long long ans = a[n - 1];
        for (int i = n - 2; i >= 0 && k > 0; i--) {
            ans += a[i];
            k--;
        }
        cout << ans << '\\n';
    }
    return 0;
}
"""

_CPP_TLE = """#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; cin >> n;
    vector<int> a(n);
    for (int i = 0; i < n; i++) cin >> a[i];
    for (int i = 0; i < n; i++)
        for (int j = i + 1; j < n; j++)
            for (int k = j + 1; k < n; k++)
                if (a[i] + a[j] + a[k] == 0) { cout << "YES\\n"; return 0; }
    cout << "NO\\n";
}
"""

_PY_WA = """n = int(input())
a = list(map(int, input().split()))
print(sum(a) // len(a))
"""

_PY_AC = """import sys
data = list(map(int, sys.stdin.buffer.read().split()))
n = data[0]
a = data[1:1 + n]
print(sum(a) // n)
"""

_CPP_RE = """#include <bits/stdc++.h>
using namespace std;
int main() {
    vector<int> a;
    int x;
    while (cin >> x) a.push_back(x);
    cout << a[a.size()] << endl;
}
"""


def _make(
    offset: int,
    sid: str,
    problem_id: str,
    name: str,
    verdict: str,
    code: str,
    language: str = "GNU C++17",
    tags: list[str] | None = None,
    duration: int = 300,
) -> dict[str, Any]:
    return {
        "id": f"cf:{sid}",
        "platform": "codeforces",
        "problem_id": problem_id,
        "problem_name": name,
        "language": language,
        "source_code": code,
        "verdict": verdict,
        "submitted_at": (_BASE + timedelta(minutes=offset * 37)).isoformat(),
        "tags": tags or ["greedy", "sorting"],
        "raw_verdict": {"AC": "OK", "WA": "WRONG_ANSWER", "TLE": "TIME_LIMIT_EXCEEDED", "RE": "RUNTIME_ERROR", "CE": "COMPILATION_ERROR"}.get(verdict, verdict),
        "duration_ms": duration,
        "raw": {"native_id": sid, "source": "demo", "source_available": True},
    }


DEMO_SUBMISSIONS: list[dict[str, Any]] = [
    _make(0, "300001", "1920B", "Summation Game", "WA", _CPP_WA, tags=["greedy", "sorting", "math"]),
    _make(1, "300002", "1920B", "Summation Game", "WA", _CPP_WA.replace("min(a[i], k)", "max(a[i], k)"), tags=["greedy", "sorting", "math"]),
    _make(2, "300003", "1920B", "Summation Game", "TLE", _CPP_TLE, tags=["greedy", "sorting", "math"], duration=2000),
    _make(3, "300004", "1920B", "Summation Game", "AC", _CPP_AC, tags=["greedy", "sorting", "math"]),
    _make(4, "300005", "4A", "Watermelon", "WA", _PY_WA, "Python 3", tags=["math", "brute force"]),
    _make(5, "300006", "4A", "Watermelon", "AC", _PY_AC, "Python 3", tags=["math", "brute force"]),
    _make(6, "300007", "1A", "Theatre Square", "CE", _CPP_WA.replace("vector<int>", "vector<"), tags=["math"], duration=100),
    _make(7, "300008", "1A", "Theatre Square", "AC", _CPP_AC, tags=["math"]),
    _make(8, "300009", "1244A", "Yet Another Crosses Problem", "RE", _CPP_RE, tags=["implementation", "strings"]),
    _make(9, "300010", "1244A", "Yet Another Crosses Problem", "WA", _CPP_RE.replace("a[a.size()]", "a[0]"), tags=["implementation", "strings"]),
    _make(10, "300011", "1030A", "In Search of an Easy Problem", "AC", _PY_AC, "Python 3", tags=["strings", "implementation"]),
    _make(11, "300012", "1228A", "Almost Equal", "WA", _CPP_WA, tags=["math", "greedy"]),
    _make(12, "300013", "1228A", "Almost Equal", "WA", _CPP_TLE, tags=["math", "greedy"], duration=1800),
    _make(13, "300014", "2000A", "Add Plus Minus Sign", "AC", _CPP_AC, tags=["greedy", "strings"]),
    _make(14, "300015", "2000B", "Serega and Fun", "TLE", _CPP_TLE, tags=["data structures", "segment tree"], duration=2500),
]

DEMO_SAMPLES = {
    "1920B": {
        "samples": [
            {
                "input": "3\n4 2\n1 2 3 4\n3 1\n1 2 3\n2 1\n10 20\n",
                "output": "9\n5\n30\n",
            }
        ]
    },
    "4A": {"samples": [{"input": "4\n1 2 3 4\n", "output": "2\n"}]},
}


def demo_submissions() -> list[Submission]:
    return [Submission(**item) for item in DEMO_SUBMISSIONS]


def demo_testdata(cfg) -> None:
    from .sandbox.service import SandboxService

    service = SandboxService(cfg)
    for problem_id, payload in DEMO_SAMPLES.items():
        try:
            service.save_samples("codeforces", problem_id, payload)
        except ValueError:
            pass


__all__ = ["DEMO_SUBMISSIONS", "demo_submissions", "demo_testdata"]
