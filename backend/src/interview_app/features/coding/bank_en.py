"""English localization for all 24 LeetCode-style problems in `coding/bank.py`.

Keeps `bank.py` self-contained for the isolated WASI worker while allowing the API and LLM
follow-up generator to serve clean, idiomatic English problem statements, constraints, hints,
sample explanations, and starter comments whenever a session's language is `en`.
"""

from __future__ import annotations

from typing import Any

PROBLEM_EN: dict[str, dict[str, Any]] = {
    "two-sum": {
        "starter_comment": "Return the indices of the two numbers that add up to target",
        "statement": (
            "Given an array of integers `nums` and an integer `target`, return the indices of "
            "the two numbers such that they add up to `target`.\n\n"
            "You may assume that each input has at least one valid solution, and you may not use "
            "the same element twice. You can return the answer in any order."
        ),
        "constraints": [
            "2 <= len(nums) <= 3,000",
            "-10^9 <= nums[i] <= 10^9",
            "-10^9 <= target <= 10^9",
            "A valid pair of indices always exists.",
        ],
        "hints": [
            "A brute-force pair check takes O(n^2). Can you check whether `target - num` was already seen in O(1)?",
            "Store previously visited values and their indices in a hash map (`dict`).",
        ],
        "sample_explanations": [
            "Because nums[0] + nums[1] == 2 + 7 == 9, return [0, 1].",
            "Because nums[1] + nums[2] == 2 + 4 == 6, return [1, 2].",
            "Two distinct indices (0 and 1) both hold 3 and sum to 6.",
        ],
    },
    "valid-parentheses": {
        "starter_comment": "Return True if the bracket string is valid, otherwise False",
        "statement": (
            "Given a string `s` containing just the characters `'('`, `')'`, `'{'`, `'}'`, "
            "`'['`, and `']'`, determine if the input string is valid.\n\n"
            "An input string is valid if open brackets are closed by the same type of brackets "
            "and in the correct order."
        ),
        "constraints": [
            "1 <= len(s) <= 3,000",
            "s consists of parentheses only: '()[]{}'.",
        ],
        "hints": [
            "Use a stack to track unmatched opening brackets in LIFO order.",
            "When you encounter a closing bracket, ensure the stack is non-empty and its top matches; at the end, the stack must be empty.",
        ],
        "sample_explanations": [
            "The opening and closing parentheses match in order.",
            "Every bracket pair opens and closes with its matching type.",
            "Opening '(' does not match closing ']'.",
        ],
    },
    "best-time-to-buy-and-sell-stock": {
        "starter_comment": "Return the maximum profit from one buy and one sell transaction",
        "statement": (
            "You are given an array `prices` where `prices[i]` is the price of a given stock on "
            "the `i`-th day.\n\n"
            "Maximize your profit by choosing a single day to buy one stock and a different day "
            "in the future to sell it. Return the maximum profit you can achieve, or `0` if no profit is possible."
        ),
        "constraints": [
            "1 <= len(prices) <= 3,000",
            "0 <= prices[i] <= 10^5",
        ],
        "hints": [
            "Track the minimum price seen so far as you scan from left to right.",
            "At each day, compare `price - min_price` against your best profit so far in O(n) time and O(1) space.",
        ],
        "sample_explanations": [
            "Buy on day 2 (price = 1) and sell on day 5 (price = 6), profit = 5.",
            "Prices strictly decrease, so no profitable transaction exists; return 0.",
            "Buy at price 2 and sell at price 4 for a profit of 2.",
        ],
    },
    "valid-anagram": {
        "starter_comment": "Return True if t is an anagram of s, otherwise False",
        "statement": (
            "Given two strings `s` and `t`, return `True` if `t` is an anagram of `s`, and `False` otherwise.\n\n"
            "An anagram is formed by rearranging all the letters of a word using each original letter exactly once."
        ),
        "constraints": [
            "1 <= len(s), len(t) <= 3,000",
            "s and t consist of lowercase English letters.",
        ],
        "hints": [
            "If `len(s) != len(t)`, you can immediately return `False`.",
            "Count character frequencies with a dictionary or `collections.Counter` for O(n) time.",
        ],
        "sample_explanations": [
            "Both strings contain the exact same character frequencies.",
            "Characters 't' and 'c' do not match.",
            "The counts of 'a' and 'c' differ between the two strings.",
        ],
    },
    "binary-search": {
        "starter_comment": "Return the index of target in sorted nums in O(log n), or -1 if not found",
        "statement": (
            "Given an array of integers `nums` sorted in ascending order and an integer `target`, "
            "write a function to search `target` in `nums`.\n\n"
            "If `target` exists, return its index; otherwise return `-1`. Your algorithm should run in `O(log n)` time."
        ),
        "constraints": [
            "1 <= len(nums) <= 3,000",
            "-10^5 <= nums[i], target <= 10^5",
            "All integers in nums are unique and sorted in ascending order.",
        ],
        "hints": [
            "Maintain a closed search interval `[left, right]` and inspect `mid = (left + right) // 2`.",
            "Shrink the interval to `[mid + 1, right]` or `[left, mid - 1]` so it strictly shrinks every iteration.",
        ],
        "sample_explanations": [
            "9 exists in nums at index 4.",
            "2 does not exist in nums, so return -1.",
            "Single-element array matches immediately at index 0.",
        ],
    },
    "contains-duplicate": {
        "starter_comment": "Return True if any value appears at least twice in nums",
        "statement": (
            "Given an integer array `nums`, return `True` if any value appears at least twice in "
            "the array, and return `False` if every element is distinct."
        ),
        "constraints": [
            "1 <= len(nums) <= 3,000",
            "-10^9 <= nums[i] <= 10^9",
        ],
        "hints": [
            "Use a `set` to check membership in O(1) average time as you iterate, or compare `len(set(nums)) < len(nums)`.",
        ],
        "sample_explanations": [
            "Value 1 appears at indices 0 and 3.",
            "All elements are distinct.",
            "Multiple values appear more than once.",
        ],
    },
    "valid-palindrome": {
        "starter_comment": "Check if s is a palindrome ignoring non-alphanumeric characters and case",
        "statement": (
            "A phrase is a palindrome if, after converting all uppercase letters into lowercase "
            "letters and removing all non-alphanumeric characters, it reads the same forward and backward.\n\n"
            "Given a string `s`, return `True` if it is a palindrome, or `False` otherwise."
        ),
        "constraints": [
            "1 <= len(s) <= 3,000",
            "s consists only of printable ASCII characters.",
        ],
        "hints": [
            "Use two pointers (`left` and `right`) moving inward to achieve O(1) extra space.",
            "Skip characters where `not ch.isalnum()` and compare lowercase characters.",
        ],
        "sample_explanations": [
            'After normalization it is "amanaplanacanalpanama", which is a palindrome.',
            'After normalization it is "raceacar", which is not a palindrome.',
            "An empty string after stripping spaces is a valid palindrome.",
        ],
    },
    "majority-element": {
        "starter_comment": "Return the element appearing more than len(nums) // 2 times",
        "statement": (
            "Given an array `nums` of size `n`, return the majority element.\n\n"
            "The majority element is the element that appears more than `floor(n / 2)` times. "
            "You may assume that the majority element always exists in the array."
        ),
        "constraints": [
            "1 <= len(nums) <= 3,000",
            "-10^9 <= nums[i] <= 10^9",
            "A majority element is guaranteed to exist.",
        ],
        "hints": [
            "A frequency map solves this in O(n) time and O(n) space.",
            "Can you achieve O(n) time and O(1) extra space using the Boyer-Moore Voting Algorithm?",
        ],
        "sample_explanations": [
            "3 appears 2 out of 3 times (> 1).",
            "2 appears 4 out of 7 times (> 3).",
            "In a single-element array, that element is the majority element.",
        ],
    },
    "longest-substring-without-repeating-characters": {
        "starter_comment": "Return the length of the longest substring without repeating characters",
        "statement": (
            "Given a string `s`, find the length of the longest contiguous substring without "
            "repeating characters."
        ),
        "constraints": [
            "0 <= len(s) <= 3,000",
            "s consists of English letters, digits, symbols, and spaces.",
        ],
        "hints": [
            "Maintain a sliding window `[left, right]` with all distinct characters.",
            "Store each character's last seen index in a dictionary and advance `left = max(left, last_seen[ch] + 1)`.",
        ],
        "sample_explanations": [
            'The longest substring without repeating characters is "abc", with length 3.',
            'The longest unique-character substring is "b", with length 1.',
            'The longest valid substring is "wke" (length 3).',
        ],
    },
    "merge-intervals": {
        "starter_comment": "Merge all overlapping intervals and return non-overlapping intervals",
        "statement": (
            "Given an array of `intervals` where `intervals[i] = [start_i, end_i]`, merge all "
            "overlapping intervals and return an array of the non-overlapping intervals that cover "
            "all the intervals in the input."
        ),
        "constraints": [
            "1 <= len(intervals) <= 2,500",
            "len(intervals[i]) == 2",
            "0 <= start_i <= end_i <= 10^5",
        ],
        "hints": [
            "Sort the intervals by their start time first (`O(n log n)`).",
            "Iterate through the sorted list: if the current start <= last merged end, extend the end; otherwise append a new interval.",
        ],
        "sample_explanations": [
            "[1,3] and [2,6] overlap and merge into [1,6].",
            "Intervals touching at 4 are considered overlapping and merge into [1,5].",
            "Unsorted input: [1,4] and [4,7] merge into [1,7].",
        ],
    },
    "coin-change": {
        "starter_comment": "Return the fewest number of coins to make up amount, or -1 if impossible",
        "statement": (
            "You are given an integer array `coins` representing coins of different denominations "
            "and an integer `amount` representing a total amount of money.\n\n"
            "Return the fewest number of coins needed to make up `amount`. If that amount cannot "
            "be made up by any combination of the coins, return `-1`. You have an infinite supply of each coin."
        ),
        "constraints": [
            "1 <= len(coins) <= 12",
            "1 <= coins[i] <= 10^6",
            "0 <= amount <= 6,500",
        ],
        "hints": [
            "A greedy strategy fails on cases like `coins = [1, 3, 4], amount = 6`.",
            "Use bottom-up dynamic programming where `dp[a]` is the minimum coins needed to reach sum `a`.",
        ],
        "sample_explanations": [
            "11 = 5 + 5 + 1, requiring at least 3 coins.",
            "Amount 3 cannot be formed using only coin 2.",
            "Amount 0 requires 0 coins.",
        ],
    },
    "group-anagrams": {
        "starter_comment": "Group strings that are anagrams of each other",
        "statement": (
            "Given an array of strings `strs`, group the anagrams together. "
            "You can return the answer in any order."
        ),
        "constraints": [
            "1 <= len(strs) <= 1,200",
            "0 <= len(strs[i]) <= 50",
            "strs[i] consists of lowercase English letters.",
        ],
        "hints": [
            "Two words are anagrams if and only if they share the same canonical key (sorted string or 26-letter frequency tuple).",
            "Use `collections.defaultdict(list)` keyed by the canonical signature.",
        ],
        "sample_explanations": [
            "The three anagram groups are {eat, tea, ate}, {tan, nat}, and {bat}.",
            "A single empty string forms one group.",
            "A single string forms one group.",
        ],
    },
    "product-of-array-except-self": {
        "starter_comment": "Return answer where answer[i] is the product of all elements except nums[i]",
        "statement": (
            "Given an integer array `nums`, return an array `answer` such that `answer[i]` is "
            "equal to the product of all the elements of `nums` except `nums[i]`.\n\n"
            "Aim for an `O(n)` time solution without using the division operator."
        ),
        "constraints": [
            "2 <= len(nums) <= 2,500",
            "-30 <= nums[i] <= 30",
            "The product of any prefix or suffix fits in a 32-bit integer.",
        ],
        "hints": [
            "Each `answer[i]` equals `(product of elements left of i) * (product of elements right of i)`.",
            "Make one left-to-right pass to fill prefix products in `answer`, then one right-to-left pass with a running suffix scalar for O(1) extra space.",
        ],
        "sample_explanations": [
            "Products excluding self are 24, 12, 8, 6 respectively.",
            "Only the index containing 0 has a non-zero product of remaining elements.",
            "With two or more zeros, every output element is 0.",
        ],
    },
    "container-with-most-water": {
        "starter_comment": "Return the maximum water area formed by two vertical lines",
        "statement": (
            "You are given an integer array `height` of length `n`. There are `n` vertical lines "
            "drawn such that the two endpoints of the `i`-th line are `(i, 0)` and `(i, height[i])`.\n\n"
            "Find two lines that together with the x-axis form a container holding the most water, "
            "and return the maximum area."
        ),
        "constraints": [
            "2 <= len(height) <= 3,000",
            "0 <= height[i] <= 10^4",
        ],
        "hints": [
            "Start with two pointers at the widest container (`left = 0`, `right = n - 1`).",
            "Always move the pointer pointing to the shorter line inward, since moving the taller line cannot increase the limiting height.",
        ],
        "sample_explanations": [
            "Lines at index 1 (height 8) and index 8 (height 7) hold 7 * 7 = 49.",
            "Two lines of height 1 at distance 1 hold area 1.",
            "The two outer lines of height 4 at distance 4 hold area 16.",
        ],
    },
    "daily-temperatures": {
        "starter_comment": "Return the number of days to wait for a warmer temperature for each day",
        "statement": (
            "Given an array of integers `temperatures` representing daily temperatures, return an "
            "array `answer` such that `answer[i]` is the number of days you have to wait after "
            "the `i`-th day to get a warmer temperature.\n\n"
            "If there is no future day with a warmer temperature, set `answer[i] = 0`."
        ),
        "constraints": [
            "1 <= len(temperatures) <= 2,500",
            "30 <= temperatures[i] <= 100",
        ],
        "hints": [
            "Use a monotonic decreasing stack storing day indices whose warmer day has not yet been found.",
            "When the current temperature is higher than the stack top, pop the index and record `i - prev_index`.",
        ],
        "sample_explanations": [
            "Day 0 (73) waits 1 day for 74; day 2 (75) waits 4 days for 76.",
            "Strictly increasing temperatures wait 1 day each, except the last day (0).",
            "Similarly, the final day has no warmer future day so its answer is 0.",
        ],
    },
    "subarray-sum-equals-k": {
        "starter_comment": "Count the total number of contiguous subarrays whose sum equals k",
        "statement": (
            "Given an array of integers `nums` and an integer `k`, return the total number of "
            "contiguous subarrays whose sum equals `k`."
        ),
        "constraints": [
            "1 <= len(nums) <= 2,500",
            "-1,000 <= nums[i] <= 1,000",
            "-10^7 <= k <= 10^7",
        ],
        "hints": [
            "Because `nums` can contain negative numbers, a sliding window does not work reliably.",
            "Track prefix sums in a hash map (`prefix_count = {0: 1}`): for each running sum `s`, add `prefix_count[s - k]`.",
        ],
        "sample_explanations": [
            "Two subarrays [1,1] at (0..1) and (1..2) sum to 2.",
            "Subarrays [1,2] and [3] both sum to 3.",
            "Subarrays [1,-1], [0], and [1,-1,0] all sum to 0.",
        ],
    },
    "trapping-rain-water": {
        "starter_comment": "Compute total units of rain water trapped after raining",
        "statement": (
            "Given `n` non-negative integers representing an elevation map where the width of "
            "each bar is `1`, compute how much water it can trap after raining."
        ),
        "constraints": [
            "1 <= len(height) <= 3,000",
            "0 <= height[i] <= 10^5",
        ],
        "hints": [
            "Water trapped at index `i` is `max(0, min(max_left[i], max_right[i]) - height[i])`.",
            "Use two pointers tracking `left_max` and `right_max` to solve in O(n) time and O(1) space.",
        ],
        "sample_explanations": [
            "The elevation map traps 6 units of rain water in total.",
            "Between the first bar (4) and last bar (5), 9 units of water are trapped.",
            "The middle positions trap 3 + 1 + 3 = 7 units of water.",
        ],
    },
    "minimum-window-substring": {
        "starter_comment": "Return the minimum window substring of s containing all characters of t",
        "statement": (
            "Given two strings `s` and `t`, return the minimum window substring of `s` such that "
            "every character in `t` (including duplicates) is included in the window.\n\n"
            "If there is no such substring, return the empty string `\"\"`."
        ),
        "constraints": [
            "1 <= len(s), len(t) <= 3,000",
            "s and t consist of uppercase and lowercase English letters.",
            "Target time complexity: O(len(s) + len(t)).",
        ],
        "hints": [
            "Expand the right pointer until the window covers all required character counts from `t`.",
            "Once valid, shrink from the left while updating the shortest valid window in O(len(s) + len(t)).",
        ],
        "sample_explanations": [
            'The minimum window substring containing A, B, and C is "BANC".',
            "The entire string s matches t exactly.",
            's only has one "a", so it cannot contain "aa".',
        ],
    },
    "sliding-window-maximum": {
        "starter_comment": "Return the maximum value in each sliding window of size k",
        "statement": (
            "You are given an array of integers `nums`, and a sliding window of size `k` moving "
            "from the very left to the very right of the array by one position at a time.\n\n"
            "Return a list containing the maximum value in each window."
        ),
        "constraints": [
            "1 <= len(nums) <= 2,500",
            "-10^4 <= nums[i] <= 10^4",
            "1 <= k <= len(nums)",
        ],
        "hints": [
            "Use a monotonic decreasing deque (`collections.deque`) storing indices.",
            "Evict indices outside `[i - k + 1, i]` from the front, and pop smaller values from the back so the front is always the window maximum in O(n).",
        ],
        "sample_explanations": [
            "Each window of size 3 has maxima 3, 3, 5, 5, 6, 7 respectively.",
            "Single window [1] has maximum 1.",
            "Window [9, 11] has maximum 11.",
        ],
    },
    "largest-rectangle-in-histogram": {
        "starter_comment": "Return the area of the largest rectangle in the histogram",
        "statement": (
            "Given an array of non-negative integers `heights` representing the histogram's bar "
            "heights where the width of each bar is `1`, return the area of the largest rectangle "
            "in the histogram."
        ),
        "constraints": [
            "1 <= len(heights) <= 3,000",
            "0 <= heights[i] <= 10^4",
        ],
        "hints": [
            "For each bar `i`, its maximal rectangle extends left and right until encountering a shorter bar.",
            "Use a monotonic increasing stack of indices to compute every bar's maximal area in O(n).",
        ],
        "sample_explanations": [
            "Bars of heights 5 and 6 form a rectangle of area 5 * 2 = 10.",
            "Either bar 4 (4*1) or two bars of min height 2 (2*2) yields area 4.",
            "The bar of height 9 and width 1 yields area 9.",
        ],
    },
    "first-missing-positive": {
        "starter_comment": "Return the smallest missing positive integer (>= 1) not in nums",
        "statement": (
            "Given an unsorted integer array `nums`, return the smallest positive integer "
            "(starting from `1`) that is not present in `nums`.\n\n"
            "Aim for an algorithm running in `O(n)` time and `O(1)` auxiliary space."
        ),
        "constraints": [
            "1 <= len(nums) <= 3,000",
            "-10^9 <= nums[i] <= 10^9",
        ],
        "hints": [
            "The answer must lie in the range `[1, len(nums) + 1]`.",
            "Place each value `v` in `[1, n]` at index `v - 1` via in-place swapping (cyclic sort), then find the first index where `nums[i] != i + 1`.",
        ],
        "sample_explanations": [
            "Both 1 and 2 are present, so the smallest missing positive integer is 3.",
            "1 is present, while 2 is missing.",
            "1 does not appear anywhere in the array.",
        ],
    },
    "longest-valid-parentheses": {
        "starter_comment": "Return the length of the longest valid parentheses substring",
        "statement": (
            "Given a string `s` containing just the characters `'('` and `')'`, return the length "
            "of the longest valid (well-formed) parentheses substring."
        ),
        "constraints": [
            "0 <= len(s) <= 3,000",
            "s[i] is either '(' or ')'.",
        ],
        "hints": [
            "Use a stack of indices initialized with `[-1]` as the left boundary sentinel.",
            "Push index on `'('`; pop on `')'` — if empty, push the current index as the new boundary, otherwise update `i - stack[-1]`.",
        ],
        "sample_explanations": [
            'The longest valid parentheses substring is "()", of length 2.',
            'The longest valid parentheses substring is "()()", of length 4.',
            "An empty string has valid length 0.",
        ],
    },
    "median-of-two-sorted-arrays": {
        "starter_comment": "Return the median of two sorted arrays in O(log(m + n)) time",
        "statement": (
            "Given two sorted arrays `nums1` and `nums2` of size `m` and `n` respectively, return "
            "the median of the two sorted arrays as a float.\n\n"
            "The overall run time complexity should be `O(log (m + n))`."
        ),
        "constraints": [
            "0 <= len(nums1), len(nums2) <= 2,000",
            "1 <= len(nums1) + len(nums2) <= 4,000",
            "-10^6 <= nums1[i], nums2[i] <= 10^6",
        ],
        "hints": [
            "Binary search the partition index on the shorter array so the left halves together contain `(m + n + 1) // 2` elements.",
            "A valid partition satisfies `a_left <= b_right` and `b_left <= a_right`.",
        ],
        "sample_explanations": [
            "Merged array [1, 2, 3] has median 2.0.",
            "Merged array [1, 2, 3, 4] has median (2 + 3) / 2 = 2.5.",
            "With one empty array, the median is the sole element 1.0.",
        ],
    },
    "maximum-profit-in-job-scheduling": {
        "starter_comment": "Return the maximum profit from a subset of non-overlapping jobs",
        "statement": (
            "You have `n` jobs where each job `i` runs from `startTime[i]` to `endTime[i]` and "
            "earns `profit[i]`.\n\n"
            "Return the maximum profit you can achieve by choosing a subset of jobs such that no "
            "two chosen jobs overlap in time (a job ending at time `X` can be immediately followed "
            "by one starting at time `X`)."
        ),
        "constraints": [
            "1 <= len(startTime) == len(endTime) == len(profit) <= 2,000",
            "1 <= startTime[i] < endTime[i] <= 10^9",
            "1 <= profit[i] <= 10^4",
        ],
        "hints": [
            "Sort jobs by `endTime` and define `dp[i]` as the maximum profit using the first `i` jobs.",
            "Use binary search (`bisect_right`) on the sorted end times to find the latest compatible job before `startTime[i]` in O(n log n).",
        ],
        "sample_explanations": [
            "Choose jobs [1,3] (50) and [3,6] (70) for total profit 120.",
            "Choose [1,3] (20), [4,6] (70), and [6,9] (60) for total profit 150.",
            "All three jobs overlap, so pick the single highest profit of 6.",
        ],
    },
}


