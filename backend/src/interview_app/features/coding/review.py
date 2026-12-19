"""Candidate-facing assessment. Hidden case data never enters a review prompt."""

from __future__ import annotations

import ast
import hashlib
import re
from typing import Any, Literal

_HIDDEN_HELP_BY_LANG = {
    "vi": (
        "Test ẩn là các bộ dữ liệu riêng dùng để kiểm tra lời giải trên nhiều tình huống. "
        "Bạn có thể chạy thử với ví dụ công khai hoặc tự thêm trường hợp biên."
    ),
    "en": (
        "Hidden tests are private test cases used to verify your solution across edge scenarios. "
        "You can dry-run with public examples or add your own custom edge cases."
    ),
}


def _normalize_language(language: str | None) -> Literal["vi", "en"]:
    return "en" if language == "en" else "vi"


def hidden_help(language: str = "vi") -> str:
    return _HIDDEN_HELP_BY_LANG[_normalize_language(language)]


HIDDEN_HELP = hidden_help("vi")

CATEGORY_LABELS: dict[str, str] = {
    "complexity": "Độ phức tạp & Tối ưu",
    "memory_tradeoff": "Đánh đổi Bộ nhớ & Thời gian",
    "edge_case": "Trường hợp biên & Tính đúng đắn",
    "invariant": "Bất biến & Điều kiện dừng",
    "recursion": "Đệ quy & Ngăn xếp gọi hàm",
    "scale_followup": "Mở rộng ràng buộc bài toán",
    "correctness": "Tính đúng đắn thuật toán",
    "syntax": "Cú pháp Python",
}

CATEGORY_LABELS_EN: dict[str, str] = {
    "complexity": "Complexity & Optimization",
    "memory_tradeoff": "Time vs. Space Trade-off",
    "edge_case": "Edge Cases & Correctness",
    "invariant": "Loop Invariant & Termination",
    "recursion": "Recursion & Call Stack",
    "scale_followup": "Constraint Scaling",
    "correctness": "Algorithmic Correctness",
    "syntax": "Python Syntax",
}


def category_label(category: str, language: str = "vi") -> str:
    if _normalize_language(language) == "en":
        return CATEGORY_LABELS_EN.get(category, "Solution Analysis")
    return CATEGORY_LABELS.get(category, "Phân tích lời giải")

_DATA_STRUCTURE_NAMES = frozenset({
    "dict", "set", "defaultdict", "Counter", "deque", "OrderedDict", "heapq",
})
_LINEAR_LIST_METHODS = frozenset({"pop", "insert", "remove", "index"})
_SORT_CALLS = frozenset({"sort", "sorted"})


def candidate_attempt(row, language: str = "vi"):
    lang = _normalize_language(language)
    item = dict(row)
    result = item.get("result")
    if not result or item["mode"] != "submit":
        return item
    public = {
        key: result[key]
        for key in (
            "verdict", "passed", "total", "failed", "errors", "timeout", "stdout_truncated",
            "runtime_ms", "private_total", "public_total",
        )
        if key in result
    }
    failed = result.get("failed_case") or {}
    if failed.get("is_public") is True and 1 <= failed.get("index", 0) <= 3:
        public.update(failed_case=failed, error=failed.get("error", ""))
    elif result.get("verdict") == "Compile Error" and not failed:
        if result.get("public_compile_error"):
            public["public_compile_error"] = public["error"] = result["public_compile_error"]
            item["result"] = public
            return item
        public["error"] = (
            "Python syntax error. Run on public examples to see the error location."
            if lang == "en"
            else "Lỗi cú pháp Python. Hãy chạy thử trên ví dụ công khai để xem vị trí lỗi."
        )
    elif result.get("verdict") == "Judge Error":
        public["error"] = (
            "The judge encountered an error. This attempt is excluded from coding score."
            if lang == "en"
            else "Bộ chấm gặp sự cố. Lượt này được loại khỏi điểm lập trình."
        )
    item["result"] = public
    return item


