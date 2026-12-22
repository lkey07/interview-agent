"""Results of the coding exercises that used to follow a technical interview."""

from sqlalchemy import text

# The exercises are gone; reports of older interviews still name them.
TITLES = {
    "two-sum": "Two Sum",
    "valid-parentheses": "Valid Parentheses",
    "best-time-to-buy-and-sell-stock": "Best Time to Buy and Sell Stock",
    "valid-anagram": "Valid Anagram",
    "binary-search": "Binary Search",
    "contains-duplicate": "Contains Duplicate",
    "valid-palindrome": "Valid Palindrome",
    "majority-element": "Majority Element",
    "longest-substring-without-repeating-characters": "Longest Substring Without Repeating Characters",
    "merge-intervals": "Merge Intervals",
    "coin-change": "Coin Change",
    "group-anagrams": "Group Anagrams",
    "product-of-array-except-self": "Product of Array Except Self",
    "container-with-most-water": "Container With Most Water",
    "daily-temperatures": "Daily Temperatures",
    "subarray-sum-equals-k": "Subarray Sum Equals K",
    "trapping-rain-water": "Trapping Rain Water",
    "minimum-window-substring": "Minimum Window Substring",
    "sliding-window-maximum": "Sliding Window Maximum",
    "largest-rectangle-in-histogram": "Largest Rectangle in Histogram",
    "first-missing-positive": "First Missing Positive",
    "longest-valid-parentheses": "Longest Valid Parentheses",
    "median-of-two-sorted-arrays": "Median of Two Sorted Arrays",
    "maximum-profit-in-job-scheduling": "Maximum Profit in Job Scheduling",
}


def past_coding(engine, session_id: str) -> list[dict]:
    """The best submission per exercise of one interview; empty when it had none."""
    with engine.connect() as db:
        rows = db.execute(text("""
            SELECT DISTINCT ON (problem_id) problem_id, id::text AS attempt_id, result, review
            FROM coding_submissions
            WHERE session_id = :sid AND mode = 'submit' AND result IS NOT NULL
              AND result->>'verdict' <> 'Judge Error'
            ORDER BY problem_id, (result->>'passed')::int DESC, created_at DESC
        """), {"sid": session_id}).mappings().all()
    return [
        {
            "problem_id": row["problem_id"],
            "attempt_id": row["attempt_id"],
            "title": TITLES[row["problem_id"]],
            "tests_passed": row["result"]["passed"],
            "tests_total": row["result"]["total"],
            "runtime_ms": row["result"].get("runtime_ms"),
            "review": row["review"],
        }
        for row in rows if row["problem_id"] in TITLES
    ]