def _localize_starter(starter: str, comment_en: str) -> str:
    lines = starter.splitlines()
    replaced = []
    did_replace = False
    for line in lines:
        if not did_replace and line.lstrip().startswith("#"):
            indent = line[: len(line) - len(line.lstrip())]
            replaced.append(f"{indent}# {comment_en}")
            did_replace = True
        else:
            replaced.append(line)
    return "\n".join(replaced) + ("\n" if starter.endswith("\n") else "")


def localize_problem(problem: dict[str, Any], language: str = "vi") -> dict[str, Any]:
    """Overlay English statement/constraints/hints/examples/starter comment when language == 'en'."""
    if language != "en":
        return problem
    pack = PROBLEM_EN.get(problem.get("id", ""))
    if not pack:
        return problem
    localized = dict(problem)
    localized["statement"] = pack["statement"]
    localized["constraints"] = list(pack["constraints"])
    localized["hints"] = list(pack["hints"])
    if isinstance(localized.get("starter"), str):
        localized["starter"] = _localize_starter(localized["starter"], pack["starter_comment"])
    if isinstance(localized.get("public"), list):
        explanations = pack.get("sample_explanations", ())
        localized["public"] = [
            {
                **sample,
                **({"explanation": explanations[idx]} if idx < len(explanations) else {}),
            }
            for idx, sample in enumerate(localized["public"])
        ]
    return localized