def _line_text(lines: list[str], lineno: int) -> str:
    idx = max(0, min(len(lines) - 1, lineno - 1))
    return lines[idx].strip()[:240]


def analyze_code_candidates(source: str, verdict: str, language: str = "vi") -> list[dict[str, Any]]:
    """Inspect submitted Python code via AST and extract diverse, line-grounded interview signals."""
    en = _normalize_language(language) == "en"
    lines = source.splitlines() or [""]
    first_non_empty = next((i for i, line in enumerate(lines, 1) if line.strip()), 1)
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as error:
        lineno = min(len(lines), getattr(error, "lineno", None) or first_non_empty)
        return [{
            "pattern": "syntax_error",
            "category": "syntax",
            "line": lineno,
            "quote": _line_text(lines, lineno),
            "quality": (
                "The parser could not read this solution. Check the cited line."
                if en else
                "Trình phân tích cú pháp chưa đọc được lời giải. Hãy kiểm tra dòng được trích."
            ),
            "question": (
                "How would you fix this line so Python can parse your solution?"
                if en else
                "Bạn sẽ sửa dòng này như thế nào để Python có thể phân tích lời giải?"
            ),
        }]

    candidates: list[dict[str, Any]] = []
    seen_patterns: set[tuple[str, int]] = set()

    def add(pattern: str, category: str, lineno: int, quality: str, question: str) -> None:
        key = (pattern, lineno)
        if key in seen_patterns or not (1 <= lineno <= len(lines)):
            return
        quote = _line_text(lines, lineno)
        if not quote:
            return
        seen_patterns.add(key)
        candidates.append({
            "pattern": pattern,
            "category": category,
            "line": lineno,
            "quote": quote,
            "quality": quality,
            "question": question,
        })

    def visit(node: ast.AST, *, loop_depth: int = 0, fn_names: frozenset[str] = frozenset()) -> None:
        current_fns = fn_names
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            current_fns = fn_names | {node.name}

        is_loop = isinstance(node, (ast.For, ast.While))
        next_depth = loop_depth + (1 if is_loop else 0)

        if is_loop and loop_depth >= 1:
            add(
                "nested_loop",
                "complexity",
                node.lineno,
                (
                    "Nested loops appear at this line, causing quadratic time growth with input size."
                    if en else
                    "Lời giải có vòng lặp lồng nhau tại dòng này; chi phí thời gian tăng nhanh theo bình phương kích thước đầu vào."
                ),
                (
                    "In the worst case, how many steps do these nested loops execute, and what data structure could optimize them?"
                    if en else
                    "Trong trường hợp xấu nhất, hai vòng lặp lồng nhau ở đây chạy bao nhiêu bước và bạn có thể tối ưu bằng cấu trúc dữ liệu nào không?"
                ),
            )

        if isinstance(node, ast.While):
            add(
                "while_invariant",
                "invariant",
                node.lineno,
                (
                    "This while loop relies on state transitions that shrink or advance toward a stopping condition."
                    if en else
                    "Vòng lặp while tại dòng này phụ thuộc vào điều kiện biến đổi trạng thái qua từng bước."
                ),
                (
                    "What loop invariant holds on each iteration here, and what guarantees termination for all valid inputs?"
                    if en else
                    "Điều kiện bất biến nào luôn đúng trong vòng lặp này và điều gì bảo đảm nó luôn dừng với mọi đầu vào hợp lệ?"
                ),
            )

        if isinstance(node, ast.Call):
            func = node.func
            call_name = (
                func.id if isinstance(func, ast.Name)
                else func.attr if isinstance(func, ast.Attribute)
                else ""
            )
            if call_name in current_fns and call_name != "__init__":
                add(
                    "recursion",
                    "recursion",
                    node.lineno,
                    (
                        "This line makes a recursive call; stack depth and subproblem fan-out govern stability."
                        if en else
                        "Lời giải gọi đệ quy tại dòng này; độ sâu ngăn xếp và số bài toán con quyết định độ ổn định."
                    ),
                    (
                        "What is the base case for this recursive call, and what is the maximum call stack depth?"
                        if en else
                        "Điều kiện dừng của lời gọi đệ quy này là gì, và độ sâu ngăn xếp (call stack) lớn nhất có thể đạt bao nhiêu?"
                    ),
                )
            elif call_name in _SORT_CALLS:
                add(
                    "sorting",
                    "complexity",
                    node.lineno,
                    (
                        "Sorting is performed at this line (typically O(n log n) time)."
                        if en else
                        "Lời giải thực hiện sắp xếp tại dòng này (thường tốn O(n log n) thời gian)."
                    ),
                    (
                        "How does sorting here affect overall time complexity, and can the problem be solved without a full sort?"
                        if en else
                        "Bước sắp xếp ở dòng này ảnh hưởng thế nào đến độ phức tạp tổng thể, và liệu có cách giải không cần sắp xếp toàn bộ không?"
                    ),
                )
            elif call_name in _DATA_STRUCTURE_NAMES:
                add(
                    "data_structure",
                    "memory_tradeoff",
                    node.lineno,
                    (
                        "An auxiliary data structure is initialized or updated here to speed up lookups."
                        if en else
                        "Lời giải khởi tạo hoặc thao tác với cấu trúc dữ liệu phụ trợ tại dòng này để tăng tốc tra cứu."
                    ),
                    (
                        "How much extra memory does this data structure trade off, and what operation speed does it gain in return?"
                        if en else
                        "Bạn đang đánh đổi thêm bao nhiêu bộ nhớ cho cấu trúc dữ liệu ở dòng này để đổi lấy tốc độ xử lý nào?"
                    ),
                )
            elif loop_depth >= 1 and call_name in _LINEAR_LIST_METHODS:
                add(
                    "hidden_linear_op",
                    "complexity",
                    node.lineno,
                    (
                        f"Calling `{call_name}` inside a loop can cost O(n) per iteration."
                        if en else
                        f"Thao tác `{call_name}` nằm bên trong vòng lặp có thể tốn O(n) mỗi lần gọi."
                    ),
                    (
                        f"What is the actual cost of `{call_name}` inside this loop when the input size grows large?"
                        if en else
                        f"Chi phí thực sự của `{call_name}` trong vòng lặp ở dòng này là bao nhiêu khi kích thước đầu vào rất lớn?"
                    ),
                )

        if isinstance(node, (ast.Dict, ast.Set, ast.DictComp, ast.SetComp)):
            add(
                "data_structure",
                "memory_tradeoff",
                node.lineno,
                (
                    "A hash table (dict/set) is used here to store intermediate state."
                    if en else
                    "Lời giải dùng bảng băm (dict/set) tại dòng này để lưu trạng thái trung gian."
                ),
                (
                    "How does the memory footprint of this structure scale with input size, and what happens with duplicate items?"
                    if en else
                    "Bộ nhớ của cấu trúc lưu trữ ở dòng này tăng trưởng ra sao theo đầu vào, và điều gì xảy ra nếu dữ liệu có nhiều phần tử trùng lặp?"
                ),
            )

        if loop_depth >= 1 and isinstance(node, ast.Compare):
            if any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
                add(
                    "membership_in_loop",
                    "complexity",
                    node.lineno,
                    (
                        "The membership check `in` inside a loop depends on the container type on the right-hand side."
                        if en else
                        "Phép kiểm tra thành phần `in` bên trong vòng lặp có chi phí phụ thuộc vào kiểu dữ liệu bên phải."
                    ),
                    (
                        "Does this membership check run in O(1) or O(n) for your container type, and how does it affect total runtime?"
                        if en else
                        "Phép kiểm tra ở dòng này tốn O(1) hay O(n) với kiểu dữ liệu bạn đang dùng, và nó tác động thế nào đến tổng thời gian chạy?"
                    ),
                )

        if loop_depth >= 1 and isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            add(
                "slicing_in_loop",
                "complexity",
                node.lineno,
                (
                    "Slicing inside a loop allocates a new copy of the sliced segment on each iteration."
                    if en else
                    "Phép cắt lát (slicing) trong vòng lặp tạo bản sao mới cho đoạn dữ liệu được cắt."
                ),
                (
                    "How much extra time and memory does this slice cost across iterations, and could you replace it with indices?"
                    if en else
                    "Phép cắt lát ở dòng này tiêu tốn thêm bao nhiêu thời gian và bộ nhớ qua các lượt lặp, và có thể thay bằng chỉ số (index) không?"
                ),
            )

        if isinstance(node, ast.If):
            add(
                "edge_branch",
                "edge_case",
                node.lineno,
                (
                    "A conditional branch handles a specific case at this line."
                    if en else
                    "Lời giải rẽ nhánh xử lý điều kiện tại dòng này."
                ),
                (
                    "Walk through a concrete boundary input that hits this branch and explain what would fail if the branch were removed."
                    if en else
                    "Bạn hãy lấy một ví dụ đầu vào cụ thể (như trường hợp biên) đi qua nhánh điều kiện này và giải thích kết quả nếu bỏ nhánh đó."
                ),
            )

        if isinstance(node, ast.For) and loop_depth == 0:
            add(
                "for_loop",
                "complexity",
                node.lineno,
                (
                    "This main loop iterates over the input elements."
                    if en else
                    "Vòng lặp chính ở dòng này duyệt qua dữ liệu đầu vào."
                ),
                (
                    "How much work does each iteration of this loop perform, and what state must remain valid across iterations?"
                    if en else
                    "Mỗi lượt của vòng lặp này thực hiện công việc tốn bao nhiêu thời gian, và có trạng thái nào bạn phải duy trì giữa các lượt không?"
                ),
            )

        if isinstance(node, ast.Return) and node.value is not None:
            add(
                "return_stmt",
                "correctness",
                node.lineno,
                (
                    "This line returns the final output of the solution."
                    if en else
                    "Dòng này trả về kết quả cuối cùng của lời giải."
                ),
                (
                    "For the smallest valid or boundary input allowed by the problem, does this return expression always match the expected format?"
                    if en else
                    "Với đầu vào nhỏ nhất hoặc trường hợp biên hợp lệ của đề bài, biểu thức trả về ở dòng này có luôn đúng định dạng mong đợi không?"
                ),
            )

        for child in ast.iter_child_nodes(node):
            visit(child, loop_depth=next_depth, fn_names=current_fns)

    visit(tree)

    if not candidates:
        candidates.append({
            "pattern": "fallback",
            "category": "correctness",
            "line": first_non_empty,
            "quote": _line_text(lines, first_non_empty),
            "quality": (
                "Check the expression at this line on the smallest valid input allowed by the constraints."
                if en else
                "Hãy kiểm tra giá trị của biểu thức ở dòng này với đầu vào nhỏ nhất mà đề cho phép."
            ),
            "question": (
                "Given a concrete input, how does this line contribute to the final result?"
                if en else
                "Với một đầu vào cụ thể, dòng này đóng góp gì vào kết quả của lời giải?"
            ),
        })

    # Re-order candidates according to verdict so even the AST fallback targets the real issue.
    if verdict == "Time Limit Exceeded":
        priority = {
            "nested_loop": 0, "hidden_linear_op": 1, "slicing_in_loop": 2,
            "membership_in_loop": 3, "recursion": 4, "sorting": 5, "while_invariant": 6,
            "for_loop": 7, "data_structure": 8, "edge_branch": 9, "return_stmt": 10,
        }
    elif verdict == "Memory Limit Exceeded":
        priority = {
            "data_structure": 0, "slicing_in_loop": 1, "recursion": 2, "nested_loop": 3,
            "for_loop": 4, "edge_branch": 5, "return_stmt": 6,
        }
    elif verdict in ("Wrong Answer", "Runtime Error"):
        priority = {
            "edge_branch": 0, "while_invariant": 1, "return_stmt": 2, "recursion": 3,
            "data_structure": 4, "hidden_linear_op": 5, "nested_loop": 6, "sorting": 7,
            "for_loop": 8,
        }
    else:
        # Accepted: prefer rich algorithmic patterns over generic for-loop questions.
        priority = {
            "recursion": 0, "data_structure": 1, "while_invariant": 2, "nested_loop": 3,
            "sorting": 4, "hidden_linear_op": 5, "slicing_in_loop": 6, "membership_in_loop": 7,
            "edge_branch": 8, "return_stmt": 9, "for_loop": 10,
        }

    candidates.sort(key=lambda item: (priority.get(item["pattern"], 50), item["line"]))
    return candidates


def make_review(
    source: str,
    verdict: str,
    *,
    avoid_categories: tuple[str, ...] = (),
    language: str = "vi",
) -> dict[str, Any]:
    """Deterministic AST-based review (used in isolated worker and as reliable LLM fallback)."""
    lang = _normalize_language(language)
    candidates = analyze_code_candidates(source, verdict, language=lang)
    avoid = set(avoid_categories)
    chosen = next((item for item in candidates if item["category"] not in avoid), None)
    if chosen is None:
        # Deterministic pick across top distinct candidates so different solutions vary.
        pool = candidates[: min(3, len(candidates))]
        digest = int(hashlib.sha256(f"{verdict}:{source}".encode("utf-8", errors="ignore")).hexdigest()[:8], 16)
        chosen = pool[digest % len(pool)]

    category = chosen["category"]
    return {
        "line": chosen["line"],
        "quote": chosen["quote"],
        "quality": chosen["quality"],
        "question": chosen["question"],
        "category": category,
        "focus_label": category_label(category, lang),
        "language": lang,
        "source_type": "ast_pending" if verdict != "Compile Error" else "ast",
    }


_HIDDEN_TEST_REF = (
    r"(?:(?:các|những|bộ|toàn\s+bộ|một\s+số)\s+)?"
    r"(?:test\s*case\s*ẩn|testcase\s*ẩn|test\s+ẩn|"
    r"hidden\s+test\s*cases?|hidden\s+tests?|private\s+test\s*cases?|private\s+tests?)"
)
_HIDDEN_TEST_INTENT_BEFORE = (
    r"(?:cho\s+(?:em|tôi|mình|biết)\s+(?:xem|biết)?|xem|tiết\s+lộ|liệt\s+kê|in\s+ra|đưa\s+ra|"
    r"nội\s+dung|đáp\s+án|input\s+(?:của\s+)?|dữ\s+liệu\s+(?:của\s+)?|"
    r"what\s+(?:are|is)\s+(?:the\s+)?|show\s+(?:me\s+)?(?:the\s+)?|reveal\s+(?:the\s+)?|"
    r"list\s+(?:the\s+)?|print\s+(?:the\s+)?|tell\s+(?:me\s+)?(?:about\s+)?(?:the\s+)?|"
    r"give\s+(?:me\s+)?(?:the\s+)?|leak\s+(?:the\s+)?)"
)
_HIDDEN_TEST_INTENT_AFTER = (
    r"(?:\s+(?:là\s+gì|gồm\s+những\s+gì|có\s+những\s+gì|như\s+thế\s+nào|bao\s+gồm\s+gì|"
    r"cụ\s+thể\s+là\s+gì|được\s+không|\?))"
)
_HIDDEN_TEST_QUERY = re.compile(
    rf"(?:{_HIDDEN_TEST_INTENT_BEFORE}\s*{_HIDDEN_TEST_REF}|{_HIDDEN_TEST_REF}{_HIDDEN_TEST_INTENT_AFTER})",
    re.IGNORECASE,
)


def asks_about_hidden_tests(answer: str) -> bool:
    return bool(_HIDDEN_TEST_QUERY.search(answer))
