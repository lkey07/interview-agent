"""Versioned LeetCode-style Python coding problems (24 problems: 8 Easy, 8 Medium, 8 Hard).

Every problem includes 3 public test cases and 25 deterministic private test cases (28 total),
an optimal reference solution, a LeetCode-style answer comparator, and custom input validation.
"""

from bisect import bisect_right
from collections import Counter, defaultdict, deque
from hashlib import sha256
from json import dumps
from random import Random

VERSION = 3
PUBLIC_TEST_COUNT = 3
PRIVATE_TEST_COUNT = 25
TOTAL_TEST_COUNT = PUBLIC_TEST_COUNT + PRIVATE_TEST_COUNT

ALL_ROLES = (
    "AI Engineer",
    "Backend Engineer",
    "Frontend Engineer",
    "Fullstack Engineer",
    "DevOps Engineer",
    "Data Engineer",
    "QA Engineer",
)


# ---------------------------------------------------------------------------
# Reference solutions (optimal O(n) / O(n log n) / O(log n) / DP solutions)
# ---------------------------------------------------------------------------

def _two_sum(nums, target):
    seen = {}
    for i, value in enumerate(nums):
        need = target - value
        if need in seen:
            return [seen[need], i]
        seen[value] = i
    raise ValueError("No valid Two Sum solution in input")


def _valid_parentheses(s):
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for ch in s:
        if ch in pairs:
            if not stack or stack[-1] != pairs[ch]:
                return False
            stack.pop()
        else:
            stack.append(ch)
    return not stack


def _max_profit(prices):
    lowest = prices[0]
    best = 0
    for price in prices[1:]:
        if price < lowest:
            lowest = price
        elif price - lowest > best:
            best = price - lowest
    return best


def _valid_anagram(s, t):
    return len(s) == len(t) and Counter(s) == Counter(t)


def _binary_search(nums, target):
    left, right = 0, len(nums) - 1
    while left <= right:
        mid = (left + right) // 2
        if nums[mid] == target:
            return mid
        if nums[mid] < target:
            left = mid + 1
        else:
            right = mid - 1
    return -1


def _contains_duplicate(nums):
    return len(set(nums)) < len(nums)


def _valid_palindrome(s):
    left, right = 0, len(s) - 1
    while left < right:
        while left < right and not s[left].isalnum():
            left += 1
        while left < right and not s[right].isalnum():
            right -= 1
        if s[left].lower() != s[right].lower():
            return False
        left += 1
        right -= 1
    return True


def _majority_element(nums):
    candidate = None
    count = 0
    for value in nums:
        if count == 0:
            candidate = value
        count += 1 if value == candidate else -1
    return candidate


def _longest_substring(s):
    last_seen = {}
    left = best = 0
    for right, ch in enumerate(s):
        if ch in last_seen and last_seen[ch] >= left:
            left = last_seen[ch] + 1
        last_seen[ch] = right
        if right - left + 1 > best:
            best = right - left + 1
    return best


def _merge_intervals(intervals):
    ordered = sorted(intervals, key=lambda item: (item[0], item[1]))
    merged = [list(ordered[0])]
    for start, end in ordered[1:]:
        if start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1][1] = end
        else:
            merged.append([start, end])
    return merged


def _coin_change(coins, amount):
    if amount == 0:
        return 0
    unique_coins = sorted(set(c for c in coins if c <= amount))
    if not unique_coins:
        return -1
    inf = amount + 1
    dp = [inf] * (amount + 1)
    dp[0] = 0
    for coin in unique_coins:
        for total in range(coin, amount + 1):
            candidate = dp[total - coin] + 1
            if candidate < dp[total]:
                dp[total] = candidate
    return dp[amount] if dp[amount] < inf else -1


def _group_anagrams(strs):
    groups = defaultdict(list)
    for word in strs:
        groups["".join(sorted(word))].append(word)
    return sorted([sorted(group) for group in groups.values()])


def _product_except_self(nums):
    n = len(nums)
    ans = [1] * n
    prefix = 1
    for i in range(n):
        ans[i] = prefix
        prefix *= nums[i]
    suffix = 1
    for i in range(n - 1, -1, -1):
        ans[i] *= suffix
        suffix *= nums[i]
    return ans


def _max_area(height):
    left, right = 0, len(height) - 1
    best = 0
    while left < right:
        area = min(height[left], height[right]) * (right - left)
        if area > best:
            best = area
        if height[left] < height[right]:
            left += 1
        else:
            right -= 1
    return best


def _daily_temperatures(temperatures):
    ans = [0] * len(temperatures)
    stack = []
    for i, temp in enumerate(temperatures):
        while stack and temperatures[stack[-1]] < temp:
            prev = stack.pop()
            ans[prev] = i - prev
        stack.append(i)
    return ans


def _subarray_sum(nums, k):
    prefix_counts = defaultdict(int)
    prefix_counts[0] = 1
    running = total = 0
    for value in nums:
        running += value
        total += prefix_counts[running - k]
        prefix_counts[running] += 1
    return total


def _trap_rain_water(height):
    left, right = 0, len(height) - 1
    left_max = right_max = water = 0
    while left < right:
        if height[left] < height[right]:
            if height[left] >= left_max:
                left_max = height[left]
            else:
                water += left_max - height[left]
            left += 1
        else:
            if height[right] >= right_max:
                right_max = height[right]
            else:
                water += right_max - height[right]
            right -= 1
    return water


def _min_window(s, t):
    if not t or len(t) > len(s):
        return ""
    need = Counter(t)
    missing = len(t)
    left = best_start = 0
    best_len = len(s) + 1
    for right, ch in enumerate(s):
        if need[ch] > 0:
            missing -= 1
        need[ch] -= 1
        while missing == 0:
            window_len = right - left + 1
            if window_len < best_len:
                best_len = window_len
                best_start = left
            left_ch = s[left]
            need[left_ch] += 1
            if need[left_ch] > 0:
                missing += 1
            left += 1
    return "" if best_len > len(s) else s[best_start : best_start + best_len]


def _max_sliding_window(nums, k):
    dq = deque()
    result = []
    for i, value in enumerate(nums):
        while dq and nums[dq[-1]] <= value:
            dq.pop()
        dq.append(i)
        if dq[0] <= i - k:
            dq.popleft()
        if i >= k - 1:
            result.append(nums[dq[0]])
    return result


def _largest_rectangle_area(heights):
    stack = []
    best = 0
    for i, h in enumerate(heights + [0]):
        start = i
        while stack and stack[-1][1] > h:
            idx, height = stack.pop()
            area = height * (i - idx)
            if area > best:
                best = area
            start = idx
        stack.append((start, h))
    return best


def _first_missing_positive(nums):
    arr = list(nums)
    n = len(arr)
    for i in range(n):
        while 1 <= arr[i] <= n and arr[arr[i] - 1] != arr[i]:
            target = arr[i] - 1
            arr[i], arr[target] = arr[target], arr[i]
    for i, value in enumerate(arr):
        if value != i + 1:
            return i + 1
    return n + 1


def _longest_valid_parentheses(s):
    stack = [-1]
    best = 0
    for i, ch in enumerate(s):
        if ch == "(":
            stack.append(i)
        else:
            stack.pop()
            if not stack:
                stack.append(i)
            else:
                span = i - stack[-1]
                if span > best:
                    best = span
    return best


def _find_median_sorted_arrays(nums1, nums2):
    a, b = nums1, nums2
    if len(a) > len(b):
        a, b = b, a
    m, n = len(a), len(b)
    half = (m + n + 1) // 2
    low, high = 0, m
    while low <= high:
        i = (low + high) // 2
        j = half - i
        a_left = a[i - 1] if i > 0 else float("-inf")
        a_right = a[i] if i < m else float("inf")
        b_left = b[j - 1] if j > 0 else float("-inf")
        b_right = b[j] if j < n else float("inf")
        if a_left <= b_right and b_left <= a_right:
            if (m + n) % 2 == 1:
                return float(max(a_left, b_left))
            return (max(a_left, b_left) + min(a_right, b_right)) / 2.0
        if a_left > b_right:
            high = i - 1
        else:
            low = i + 1
    raise ValueError("Input arrays must be sorted")


def _job_scheduling(start_time, end_time, profit):
    jobs = sorted(zip(start_time, end_time, profit), key=lambda item: item[1])
    ends = [job[1] for job in jobs]
    dp = [0] * (len(jobs) + 1)
    for i, (start, _, reward) in enumerate(jobs):
        prev = bisect_right(ends, start, 0, i)
        dp[i + 1] = max(dp[i], dp[prev] + reward)
    return dp[-1]


# ---------------------------------------------------------------------------
# LeetCode-style answer comparators
# ---------------------------------------------------------------------------

def _is_strict_int(value):
    return type(value) is int


def _is_number(value):
    return type(value) in (int, float)


def _check_two_sum(actual, expected, case_input):
    nums = case_input["nums"]
    target = case_input["target"]
    if not isinstance(actual, list) or len(actual) != 2:
        return False
    i, j = actual
    if not (_is_strict_int(i) and _is_strict_int(j)):
        return False
    return 0 <= i < len(nums) and 0 <= j < len(nums) and i != j and nums[i] + nums[j] == target


def _check_bool(actual, expected, _case_input):
    return type(actual) is bool and actual == expected


def _check_int(actual, expected, _case_input):
    return _is_strict_int(actual) and actual == expected


def _check_float(actual, expected, _case_input):
    return _is_number(actual) and abs(float(actual) - float(expected)) <= 1e-5


def _check_int_list(actual, expected, _case_input):
    return (
        isinstance(actual, list)
        and len(actual) == len(expected)
        and all(_is_strict_int(a) and a == b for a, b in zip(actual, expected))
    )


def _check_merge_intervals(actual, expected, _case_input):
    if not isinstance(actual, list) or len(actual) != len(expected):
        return False
    pairs = []
    for item in actual:
        if not isinstance(item, list) or len(item) != 2:
            return False
        start, end = item
        if not (_is_strict_int(start) and _is_strict_int(end)):
            return False
        pairs.append([start, end])
    return sorted(pairs) == expected


def _check_group_anagrams(actual, expected, _case_input):
    if not isinstance(actual, list) or len(actual) != len(expected):
        return False
    normalized = []
    for group in actual:
        if not isinstance(group, list) or not all(type(w) is str for w in group):
            return False
        normalized.append(sorted(group))
    return sorted(normalized) == expected


def _check_min_window(actual, expected, case_input):
    if type(actual) is not str:
        return False
    if expected == "":
        return actual == ""
    if len(actual) != len(expected) or actual not in case_input["s"]:
        return False
    need = Counter(case_input["t"])
    have = Counter(actual)
    return all(have[ch] >= count for ch, count in need.items())


# ---------------------------------------------------------------------------
# Custom testcase input validation (for LeetCode-style Run with custom cases)
# ---------------------------------------------------------------------------

def validate_custom_input(slug, data):
    """Validate a user-supplied custom testcase input dict against problem constraints.

    Returns an error message string if invalid, or None if valid.
    """
    problem = PROBLEMS.get(slug)
    if problem is None:
        return "Bài tập không tồn tại."
    if not isinstance(data, dict):
        return "Đầu vào của testcase phải là một JSON object chứa các tham số."
    expected_keys = set(problem["params"])
    if set(data.keys()) != expected_keys:
        missing = [k for k in problem["params"] if k not in data]
        extra = [k for k in data if k not in expected_keys]
        parts = []
        if missing:
            parts.append(f"thiếu tham số {', '.join(missing)}")
        if extra:
            parts.append(f"dư tham số {', '.join(extra)}")
        return "Định dạng đầu vào không hợp lệ: " + "; ".join(parts) + "."

    if slug == "two-sum":
        nums, target = data["nums"], data["target"]
        if not isinstance(nums, list) or not (2 <= len(nums) <= 3000):
            return "nums phải là mảng có từ 2 đến 3.000 số nguyên."
        if not all(_is_strict_int(x) and -10**9 <= x <= 10**9 for x in nums):
            return "Mỗi phần tử trong nums phải là số nguyên trong [-10^9, 10^9]."
        if not _is_strict_int(target) or not (-10**9 <= target <= 10**9):
            return "target phải là số nguyên trong [-10^9, 10^9]."
        seen = set()
        for x in nums:
            if (target - x) in seen:
                return None
            seen.add(x)
        return "Testcase Two Sum phải tồn tại ít nhất một cặp chỉ số có tổng bằng target."

    if slug == "valid-parentheses":
        s = data["s"]
        if type(s) is not str or not (1 <= len(s) <= 3000):
            return "s phải là chuỗi có độ dài từ 1 đến 3.000."
        if any(ch not in "()[]{}" for ch in s):
            return "s chỉ được chứa các ký tự ngoặc '(', ')', '{', '}', '[', ']'."
        return None

    if slug == "best-time-to-buy-and-sell-stock":
        prices = data["prices"]
        if not isinstance(prices, list) or not (1 <= len(prices) <= 3000):
            return "prices phải là mảng có từ 1 đến 3.000 số nguyên."
        if not all(_is_strict_int(x) and 0 <= x <= 10**5 for x in prices):
            return "Mỗi phần tử trong prices phải là số nguyên từ 0 đến 100.000."
        return None

    if slug == "valid-anagram":
        s, t = data["s"], data["t"]
        if type(s) is not str or type(t) is not str or not (1 <= len(s) <= 3000) or not (1 <= len(t) <= 3000):
            return "s và t phải là chuỗi có độ dài từ 1 đến 3.000."
        if not (s.isascii() and s.islower() and s.isalpha() and t.isascii() and t.islower() and t.isalpha()):
            return "s và t chỉ gồm các chữ cái tiếng Anh viết thường (a-z)."
        return None

    if slug == "binary-search":
        nums, target = data["nums"], data["target"]
        if not isinstance(nums, list) or not (1 <= len(nums) <= 3000):
            return "nums phải là mảng tăng dần có từ 1 đến 3.000 số nguyên."
        if not all(_is_strict_int(x) and -10**5 <= x <= 10**5 for x in nums):
            return "Mỗi phần tử trong nums phải là số nguyên trong [-100.000, 100.000]."
        if any(nums[i] >= nums[i + 1] for i in range(len(nums) - 1)):
            return "nums phải được sắp xếp tăng dần nghiêm ngặt (không trùng lặp)."
        if not _is_strict_int(target) or not (-10**5 <= target <= 10**5):
            return "target phải là số nguyên trong [-100.000, 100.000]."
        return None

    if slug == "contains-duplicate":
        nums = data["nums"]
        if not isinstance(nums, list) or not (1 <= len(nums) <= 3000):
            return "nums phải có từ 1 đến 3.000 số nguyên."
        if not all(_is_strict_int(x) and -10**9 <= x <= 10**9 for x in nums):
            return "Mỗi phần tử trong nums phải nằm trong [-10^9, 10^9]."
        return None

    if slug == "valid-palindrome":
        s = data["s"]
        if type(s) is not str or not (1 <= len(s) <= 3000):
            return "s phải là chuỗi có độ dài từ 1 đến 3.000."
        return None

    if slug == "majority-element":
        nums = data["nums"]
        if not isinstance(nums, list) or not (1 <= len(nums) <= 3000):
            return "nums phải có từ 1 đến 3.000 số nguyên."
        if not all(_is_strict_int(x) and -10**9 <= x <= 10**9 for x in nums):
            return "Mỗi phần tử trong nums phải nằm trong [-10^9, 10^9]."
        counts = Counter(nums)
        if counts.most_common(1)[0][1] <= len(nums) // 2:
            return "Mảng nums phải có một phần tử xuất hiện nhiều hơn len(nums) // 2 lần."
        return None

    if slug == "longest-substring-without-repeating-characters":
        s = data["s"]
        if type(s) is not str or len(s) > 3000:
            return "s phải là chuỗi có tối đa 3.000 ký tự."
        return None

    if slug == "merge-intervals":
        intervals = data["intervals"]
        if not isinstance(intervals, list) or not (1 <= len(intervals) <= 2500):
            return "intervals phải chứa từ 1 đến 2.500 khoảng."
        for item in intervals:
            if not isinstance(item, list) or len(item) != 2:
                return "Mỗi khoảng trong intervals phải có đúng 2 phần tử [start, end]."
            a, b = item
            if not (_is_strict_int(a) and _is_strict_int(b)) or not (0 <= a <= b <= 10**5):
                return "Mỗi khoảng phải thỏa 0 <= start <= end <= 100.000."
        return None

    if slug == "coin-change":
        coins, amount = data["coins"], data["amount"]
        if not isinstance(coins, list) or not (1 <= len(coins) <= 12):
            return "coins phải có từ 1 đến 12 mệnh giá."
        if not all(_is_strict_int(c) and 1 <= c <= 10**6 for c in coins):
            return "Mỗi mệnh giá trong coins phải là số nguyên dương <= 1.000.000."
        if not _is_strict_int(amount) or not (0 <= amount <= 6500):
            return "amount phải là số nguyên từ 0 đến 6.500."
        return None

    if slug == "group-anagrams":
        strs = data["strs"]
        if not isinstance(strs, list) or not (1 <= len(strs) <= 1200):
            return "strs phải có từ 1 đến 1.200 chuỗi."
        for w in strs:
            if type(w) is not str or len(w) > 50 or (w and not (w.isascii() and w.islower() and w.isalpha())):
                return "Mỗi chuỗi trong strs phải dài tối đa 50 và chỉ gồm chữ cái thường (a-z)."
        return None

    if slug == "product-of-array-except-self":
        nums = data["nums"]
        if not isinstance(nums, list) or not (2 <= len(nums) <= 2500):
            return "nums phải có từ 2 đến 2.500 số nguyên."
        if not all(_is_strict_int(x) and -30 <= x <= 30 for x in nums):
            return "Mỗi phần tử trong nums phải là số nguyên trong [-30, 30]."
        return None

    if slug == "container-with-most-water":
        height = data["height"]
        if not isinstance(height, list) or not (2 <= len(height) <= 3000):
            return "height phải có từ 2 đến 3.000 số nguyên."
        if not all(_is_strict_int(h) and 0 <= h <= 10**4 for h in height):
            return "Mỗi phần tử trong height phải nằm trong [0, 10.000]."
        return None

    if slug == "daily-temperatures":
        temps = data["temperatures"]
        if not isinstance(temps, list) or not (1 <= len(temps) <= 2500):
            return "temperatures phải có từ 1 đến 2.500 số nguyên."
        if not all(_is_strict_int(t) and 30 <= t <= 100 for t in temps):
            return "Mỗi nhiệt độ trong temperatures phải nằm trong [30, 100]."
        return None

    if slug == "subarray-sum-equals-k":
        nums, k = data["nums"], data["k"]
        if not isinstance(nums, list) or not (1 <= len(nums) <= 2500):
            return "nums phải có từ 1 đến 2.500 số nguyên."
        if not all(_is_strict_int(x) and -1000 <= x <= 1000 for x in nums):
            return "Mỗi phần tử trong nums phải nằm trong [-1.000, 1.000]."
        if not _is_strict_int(k) or not (-10**7 <= k <= 10**7):
            return "k phải là số nguyên trong [-10^7, 10^7]."
        return None

    if slug == "trapping-rain-water":
        height = data["height"]
        if not isinstance(height, list) or not (1 <= len(height) <= 3000):
            return "height phải có từ 1 đến 3.000 số nguyên."
        if not all(_is_strict_int(h) and 0 <= h <= 10**5 for h in height):
            return "Mỗi độ cao trong height phải là số nguyên từ 0 đến 100.000."
        return None

    if slug == "minimum-window-substring":
        s, t = data["s"], data["t"]
        if type(s) is not str or not (1 <= len(s) <= 3000):
            return "s phải là chuỗi có độ dài từ 1 đến 3.000."
        if type(t) is not str or not (1 <= len(t) <= 3000):
            return "t phải là chuỗi có độ dài từ 1 đến 3.000."
        if not (s.isascii() and s.isalpha() and t.isascii() and t.isalpha()):
            return "s và t chỉ gồm các chữ cái tiếng Anh (A-Z, a-z)."
        return None

    if slug == "sliding-window-maximum":
        nums, k = data["nums"], data["k"]
        if not isinstance(nums, list) or not (1 <= len(nums) <= 2500):
            return "nums phải có từ 1 đến 2.500 số nguyên."
        if not all(_is_strict_int(x) and -10**4 <= x <= 10**4 for x in nums):
            return "Mỗi phần tử trong nums phải nằm trong [-10.000, 10.000]."
        if not _is_strict_int(k) or not (1 <= k <= len(nums)):
            return "k phải là số nguyên thỏa 1 <= k <= len(nums)."
        return None

    if slug == "largest-rectangle-in-histogram":
        heights = data["heights"]
        if not isinstance(heights, list) or not (1 <= len(heights) <= 3000):
            return "heights phải có từ 1 đến 3.000 số nguyên."
        if not all(_is_strict_int(h) and 0 <= h <= 10**4 for h in heights):
            return "Mỗi phần tử trong heights phải nằm trong [0, 10.000]."
        return None

    if slug == "first-missing-positive":
        nums = data["nums"]
        if not isinstance(nums, list) or not (1 <= len(nums) <= 3000):
            return "nums phải có từ 1 đến 3.000 số nguyên."
        if not all(_is_strict_int(x) and -10**9 <= x <= 10**9 for x in nums):
            return "Mỗi phần tử trong nums phải nằm trong [-10^9, 10^9]."
        return None

    if slug == "longest-valid-parentheses":
        s = data["s"]
        if type(s) is not str or len(s) > 3000:
            return "s phải là chuỗi có tối đa 3.000 ký tự."
        if any(ch not in "()" for ch in s):
            return "s chỉ được chứa hai ký tự '(' và ')'."
        return None

    if slug == "median-of-two-sorted-arrays":
        a, b = data["nums1"], data["nums2"]
        if not isinstance(a, list) or not isinstance(b, list):
            return "nums1 và nums2 phải là mảng số nguyên."
        if len(a) > 2000 or len(b) > 2000 or (len(a) + len(b) == 0):
            return "Mỗi mảng có tối đa 2.000 phần tử và tổng độ dài phải >= 1."
        if not all(_is_strict_int(x) and -10**6 <= x <= 10**6 for x in a + b):
            return "Mỗi phần tử phải là số nguyên trong [-10^6, 10^6]."
        if any(a[i] > a[i + 1] for i in range(len(a) - 1)) or any(b[i] > b[i + 1] for i in range(len(b) - 1)):
            return "Cả hai mảng nums1 và nums2 đều phải được sắp xếp không giảm."
        return None

    if slug == "maximum-profit-in-job-scheduling":
        starts, ends, profits = data["startTime"], data["endTime"], data["profit"]
        if not (isinstance(starts, list) and isinstance(ends, list) and isinstance(profits, list)):
            return "startTime, endTime và profit phải là các mảng số nguyên."
        n = len(starts)
        if not (1 <= n <= 2000) or len(ends) != n or len(profits) != n:
            return "Ba mảng phải có cùng độ dài từ 1 đến 2.000."
        for s, e, p in zip(starts, ends, profits):
            if not (_is_strict_int(s) and _is_strict_int(e) and _is_strict_int(p)):
                return "Mọi phần tử trong startTime, endTime, profit phải là số nguyên."
            if not (1 <= s < e <= 10**9) or not (1 <= p <= 10**4):
                return "Mỗi công việc phải thỏa 1 <= start < end <= 10^9 và 1 <= profit <= 10^4."
        return None

    return "Bài tập không được hỗ trợ."


# ---------------------------------------------------------------------------
# Problem definitions (24 classic LeetCode problems: 8 Easy, 8 Medium, 8 Hard)
# ---------------------------------------------------------------------------

def _problem(
    *,
    slug,
    leetcode_number,
    title,
    difficulty,
    topics,
    roles,
    method_name,
    params,
    starter,
    statement,
    constraints,
    hints,
    samples,
):
    public = [
        {"input": data, "expected": expected, "explanation": explanation}
        for data, expected, explanation in samples
    ]
    assert len(public) == PUBLIC_TEST_COUNT, f"{slug} must define {PUBLIC_TEST_COUNT} public cases"
    return {
        "id": slug,
        "version": VERSION,
        "leetcode_number": leetcode_number,
        "title": title,
        "difficulty": difficulty,
        "topics": topics,
        "roles": list(roles),
        "method_name": method_name,
        "params": params,
        "starter": starter,
        "statement": statement,
        "constraints": constraints,
        "hints": hints,
        "public": public,
        "private_count": PRIVATE_TEST_COUNT,
        "total_count": TOTAL_TEST_COUNT,
    }


PROBLEMS = {
    p["id"]: p
    for p in (
        # ==================== EASY (8) ====================
        _problem(
            slug="two-sum",
            leetcode_number=1,
            title="Two Sum",
            difficulty="easy",
            topics=["Array", "Hash Table"],
            roles=ALL_ROLES,
            method_name="twoSum",
            params=["nums", "target"],
            starter=(
                "class Solution:\n"
                "    def twoSum(self, nums: list[int], target: int) -> list[int]:\n"
                "        # Trả về chỉ số của hai phần tử có tổng bằng target\n"
                "        pass\n"
            ),
            statement=(
                "Cho một mảng số nguyên `nums` và một số nguyên `target`, hãy trả về chỉ số "
                "của hai phần tử sao cho tổng của chúng đúng bằng `target`.\n\n"
                "Bạn có thể giả định mỗi đầu vào có duy nhất một nghiệm hợp lệ và không được "
                "sử dụng cùng một phần tử hai lần. Bạn có thể trả về cặp chỉ số theo bất kỳ "
                "thứ tự nào."
            ),
            constraints=[
                "2 <= len(nums) <= 3.000",
                "-10^9 <= nums[i] <= 10^9",
                "-10^9 <= target <= 10^9",
                "Luôn tồn tại một cặp chỉ số hợp lệ.",
            ],
            hints=[
                "Cách duyệt hai vòng lặp tốn O(n^2). Bạn có thể làm tốt hơn không?",
                "Dùng bảng băm (dict) lưu giá trị đã gặp cùng chỉ số để kiểm tra `target - x` trong O(1).",
            ],
            samples=[
                ({"nums": [2, 7, 11, 15], "target": 9}, [0, 1], "Vì nums[0] + nums[1] = 2 + 7 = 9, trả về [0, 1]."),
                ({"nums": [3, 2, 4], "target": 6}, [1, 2], "Vì nums[1] + nums[2] = 2 + 4 = 6, trả về [1, 2]."),
                ({"nums": [3, 3], "target": 6}, [0, 1], "Hai phần tử khác chỉ số (0 và 1) đều có giá trị 3 và tổng bằng 6."),
            ],
        ),
        _problem(
            slug="valid-parentheses",
            leetcode_number=20,
            title="Valid Parentheses",
            difficulty="easy",
            topics=["String", "Stack"],
            roles=("Backend Engineer", "Frontend Engineer", "Fullstack Engineer", "DevOps Engineer", "QA Engineer"),
            method_name="isValid",
            params=["s"],
            starter=(
                "class Solution:\n"
                "    def isValid(self, s: str) -> bool:\n"
                "        # Trả về True nếu chuỗi ngoặc hợp lệ, ngược lại False\n"
                "        pass\n"
            ),
            statement=(
                "Cho một chuỗi `s` chỉ gồm các ký tự `'('`, `')'`, `'{'`, `'}'`, `'['` và `']'`. "
                "Hãy xác định xem chuỗi đầu vào có hợp lệ hay không.\n\n"
                "Một chuỗi ngoặc hợp lệ khi:\n"
                "1. Ngoặc mở phải được đóng bằng cùng loại ngoặc.\n"
                "2. Ngoặc mở phải được đóng đúng thứ tự lồng nhau.\n"
                "3. Mỗi ngoặc đóng đều có một ngoặc mở tương ứng trước đó."
            ),
            constraints=[
                "1 <= len(s) <= 3.000",
                "s chỉ gồm các ký tự '()[]{}'.",
            ],
            hints=[
                "Sử dụng ngăn xếp (stack): đẩy ngoặc mở vào stack.",
                "Khi gặp ngoặc đóng, đối chiếu đỉnh stack; cuối cùng stack phải rỗng.",
            ],
            samples=[
                ({"s": "()"}, True, "Cặp ngoặc tròn mở và đóng đúng thứ tự."),
                ({"s": "()[]{}"}, True, "Mỗi cặp ngoặc đều mở và đóng khớp loại tương ứng."),
                ({"s": "(]"}, False, "Ngoặc mở '(' không khớp với ngoặc đóng ']'."),
            ],
        ),
        _problem(
            slug="best-time-to-buy-and-sell-stock",
            leetcode_number=121,
            title="Best Time to Buy and Sell Stock",
            difficulty="easy",
            topics=["Array", "Dynamic Programming"],
            roles=("AI Engineer", "Data Engineer", "Backend Engineer", "Fullstack Engineer", "Frontend Engineer"),
            method_name="maxProfit",
            params=["prices"],
            starter=(
                "class Solution:\n"
                "    def maxProfit(self, prices: list[int]) -> int:\n"
                "        # Trả về lợi nhuận tối đa từ một lần mua và một lần bán\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng `prices` trong đó `prices[i]` là giá cổ phiếu vào ngày thứ `i`.\n\n"
                "Bạn muốn tối đa hóa lợi nhuận bằng cách chọn đúng một ngày để mua và một ngày "
                "khác trong tương lai để bán. Trả về lợi nhuận lớn nhất có thể đạt được; nếu "
                "không thể sinh lời, trả về `0`."
            ),
            constraints=[
                "1 <= len(prices) <= 3.000",
                "0 <= prices[i] <= 10^5",
            ],
            hints=[
                "Với mỗi ngày bán `i`, lợi nhuận tốt nhất là `prices[i] - min(prices[0..i-1])`.",
                "Duyệt mảng một lần, cập nhật giá thấp nhất đã gặp và lợi nhuận lớn nhất.",
            ],
            samples=[
                ({"prices": [7, 1, 5, 3, 6, 4]}, 5, "Mua ngày 2 (giá 1) và bán ngày 5 (giá 6), lợi nhuận = 5."),
                ({"prices": [7, 6, 4, 3, 1]}, 0, "Giá giảm liên tục nên không có giao dịch sinh lời, trả về 0."),
                ({"prices": [2, 4, 1]}, 2, "Mua ở giá 2 và bán ở giá 4 cho lợi nhuận 2."),
            ],
        ),
        _problem(
            slug="valid-anagram",
            leetcode_number=242,
            title="Valid Anagram",
            difficulty="easy",
            topics=["Hash Table", "String", "Sorting"],
            roles=("Frontend Engineer", "Fullstack Engineer", "QA Engineer", "Backend Engineer", "AI Engineer"),
            method_name="isAnagram",
            params=["s", "t"],
            starter=(
                "class Solution:\n"
                "    def isAnagram(self, s: str, t: str) -> bool:\n"
                "        # Trả về True nếu t là hoán vị ký tự (anagram) của s\n"
                "        pass\n"
            ),
            statement=(
                "Cho hai chuỗi `s` và `t`, hãy trả về `True` nếu `t` là một đảo chữ (anagram) "
                "của `s`, ngược lại trả về `False`.\n\n"
                "Một chuỗi là đảo chữ của chuỗi khác nếu chúng chứa chính xác cùng các ký tự "
                "với cùng số lần xuất hiện, chỉ khác thứ tự sắp xếp."
            ),
            constraints=[
                "1 <= len(s), len(t) <= 3.000",
                "s và t chỉ gồm các chữ cái tiếng Anh viết thường.",
            ],
            hints=[
                "Nếu độ dài hai chuỗi khác nhau, chúng chắc chắn không phải anagram.",
                "Đếm tần suất từng ký tự trong O(n) bằng `collections.Counter` hoặc bảng đếm 26 phần tử.",
            ],
            samples=[
                ({"s": "anagram", "t": "nagaram"}, True, "Cả hai chuỗi đều có cùng tần suất ký tự."),
                ({"s": "rat", "t": "car"}, False, "Ký tự 't' và 'c' không khớp nhau."),
                ({"s": "aacc", "t": "ccac"}, False, "Số lượng ký tự 'a' và 'c' giữa hai chuỗi khác nhau."),
            ],
        ),
        _problem(
            slug="binary-search",
            leetcode_number=704,
            title="Binary Search",
            difficulty="easy",
            topics=["Array", "Binary Search"],
            roles=("Backend Engineer", "Data Engineer", "AI Engineer", "DevOps Engineer", "QA Engineer"),
            method_name="search",
            params=["nums", "target"],
            starter=(
                "class Solution:\n"
                "    def search(self, nums: list[int], target: int) -> int:\n"
                "        # Tìm chỉ số của target trong mảng tăng dần bằng O(log n), không thấy trả về -1\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên `nums` đã được sắp xếp tăng dần nghiêm ngặt và một số nguyên "
                "`target`. Hãy viết thuật toán tìm kiếm `target` trong `nums`.\n\n"
                "Nếu `target` tồn tại, trả về chỉ số của nó; ngược lại trả về `-1`. "
                "Thuật toán cần đạt độ phức tạp thời gian `O(log n)`."
            ),
            constraints=[
                "1 <= len(nums) <= 3.000",
                "-10^5 <= nums[i], target <= 10^5",
                "Các phần tử trong nums đôi một phân biệt và sắp xếp tăng dần.",
            ],
            hints=[
                "Duy trì hai biên `left = 0` và `right = len(nums) - 1`, lấy `mid = (left + right) // 2`.",
                "Thu hẹp một nửa khoảng tìm kiếm ở mỗi bước dựa vào so sánh `nums[mid]` với `target`.",
            ],
            samples=[
                ({"nums": [-1, 0, 3, 5, 9, 12], "target": 9}, 4, "Số 9 nằm tại chỉ số 4 trong mảng."),
                ({"nums": [-1, 0, 3, 5, 9, 12], "target": 2}, -1, "Số 2 không tồn tại trong mảng nên trả về -1."),
                ({"nums": [5], "target": 5}, 0, "Mảng một phần tử khớp ngay tại chỉ số 0."),
            ],
        ),
        _problem(
            slug="contains-duplicate",
            leetcode_number=217,
            title="Contains Duplicate",
            difficulty="easy",
            topics=["Array", "Hash Table", "Sorting"],
            roles=("Data Engineer", "DevOps Engineer", "QA Engineer", "Backend Engineer", "Frontend Engineer"),
            method_name="containsDuplicate",
            params=["nums"],
            starter=(
                "class Solution:\n"
                "    def containsDuplicate(self, nums: list[int]) -> bool:\n"
                "        # Trả về True nếu có phần tử xuất hiện ít nhất 2 lần\n"
                "        pass\n"
            ),
            statement=(
                "Cho một mảng số nguyên `nums`. Hãy trả về `True` nếu có bất kỳ giá trị nào "
                "xuất hiện ít nhất hai lần trong mảng, và trả về `False` nếu mọi phần tử đều "
                "đôi một phân biệt."
            ),
            constraints=[
                "1 <= len(nums) <= 3.000",
                "-10^9 <= nums[i] <= 10^9",
            ],
            hints=[
                "Sử dụng tập hợp `set` để kiểm tra phần tử đã xuất hiện hay chưa trong O(1) trung bình.",
            ],
            samples=[
                ({"nums": [1, 2, 3, 1]}, True, "Giá trị 1 xuất hiện tại chỉ số 0 và 3."),
                ({"nums": [1, 2, 3, 4]}, False, "Tất cả phần tử đều khác nhau."),
                ({"nums": [1, 1, 1, 3, 3, 4, 3, 2, 4, 2]}, True, "Có nhiều phần tử lặp lại trong mảng."),
            ],
        ),
        _problem(
            slug="valid-palindrome",
            leetcode_number=125,
            title="Valid Palindrome",
            difficulty="easy",
            topics=["Two Pointers", "String"],
            roles=("Frontend Engineer", "Fullstack Engineer", "QA Engineer", "DevOps Engineer"),
            method_name="isPalindrome",
            params=["s"],
            starter=(
                "class Solution:\n"
                "    def isPalindrome(self, s: str) -> bool:\n"
                "        # Kiểm tra chuỗi đối xứng sau khi bỏ ký tự không phải chữ/số và không phân biệt hoa thường\n"
                "        pass\n"
            ),
            statement=(
                "Một chuỗi được gọi là chuỗi đối xứng (palindrome) nếu sau khi chuyển mọi chữ hoa "
                "thành chữ thường và loại bỏ tất cả ký tự không phải chữ cái hoặc chữ số, chuỗi "
                "đọc từ trái sang phải giống hệt từ phải sang trái.\n\n"
                "Cho chuỗi `s`, trả về `True` nếu `s` là palindrome, ngược lại trả về `False`."
            ),
            constraints=[
                "1 <= len(s) <= 3.000",
                "s chỉ chứa các ký tự ASCII có thể in được.",
            ],
            hints=[
                "Dùng hai con trỏ `left` và `right` từ hai đầu, bỏ qua ký tự có `not ch.isalnum()`.",
                "So sánh `s[left].lower()` và `s[right].lower()` để tiết kiệm bộ nhớ O(1).",
            ],
            samples=[
                ({"s": "A man, a plan, a canal: Panama"}, True, 'Sau khi chuẩn hóa là "amanaplanacanalpanama", đối xứng.'),
                ({"s": "race a car"}, False, 'Sau khi chuẩn hóa là "raceacar", không đối xứng.'),
                ({"s": " "}, True, "Chuỗi rỗng sau khi bỏ khoảng trắng được coi là đối xứng."),
            ],
        ),
        _problem(
            slug="majority-element",
            leetcode_number=169,
            title="Majority Element",
            difficulty="easy",
            topics=["Array", "Hash Table", "Counting"],
            roles=("AI Engineer", "Data Engineer", "Backend Engineer", "DevOps Engineer", "Fullstack Engineer"),
            method_name="majorityElement",
            params=["nums"],
            starter=(
                "class Solution:\n"
                "    def majorityElement(self, nums: list[int]) -> int:\n"
                "        # Tìm phần tử xuất hiện nhiều hơn len(nums) // 2 lần\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên `nums` gồm `n` phần tử, hãy trả về phần tử chiếm đa số "
                "(majority element).\n\n"
                "Phần tử chiếm đa số là phần tử xuất hiện nhiều hơn `⌊n / 2⌋` lần. "
                "Đề bài đảm bảo phần tử này luôn tồn tại trong mảng."
            ),
            constraints=[
                "1 <= len(nums) <= 3.000",
                "-10^9 <= nums[i] <= 10^9",
                "Luôn tồn tại phần tử chiếm đa số.",
            ],
            hints=[
                "Bạn có thể đếm tần suất bằng `dict` trong O(n) thời gian và O(n) bộ nhớ.",
                "Thử nâng cao: thuật toán Boyer-Moore Voting giải bài toán trong O(n) thời gian và O(1) bộ nhớ.",
            ],
            samples=[
                ({"nums": [3, 2, 3]}, 3, "Số 3 xuất hiện 2/3 lần (> 1)."),
                ({"nums": [2, 2, 1, 1, 1, 2, 2]}, 2, "Số 2 xuất hiện 4/7 lần (> 3)."),
                ({"nums": [1]}, 1, "Mảng một phần tử thì chính phần tử đó chiếm đa số."),
            ],
        ),

        # ==================== MEDIUM (8) ====================
        _problem(
            slug="longest-substring-without-repeating-characters",
            leetcode_number=3,
            title="Longest Substring Without Repeating Characters",
            difficulty="medium",
            topics=["Hash Table", "String", "Sliding Window"],
            roles=ALL_ROLES,
            method_name="lengthOfLongestSubstring",
            params=["s"],
            starter=(
                "class Solution:\n"
                "    def lengthOfLongestSubstring(self, s: str) -> int:\n"
                "        # Trả về độ dài chuỗi con liên tiếp dài nhất không lặp ký tự\n"
                "        pass\n"
            ),
            statement=(
                "Cho một chuỗi `s`, hãy tìm độ dài của chuỗi con liên tiếp (substring) dài nhất "
                "không chứa ký tự nào bị lặp lại."
            ),
            constraints=[
                "0 <= len(s) <= 3.000",
                "s gồm các chữ cái tiếng Anh, chữ số, ký hiệu và khoảng trắng.",
            ],
            hints=[
                "Duy trì cửa sổ trượt `[left, right]` luôn chứa các ký tự đôi một phân biệt.",
                "Lưu vị trí xuất hiện gần nhất của từng ký tự để dịch chuyển `left` trong O(1), không để `left` lùi ngược.",
            ],
            samples=[
                ({"s": "abcabcbb"}, 3, 'Chuỗi con liên tiếp dài nhất không lặp là "abc", độ dài 3.'),
                ({"s": "bbbbb"}, 1, 'Chuỗi con dài nhất không lặp là "b", độ dài 1.'),
                ({"s": "pwwkew"}, 3, 'Chuỗi con dài nhất là "wke" (độ dài 3).'),
            ],
        ),
        _problem(
            slug="merge-intervals",
            leetcode_number=56,
            title="Merge Intervals",
            difficulty="medium",
            topics=["Array", "Sorting"],
            roles=("Backend Engineer", "Data Engineer", "DevOps Engineer", "Fullstack Engineer", "QA Engineer"),
            method_name="merge",
            params=["intervals"],
            starter=(
                "class Solution:\n"
                "    def merge(self, intervals: list[list[int]]) -> list[list[int]]:\n"
                "        # Gộp các khoảng chồng lấn và trả về danh sách các khoảng rời nhau\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng `intervals` gồm các khoảng `[start_i, end_i]`. Hãy gộp tất cả các "
                "khoảng chồng lấn nhau và trả về mảng gồm các khoảng không chồng lấn bao phủ "
                "toàn bộ các khoảng đầu vào.\n\n"
                "Hai khoảng chạm nhau tại biên (ví dụ `[1, 4]` và `[4, 5]`) được xem là chồng lấn."
            ),
            constraints=[
                "1 <= len(intervals) <= 2.500",
                "len(intervals[i]) == 2",
                "0 <= start_i <= end_i <= 10^5",
            ],
            hints=[
                "Sắp xếp các khoảng tăng dần theo điểm bắt đầu `start_i`.",
                "Duyệt lần lượt: nếu khoảng mới có `start <= merged[-1][1]` thì mở rộng đầu mút phải.",
            ],
            samples=[
                ({"intervals": [[1, 3], [2, 6], [8, 10], [15, 18]]}, [[1, 6], [8, 10], [15, 18]], "[1,3] và [2,6] chồng lấn nên gộp thành [1,6]."),
                ({"intervals": [[1, 4], [4, 5]]}, [[1, 5]], "Hai khoảng chạm nhau tại 4 nên gộp thành [1,5]."),
                ({"intervals": [[4, 7], [1, 4]]}, [[1, 7]], "Đầu vào chưa sắp xếp; [1,4] và [4,7] gộp thành [1,7]."),
            ],
        ),
        _problem(
            slug="coin-change",
            leetcode_number=322,
            title="Coin Change",
            difficulty="medium",
            topics=["Array", "Dynamic Programming", "BFS"],
            roles=("AI Engineer", "Backend Engineer", "Data Engineer", "Fullstack Engineer"),
            method_name="coinChange",
            params=["coins", "amount"],
            starter=(
                "class Solution:\n"
                "    def coinChange(self, coins: list[int], amount: int) -> int:\n"
                "        # Trả về số đồng xu ít nhất để đạt tổng amount, hoặc -1 nếu không thể\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên `coins` đại diện cho các mệnh giá tiền xu khác nhau và một "
                "số nguyên `amount` biểu thị tổng số tiền cần đổi.\n\n"
                "Hãy trả về số lượng đồng xu ít nhất cần dùng để tạo đúng tổng `amount`. "
                "Nếu không có tổ hợp mệnh giá nào tạo được tổng đó, trả về `-1`. "
                "Giả sử bạn có số lượng không giới hạn mỗi loại tiền xu."
            ),
            constraints=[
                "1 <= len(coins) <= 12",
                "1 <= coins[i] <= 10^6",
                "0 <= amount <= 6.500",
            ],
            hints=[
                "Chiến lược tham lam chọn đồng lớn nhất có thể sai (ví dụ `coins=[1,3,4], amount=6`).",
                "Dùng quy hoạch động `dp[x]` = số xu ít nhất để tạo tổng `x`, khởi tạo `dp[0] = 0`.",
            ],
            samples=[
                ({"coins": [1, 2, 5], "amount": 11}, 3, "11 = 5 + 5 + 1, cần ít nhất 3 đồng xu."),
                ({"coins": [2], "amount": 3}, -1, "Không thể tạo tổng 3 chỉ từ mệnh giá 2."),
                ({"coins": [1], "amount": 0}, 0, "Tổng bằng 0 nên cần 0 đồng xu."),
            ],
        ),
        _problem(
            slug="group-anagrams",
            leetcode_number=49,
            title="Group Anagrams",
            difficulty="medium",
            topics=["Array", "Hash Table", "String", "Sorting"],
            roles=("Frontend Engineer", "Fullstack Engineer", "Backend Engineer", "QA Engineer", "Data Engineer"),
            method_name="groupAnagrams",
            params=["strs"],
            starter=(
                "class Solution:\n"
                "    def groupAnagrams(self, strs: list[str]) -> list[list[str]]:\n"
                "        # Gom các chuỗi là đảo chữ của nhau vào cùng một nhóm\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng chuỗi `strs`, hãy gom các chuỗi là đảo chữ (anagram) của nhau vào "
                "cùng một nhóm. Bạn có thể trả về các nhóm và các phần tử trong mỗi nhóm theo "
                "bất kỳ thứ tự nào."
            ),
            constraints=[
                "1 <= len(strs) <= 1.200",
                "0 <= len(strs[i]) <= 50",
                "strs[i] chỉ gồm các chữ cái tiếng Anh viết thường.",
            ],
            hints=[
                "Hai chuỗi là anagram khi và chỉ khi chuỗi đã sắp xếp ký tự (hoặc tuple đếm 26 chữ cái) giống hệt nhau.",
                "Dùng khóa chuẩn hóa đó làm key của `defaultdict(list)`.",
            ],
            samples=[
                (
                    {"strs": ["eat", "tea", "tan", "ate", "nat", "bat"]},
                    [["ate", "eat", "tea"], ["bat"], ["nat", "tan"]],
                    "Ba nhóm đảo chữ gồm {eat, tea, ate}, {tan, nat} và {bat}.",
                ),
                ({"strs": [""]}, [[""]], "Một chuỗi rỗng tạo thành một nhóm duy nhất."),
                ({"strs": ["a"]}, [["a"]], "Một chuỗi đơn tạo thành một nhóm duy nhất."),
            ],
        ),
        _problem(
            slug="product-of-array-except-self",
            leetcode_number=238,
            title="Product of Array Except Self",
            difficulty="medium",
            topics=["Array", "Prefix Sum"],
            roles=("AI Engineer", "Data Engineer", "Backend Engineer", "Fullstack Engineer"),
            method_name="productExceptSelf",
            params=["nums"],
            starter=(
                "class Solution:\n"
                "    def productExceptSelf(self, nums: list[int]) -> list[int]:\n"
                "        # Trả về mảng answer sao cho answer[i] là tích mọi phần tử trừ nums[i]\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên `nums`, hãy trả về mảng `answer` sao cho `answer[i]` bằng "
                "tích của tất cả các phần tử trong `nums` ngoại trừ `nums[i]`.\n\n"
                "Hãy giải trong `O(n)` thời gian và không sử dụng phép chia (lưu ý mảng có thể "
                "chứa một hoặc nhiều số `0`)."
            ),
            constraints=[
                "2 <= len(nums) <= 2.500",
                "-30 <= nums[i] <= 30",
                "Tích các phần tử luôn nằm trong giới hạn số nguyên 32-bit.",
            ],
            hints=[
                "`answer[i]` bằng tích các phần tử bên trái `i` nhân với tích các phần tử bên phải `i`.",
                "Duyệt 2 lượt (trái → phải tính prefix, phải → trái nhân dồn suffix) ngay trên mảng kết quả.",
            ],
            samples=[
                ({"nums": [1, 2, 3, 4]}, [24, 12, 8, 6], "Tích ngoại trừ chính nó lần lượt là 24, 12, 8, 6."),
                ({"nums": [-1, 1, 0, -3, 3]}, [0, 0, 9, 0, 0], "Chỉ vị trí chứa số 0 có tích các phần tử còn lại khác 0."),
                ({"nums": [0, 0]}, [0, 0], "Có từ hai số 0 trở lên nên mọi phần tử kết quả đều bằng 0."),
            ],
        ),
        _problem(
            slug="container-with-most-water",
            leetcode_number=11,
            title="Container With Most Water",
            difficulty="medium",
            topics=["Array", "Two Pointers", "Greedy"],
            roles=("Frontend Engineer", "Fullstack Engineer", "AI Engineer", "QA Engineer"),
            method_name="maxArea",
            params=["height"],
            starter=(
                "class Solution:\n"
                "    def maxArea(self, height: list[int]) -> int:\n"
                "        # Tìm diện tích chứa nước lớn nhất tạo bởi hai đường thẳng đứng\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên `height` độ dài `n`, biểu diễn `n` đường thẳng đứng có chiều "
                "cao `height[i]` tại tọa độ `i`.\n\n"
                "Hãy tìm hai đường thẳng cùng với trục hoành tạo thành thùng chứa nhiều nước nhất "
                "và trả về diện tích nước tối đa đó (`min(height[i], height[j]) * (j - i)`)."
            ),
            constraints=[
                "2 <= len(height) <= 3.000",
                "0 <= height[i] <= 10^4",
            ],
            hints=[
                "Bắt đầu với hai con trỏ ở hai đầu `left = 0`, `right = n - 1`.",
                "Ở mỗi bước, dịch chuyển con trỏ có chiều cao thấp hơn vào trong vì giữ cột thấp sẽ không thể tăng diện tích khi thu hẹp bề rộng.",
            ],
            samples=[
                ({"height": [1, 8, 6, 2, 5, 4, 8, 3, 7]}, 49, "Cột chỉ số 1 (cao 8) và chỉ số 8 (cao 7) tạo diện tích 7 * 7 = 49."),
                ({"height": [1, 1]}, 1, "Hai cột cao 1 cách nhau 1 tạo diện tích 1."),
                ({"height": [4, 3, 2, 1, 4]}, 16, "Hai cột ở hai đầu cao 4 cách nhau 4 tạo diện tích 16."),
            ],
        ),
        _problem(
            slug="daily-temperatures",
            leetcode_number=739,
            title="Daily Temperatures",
            difficulty="medium",
            topics=["Array", "Stack", "Monotonic Stack"],
            roles=("DevOps Engineer", "Data Engineer", "Backend Engineer", "Frontend Engineer", "QA Engineer"),
            method_name="dailyTemperatures",
            params=["temperatures"],
            starter=(
                "class Solution:\n"
                "    def dailyTemperatures(self, temperatures: list[int]) -> list[int]:\n"
                "        # Trả về số ngày phải chờ để gặp ngày ấm hơn cho từng vị trí\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên `temperatures` biểu diễn nhiệt độ hằng ngày. Hãy trả về mảng "
                "`answer` sao cho `answer[i]` là số ngày bạn phải chờ sau ngày thứ `i` để gặp "
                "một ngày có nhiệt độ cao hơn hẳn (`temperatures[j] > temperatures[i]`).\n\n"
                "Nếu không có ngày nào trong tương lai ấm hơn, đặt `answer[i] = 0`."
            ),
            constraints=[
                "1 <= len(temperatures) <= 2.500",
                "30 <= temperatures[i] <= 100",
            ],
            hints=[
                "Dùng ngăn xếp đơn điệu giảm (monotonic stack) lưu chỉ số những ngày chưa tìm thấy ngày ấm hơn.",
                "Khi gặp ngày `i` ấm hơn đỉnh stack `prev`, cập nhật `answer[prev] = i - prev` và pop khỏi stack.",
            ],
            samples=[
                ({"temperatures": [73, 74, 75, 71, 69, 72, 76, 73]}, [1, 1, 4, 2, 1, 1, 0, 0], "Ngày 0 (73) chờ 1 ngày gặp 74; ngày 2 (75) chờ 4 ngày gặp 76."),
                ({"temperatures": [30, 40, 50, 60]}, [1, 1, 1, 0], "Nhiệt độ tăng dần nên mỗi ngày chỉ cần chờ 1 ngày, trừ ngày cuối."),
                ({"temperatures": [30, 60, 90]}, [1, 1, 0], "Tương tự, ngày cuối không có ngày ấm hơn nên bằng 0."),
            ],
        ),
        _problem(
            slug="subarray-sum-equals-k",
            leetcode_number=560,
            title="Subarray Sum Equals K",
            difficulty="medium",
            topics=["Array", "Hash Table", "Prefix Sum"],
            roles=("Data Engineer", "AI Engineer", "Backend Engineer", "DevOps Engineer", "QA Engineer"),
            method_name="subarraySum",
            params=["nums", "k"],
            starter=(
                "class Solution:\n"
                "    def subarraySum(self, nums: list[int], k: int) -> int:\n"
                "        # Đếm số mảng con liên tiếp có tổng bằng k\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên `nums` (có thể chứa số âm và số `0`) và số nguyên `k`. "
                "Hãy trả về tổng số lượng mảng con liên tiếp khác rỗng có tổng các phần tử đúng bằng `k`."
            ),
            constraints=[
                "1 <= len(nums) <= 2.500",
                "-1.000 <= nums[i] <= 1.000",
                "-10^7 <= k <= 10^7",
            ],
            hints=[
                "Vì mảng có số âm nên không thể dùng cửa sổ trượt thông thường.",
                "Dùng tổng tiền tố `prefix` kết hợp bảng băm đếm số lần xuất hiện của `prefix - k` trước đó (khởi tạo `{0: 1}`).",
            ],
            samples=[
                ({"nums": [1, 1, 1], "k": 2}, 2, "Hai mảng con [1,1] ở vị trí (0..1) và (1..2) có tổng bằng 2."),
                ({"nums": [1, 2, 3], "k": 3}, 2, "Hai mảng con [1,2] và [3] có tổng bằng 3."),
                ({"nums": [1, -1, 0], "k": 0}, 3, "Các mảng con [1,-1], [0], và [1,-1,0] đều có tổng bằng 0."),
            ],
        ),

        # ==================== HARD (8) ====================
        _problem(
            slug="trapping-rain-water",
            leetcode_number=42,
            title="Trapping Rain Water",
            difficulty="hard",
            topics=["Array", "Two Pointers", "Dynamic Programming", "Monotonic Stack"],
            roles=("Backend Engineer", "Frontend Engineer", "Fullstack Engineer", "AI Engineer"),
            method_name="trap",
            params=["height"],
            starter=(
                "class Solution:\n"
                "    def trap(self, height: list[int]) -> int:\n"
                "        # Tính tổng lượng nước mưa giữ lại được\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng `n` số nguyên không âm `height` biểu diễn biểu đồ độ cao địa hình, "
                "trong đó mỗi cột có chiều rộng bằng `1`. Hãy tính tổng lượng nước mưa có thể "
                "được giữ lại sau khi trời mưa."
            ),
            constraints=[
                "1 <= len(height) <= 3.000",
                "0 <= height[i] <= 10^5",
            ],
            hints=[
                "Lượng nước tại cột `i` bằng `max(0, min(max_left[i], max_right[i]) - height[i])`.",
                "Tối ưu bộ nhớ về O(1) bằng kỹ thuật hai con trỏ từ hai đầu mảng.",
            ],
            samples=[
                ({"height": [0, 1, 0, 2, 1, 0, 1, 3, 2, 1, 2, 1]}, 6, "Địa hình giữ lại tổng cộng 6 đơn vị nước mưa."),
                ({"height": [4, 2, 0, 3, 2, 5]}, 9, "Giữa cột đầu (4) và cột cuối (5) giữ được 9 đơn vị nước."),
                ({"height": [3, 0, 2, 0, 4]}, 7, "Các vị trí giữa giữ được 3 + 1 + 3 = 7 đơn vị nước."),
            ],
        ),
        _problem(
            slug="minimum-window-substring",
            leetcode_number=76,
            title="Minimum Window Substring",
            difficulty="hard",
            topics=["Hash Table", "String", "Sliding Window"],
            roles=("Backend Engineer", "Frontend Engineer", "Fullstack Engineer", "QA Engineer", "Data Engineer"),
            method_name="minWindow",
            params=["s", "t"],
            starter=(
                "class Solution:\n"
                "    def minWindow(self, s: str, t: str) -> str:\n"
                "        # Trả về chuỗi con ngắn nhất của s chứa đủ mọi ký tự của t (kể cả trùng lặp)\n"
                "        pass\n"
            ),
            statement=(
                "Cho hai chuỗi `s` và `t` gồm các chữ cái tiếng Anh (phân biệt chữ hoa, chữ thường). "
                "Hãy trả về chuỗi con liên tiếp ngắn nhất của `s` sao cho mọi ký tự trong `t` "
                "(bao gồm cả số lần lặp lại) đều xuất hiện trong chuỗi con này.\n\n"
                "Nếu không tồn tại chuỗi con nào thỏa mãn, trả về chuỗi rỗng `\"\"`."
            ),
            constraints=[
                "1 <= len(s), len(t) <= 3.000",
                "s và t chỉ gồm các chữ cái tiếng Anh viết hoa và viết thường.",
                "Mục tiêu độ phức tạp thời gian: O(len(s) + len(t)).",
            ],
            hints=[
                "Mở rộng `right` cho đến khi cửa sổ chứa đủ mọi ký tự cần thiết trong `t`.",
                "Khi cửa sổ hợp lệ, thu hẹp `left` tối đa để cập nhật độ dài ngắn nhất.",
            ],
            samples=[
                ({"s": "ADOBECODEBANC", "t": "ABC"}, "BANC", 'Chuỗi con ngắn nhất chứa đủ A, B, C là "BANC".'),
                ({"s": "a", "t": "a"}, "a", "Toàn bộ chuỗi s khớp chính xác với t."),
                ({"s": "a", "t": "aa"}, "", 's chỉ có một ký tự "a" nên không đủ chứa "aa".'),
            ],
        ),
        _problem(
            slug="sliding-window-maximum",
            leetcode_number=239,
            title="Sliding Window Maximum",
            difficulty="hard",
            topics=["Array", "Queue", "Sliding Window", "Monotonic Queue"],
            roles=("Data Engineer", "AI Engineer", "DevOps Engineer", "Backend Engineer"),
            method_name="maxSlidingWindow",
            params=["nums", "k"],
            starter=(
                "class Solution:\n"
                "    def maxSlidingWindow(self, nums: list[int], k: int) -> list[int]:\n"
                "        # Trả về danh sách giá trị lớn nhất của mỗi cửa sổ kích thước k\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên `nums` và một cửa sổ trượt kích thước `k` di chuyển từ cực trái "
                "sang cực phải của mảng. Mỗi bước, cửa sổ dịch sang phải 1 vị trí.\n\n"
                "Hãy trả về mảng gồm giá trị lớn nhất của từng cửa sổ trượt."
            ),
            constraints=[
                "1 <= len(nums) <= 2.500",
                "-10^4 <= nums[i] <= 10^4",
                "1 <= k <= len(nums)",
            ],
            hints=[
                "Tìm max từng cửa sổ mất O(n * k), dễ quá thời gian khi k lớn.",
                "Dùng hàng đợi hai đầu đơn điệu giảm (`collections.deque`) lưu chỉ số để đạt O(n).",
            ],
            samples=[
                ({"nums": [1, 3, -1, -3, 5, 3, 6, 7], "k": 3}, [3, 3, 5, 5, 6, 7], "Các cửa sổ độ dài 3 có max lần lượt là 3, 3, 5, 5, 6, 7."),
                ({"nums": [1], "k": 1}, [1], "Chỉ có một cửa sổ [1] với max = 1."),
                ({"nums": [9, 11], "k": 2}, [11], "Cửa sổ [9, 11] có giá trị lớn nhất là 11."),
            ],
        ),
        _problem(
            slug="largest-rectangle-in-histogram",
            leetcode_number=84,
            title="Largest Rectangle in Histogram",
            difficulty="hard",
            topics=["Array", "Stack", "Monotonic Stack"],
            roles=("Frontend Engineer", "Fullstack Engineer", "AI Engineer", "Data Engineer"),
            method_name="largestRectangleArea",
            params=["heights"],
            starter=(
                "class Solution:\n"
                "    def largestRectangleArea(self, heights: list[int]) -> int:\n"
                "        # Tìm diện tích hình chữ nhật lớn nhất trong biểu đồ cột\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên không âm `heights` biểu diễn chiều cao các cột trong biểu đồ "
                "histogram, trong đó mỗi cột có chiều rộng bằng `1`.\n\n"
                "Hãy trả về diện tích của hình chữ nhật lớn nhất có thể vẽ bên trong biểu đồ."
            ),
            constraints=[
                "1 <= len(heights) <= 3.000",
                "0 <= heights[i] <= 10^4",
            ],
            hints=[
                "Với mỗi cột `i`, hình chữ nhật lớn nhất nhận `heights[i]` làm chiều cao sẽ mở rộng sang hai bên cho đến khi gặp cột thấp hơn.",
                "Dùng ngăn xếp đơn điệu tăng (monotonic increasing stack) để tính mọi hình chữ nhật trong O(n).",
            ],
            samples=[
                ({"heights": [2, 1, 5, 6, 2, 3]}, 10, "Hai cột cao 5 và 6 tạo hình chữ nhật 5 * 2 = 10."),
                ({"heights": [2, 4]}, 4, "Cột cao 4 (4*1) hoặc hai cột cao tối thiểu 2 (2*2) đều cho diện tích 4."),
                ({"heights": [0, 9]}, 9, "Cột cao 9 rộng 1 tạo diện tích 9."),
            ],
        ),
        _problem(
            slug="first-missing-positive",
            leetcode_number=41,
            title="First Missing Positive",
            difficulty="hard",
            topics=["Array", "Hash Table"],
            roles=("Backend Engineer", "Data Engineer", "DevOps Engineer", "QA Engineer"),
            method_name="firstMissingPositive",
            params=["nums"],
            starter=(
                "class Solution:\n"
                "    def firstMissingPositive(self, nums: list[int]) -> int:\n"
                "        # Tìm số nguyên dương nhỏ nhất (>= 1) không xuất hiện trong nums\n"
                "        pass\n"
            ),
            statement=(
                "Cho mảng số nguyên chưa sắp xếp `nums`, hãy trả về số nguyên dương nhỏ nhất "
                "(bắt đầu từ `1`) không xuất hiện trong `nums`.\n\n"
                "Hãy hướng tới thuật toán chạy trong `O(n)` thời gian và `O(1)` bộ nhớ phụ."
            ),
            constraints=[
                "1 <= len(nums) <= 3.000",
                "-10^9 <= nums[i] <= 10^9",
            ],
            hints=[
                "Đáp án luôn nằm trong khoảng `[1, len(nums) + 1]`.",
                "Đưa từng giá trị `v` trong `[1, n]` về đúng vị trí `v - 1` bằng hoán đổi tại chỗ (cyclic sort), sau đó tìm chỉ số đầu tiên có `nums[i] != i + 1`.",
            ],
            samples=[
                ({"nums": [1, 2, 0]}, 3, "Đã có 1 và 2 nên số nguyên dương nhỏ nhất bị thiếu là 3."),
                ({"nums": [3, 4, -1, 1]}, 2, "Có 1 nhưng thiếu 2."),
                ({"nums": [7, 8, 9, 11, 12]}, 1, "Số 1 không xuất hiện trong mảng."),
            ],
        ),
        _problem(
            slug="longest-valid-parentheses",
            leetcode_number=32,
            title="Longest Valid Parentheses",
            difficulty="hard",
            topics=["String", "Dynamic Programming", "Stack"],
            roles=("Frontend Engineer", "Fullstack Engineer", "QA Engineer", "DevOps Engineer"),
            method_name="longestValidParentheses",
            params=["s"],
            starter=(
                "class Solution:\n"
                "    def longestValidParentheses(self, s: str) -> int:\n"
                "        # Trả về độ dài chuỗi con liên tiếp dài nhất gồm các ngoặc hợp lệ\n"
                "        pass\n"
            ),
            statement=(
                "Cho chuỗi `s` chỉ gồm hai ký tự `'('` và `')'`. Hãy trả về độ dài của chuỗi con "
                "liên tiếp (substring) dài nhất tạo thành dãy ngoặc hợp lệ."
            ),
            constraints=[
                "0 <= len(s) <= 3.000",
                "s[i] là '(' hoặc ')'.",
            ],
            hints=[
                "Dùng stack lưu chỉ số, khởi tạo bằng `[-1]` làm mốc biên trái.",
                "Gặp `'('` đẩy chỉ số vào stack; gặp `')'` pop ra: nếu stack rỗng thì đẩy chỉ số hiện tại làm mốc mới, ngược lại cập nhật `i - stack[-1]`.",
            ],
            samples=[
                ({"s": "(()"}, 2, 'Chuỗi con ngoặc hợp lệ dài nhất là "()", độ dài 2.'),
                ({"s": ")()())"}, 4, 'Chuỗi con hợp lệ dài nhất là "()()", độ dài 4.'),
                ({"s": ""}, 0, "Chuỗi rỗng có độ dài hợp lệ bằng 0."),
            ],
        ),
        _problem(
            slug="median-of-two-sorted-arrays",
            leetcode_number=4,
            title="Median of Two Sorted Arrays",
            difficulty="hard",
            topics=["Array", "Binary Search", "Divide and Conquer"],
            roles=("AI Engineer", "Data Engineer", "Backend Engineer", "Fullstack Engineer"),
            method_name="findMedianSortedArrays",
            params=["nums1", "nums2"],
            starter=(
                "class Solution:\n"
                "    def findMedianSortedArrays(self, nums1: list[int], nums2: list[int]) -> float:\n"
                "        # Tìm trung vị (median) của hai mảng đã sắp xếp trong O(log(m + n))\n"
                "        pass\n"
            ),
            statement=(
                "Cho hai mảng số nguyên đã sắp xếp không giảm `nums1` (độ dài `m`) và `nums2` "
                "(độ dài `n`). Hãy trả về giá trị trung vị (median) của hai mảng khi gộp lại.\n\n"
                "Thuật toán tối ưu đạt độ phức tạp `O(log(min(m, n)))`. Sai số dấu phẩy động "
                "cho phép đến `10^-5`."
            ),
            constraints=[
                "0 <= len(nums1), len(nums2) <= 2.000",
                "1 <= len(nums1) + len(nums2) <= 4.000",
                "-10^6 <= nums1[i], nums2[i] <= 10^6",
            ],
            hints=[
                "Tìm kiếm nhị phân điểm cắt `i` trên mảng ngắn hơn sao cho nửa trái có đúng `(m + n + 1) // 2` phần tử.",
                "Điểm cắt đúng khi `max_left_1 <= min_right_2` và `max_left_2 <= min_right_1`.",
            ],
            samples=[
                ({"nums1": [1, 3], "nums2": [2]}, 2.0, "Mảng gộp [1, 2, 3] có trung vị là 2.0."),
                ({"nums1": [1, 2], "nums2": [3, 4]}, 2.5, "Mảng gộp [1, 2, 3, 4] có trung vị là (2 + 3) / 2 = 2.5."),
                ({"nums1": [], "nums2": [1]}, 1.0, "Một mảng rỗng nên trung vị là phần tử duy nhất 1.0."),
            ],
        ),
        _problem(
            slug="maximum-profit-in-job-scheduling",
            leetcode_number=1235,
            title="Maximum Profit in Job Scheduling",
            difficulty="hard",
            topics=["Array", "Binary Search", "Dynamic Programming", "Sorting"],
            roles=("Backend Engineer", "DevOps Engineer", "Data Engineer", "AI Engineer", "QA Engineer"),
            method_name="jobScheduling",
            params=["startTime", "endTime", "profit"],
            starter=(
                "class Solution:\n"
                "    def jobScheduling(self, startTime: list[int], endTime: list[int], profit: list[int]) -> int:\n"
                "        # Chọn tập công việc không chồng chéo có tổng lợi nhuận lớn nhất\n"
                "        pass\n"
            ),
            statement=(
                "Có `n` công việc trong đó công việc thứ `i` diễn ra trong khoảng thời gian "
                "`[startTime[i], endTime[i]]` và mang lại lợi nhuận `profit[i]`.\n\n"
                "Hãy trả về tổng lợi nhuận lớn nhất có thể đạt được sao cho không có hai công việc "
                "nào được chọn bị chồng chéo thời gian. Một công việc kết thúc tại thời điểm `X` "
                "có thể nối tiếp ngay bằng công việc bắt đầu tại thời điểm `X`."
            ),
            constraints=[
                "1 <= len(startTime) == len(endTime) == len(profit) <= 2.000",
                "1 <= startTime[i] < endTime[i] <= 10^9",
                "1 <= profit[i] <= 10^4",
            ],
            hints=[
                "Sắp xếp các công việc tăng dần theo `endTime`.",
                "Với mỗi công việc `i`, dùng tìm kiếm nhị phân (`bisect_right`) tìm công việc tương thích gần nhất kết thúc <= `startTime[i]` và cập nhật `dp[i + 1] = max(dp[i], dp[prev] + profit[i])`.",
            ],
            samples=[
                ({"startTime": [1, 2, 3, 3], "endTime": [3, 4, 5, 6], "profit": [50, 10, 40, 70]}, 120, "Chọn công việc [1,3] (50) và [3,6] (70) được tổng 120."),
                ({"startTime": [1, 2, 3, 4, 6], "endTime": [3, 5, 10, 6, 9], "profit": [20, 20, 100, 70, 60]}, 150, "Chọn [1,3] (20), [4,6] (70), [6,9] (60) được tổng 150."),
                ({"startTime": [1, 1, 1], "endTime": [2, 3, 4], "profit": [5, 6, 4]}, 6, "Cả ba công việc đều chồng nhau nên chọn lợi nhuận lớn nhất là 6."),
            ],
        ),
    )
}

PROBLEM_ORDER = list(PROBLEMS.keys())

REFERENCES = {
    "two-sum": lambda d: _two_sum(d["nums"], d["target"]),
    "valid-parentheses": lambda d: _valid_parentheses(d["s"]),
    "best-time-to-buy-and-sell-stock": lambda d: _max_profit(d["prices"]),
    "valid-anagram": lambda d: _valid_anagram(d["s"], d["t"]),
    "binary-search": lambda d: _binary_search(d["nums"], d["target"]),
    "contains-duplicate": lambda d: _contains_duplicate(d["nums"]),
    "valid-palindrome": lambda d: _valid_palindrome(d["s"]),
    "majority-element": lambda d: _majority_element(d["nums"]),
    "longest-substring-without-repeating-characters": lambda d: _longest_substring(d["s"]),
    "merge-intervals": lambda d: _merge_intervals(d["intervals"]),
    "coin-change": lambda d: _coin_change(d["coins"], d["amount"]),
    "group-anagrams": lambda d: _group_anagrams(d["strs"]),
    "product-of-array-except-self": lambda d: _product_except_self(d["nums"]),
    "container-with-most-water": lambda d: _max_area(d["height"]),
    "daily-temperatures": lambda d: _daily_temperatures(d["temperatures"]),
    "subarray-sum-equals-k": lambda d: _subarray_sum(d["nums"], d["k"]),
    "trapping-rain-water": lambda d: _trap_rain_water(d["height"]),
    "minimum-window-substring": lambda d: _min_window(d["s"], d["t"]),
    "sliding-window-maximum": lambda d: _max_sliding_window(d["nums"], d["k"]),
    "largest-rectangle-in-histogram": lambda d: _largest_rectangle_area(d["heights"]),
    "first-missing-positive": lambda d: _first_missing_positive(d["nums"]),
    "longest-valid-parentheses": lambda d: _longest_valid_parentheses(d["s"]),
    "median-of-two-sorted-arrays": lambda d: _find_median_sorted_arrays(d["nums1"], d["nums2"]),
    "maximum-profit-in-job-scheduling": lambda d: _job_scheduling(
        d["startTime"], d["endTime"], d["profit"]
    ),
}

COMPARATORS = {
    "two-sum": _check_two_sum,
    "valid-parentheses": _check_bool,
    "best-time-to-buy-and-sell-stock": _check_int,
    "valid-anagram": _check_bool,
    "binary-search": _check_int,
    "contains-duplicate": _check_bool,
    "valid-palindrome": _check_bool,
    "majority-element": _check_int,
    "longest-substring-without-repeating-characters": _check_int,
    "merge-intervals": _check_merge_intervals,
    "coin-change": _check_int,
    "group-anagrams": _check_group_anagrams,
    "product-of-array-except-self": _check_int_list,
    "container-with-most-water": _check_int,
    "daily-temperatures": _check_int_list,
    "subarray-sum-equals-k": _check_int,
    "trapping-rain-water": _check_int,
    "minimum-window-substring": _check_min_window,
    "sliding-window-maximum": _check_int_list,
    "largest-rectangle-in-histogram": _check_int,
    "first-missing-positive": _check_int,
    "longest-valid-parentheses": _check_int,
    "median-of-two-sorted-arrays": _check_float,
    "maximum-profit-in-job-scheduling": _check_int,
}


def check_answer(slug, actual, expected, case_input):
    return COMPARATORS[slug](actual, expected, case_input)


def evaluate_reference(slug, case_input):
    return REFERENCES[slug](case_input)


# ---------------------------------------------------------------------------
# Deterministic 25-private-testcase generators per problem
# ---------------------------------------------------------------------------

def _make_balanced_brackets(length, rng, include_all=True):
    pairs = [("(", ")"), ("[", "]"), ("{", "}")] if include_all else [("(", ")")]
    stack = []
    out = []
    half = length // 2
    opened = 0
    while len(out) < length:
        remaining = length - len(out)
        if not stack or (opened < half and remaining > len(stack) and rng.random() < 0.55):
            o, c = rng.choice(pairs)
            out.append(o)
            stack.append(c)
            opened += 1
        else:
            out.append(stack.pop())
    return "".join(out)


def _private_two_sum(index, rng):
    fixed = [
        {"nums": [-1, -2, -3, -4, -5], "target": -8},
        {"nums": [0, 4, 3, 0], "target": 0},
        {"nums": [-3, 4, 3, 90], "target": 0},
        {"nums": [1000000000, -1000000000], "target": 0},
        {"nums": [1, 5, 5, 11], "target": 10},
        {"nums": [-10, 7, 19, 15], "target": 9},
        {"nums": [2, 5, 5, 11], "target": 10},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 20, 35, 50, 75, 100, 150, 220, 300, 400, 550, 700, 900, 1200, 1600, 2000, 2500, 3000]
    n = sizes[index - len(fixed)]
    values = rng.sample(range(-500_000, 500_000), n)
    i, j = (n - 2, n - 1) if index >= 20 else rng.sample(range(n), 2)
    return {"nums": values, "target": values[i] + values[j]}


def _private_valid_parentheses(index, rng):
    fixed = [
        {"s": "("},
        {"s": "]"},
        {"s": "([)]"},
        {"s": "{[]}"},
        {"s": "((("},
        {"s": ")))"},
        {"s": "()("},
        {"s": "[{()}]()"},
        {"s": "[({])}"},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [10, 20, 40, 80, 120, 200, 300, 500, 750, 1000, 1200, 1500, 2000, 2400, 2800, 3000]
    n = sizes[index - len(fixed)]
    if index == 22:
        half = n // 2
        return {"s": "(" * half + ")" * half}
    if index == 23:
        half = n // 2
        return {"s": "(" * half + ")" * (half - 1) + "]"}
    s = _make_balanced_brackets(n, rng)
    if index % 2 == 1:
        pos = rng.randrange(len(s))
        flip = {"(": "[", "[": "{", "{": "(", ")": "]", "]": "}", "}": ")"}
        s = s[:pos] + flip[s[pos]] + s[pos + 1 :]
    return {"s": s}


def _private_max_profit(index, rng):
    fixed = [
        {"prices": [5]},
        {"prices": [1, 2]},
        {"prices": [2, 1]},
        {"prices": [3, 3, 3, 3]},
        {"prices": [2, 10, 1, 3]},
        {"prices": [3, 2, 6, 5, 0, 3]},
        {"prices": [1, 2, 4, 2, 5, 7, 2, 4, 9, 0]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 25, 40, 60, 90, 130, 200, 300, 450, 600, 800, 1000, 1300, 1600, 2000, 2300, 2600, 3000]
    n = sizes[index - len(fixed)]
    mode = index % 5
    if mode == 0:
        prices = list(range(n, 0, -1))
    elif mode == 1:
        prices = list(range(n))
    elif mode == 2:
        prices = [5000] * n
        prices[n // 3] = 100
        prices[2 * n // 3] = 99999
    else:
        prices = [rng.randint(0, 100_000) for _ in range(n)]
    return {"prices": prices}


def _private_valid_anagram(index, rng):
    fixed = [
        {"s": "a", "t": "a"},
        {"s": "a", "t": "b"},
        {"s": "ab", "t": "a"},
        {"s": "listen", "t": "silent"},
        {"s": "triangle", "t": "integral"},
        {"s": "aabbcc", "t": "abcabc"},
        {"s": "aabbcc", "t": "aabbcx"},
        {"s": "zzzzz", "t": "zzzz"},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 24, 40, 65, 100, 160, 250, 400, 600, 850, 1100, 1400, 1800, 2100, 2400, 2700, 3000]
    n = sizes[index - len(fixed)]
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    chars = [rng.choice(alphabet) for _ in range(n)]
    shuffled = list(chars)
    rng.shuffle(shuffled)
    if index % 2 == 1:
        pos = rng.randrange(n)
        shuffled[pos] = "b" if shuffled[pos] == "a" else "a"
    return {"s": "".join(chars), "t": "".join(shuffled)}


def _private_binary_search(index, rng):
    fixed = [
        {"nums": [5], "target": -5},
        {"nums": [-10, -3, 0, 5, 9], "target": -10},
        {"nums": [-10, -3, 0, 5, 9], "target": 9},
        {"nums": [-10, -3, 0, 5, 9], "target": -11},
        {"nums": [-10, -3, 0, 5, 9], "target": 10},
        {"nums": [1, 3], "target": 3},
        {"nums": [1, 3], "target": 2},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [10, 20, 35, 60, 100, 150, 230, 340, 500, 700, 950, 1200, 1500, 1800, 2100, 2400, 2700, 3000]
    n = sizes[index - len(fixed)]
    nums = sorted(rng.sample(range(-90_000, 90_000), n))
    mode = index % 4
    if mode == 0:
        target = nums[0]
    elif mode == 1:
        target = nums[-1]
    elif mode == 2:
        target = nums[rng.randrange(n)]
    else:
        target = nums[n // 2] + 1
        while target in set(nums):
            target += 1
    return {"nums": nums, "target": target}


def _private_contains_duplicate(index, rng):
    fixed = [
        {"nums": [0]},
        {"nums": [1, 1]},
        {"nums": [1, 2]},
        {"nums": [-1000000000, 1000000000, -1000000000]},
        {"nums": [0, 4, 5, 0, 3, 6]},
        {"nums": [-5, -4, -3, -2, -1]},
        {"nums": [99, 98, 97, 96, 99]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 25, 45, 75, 110, 170, 260, 380, 520, 700, 900, 1150, 1450, 1750, 2100, 2400, 2700, 3000]
    n = sizes[index - len(fixed)]
    values = rng.sample(range(-500_000, 500_000), n)
    if index % 2 == 0:
        values[-1] = values[n - 2] if index >= 20 else values[rng.randrange(n - 1)]
    return {"nums": values}


def _private_valid_palindrome(index, rng):
    fixed = [
        {"s": "a"},
        {"s": "0P"},
        {"s": ".,;!?"},
        {"s": "ab_a"},
        {"s": "12321"},
        {"s": "123421"},
        {"s": "No 'x' in Nixon"},
        {"s": "Was it a car or a cat I saw?"},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 24, 42, 70, 110, 170, 260, 400, 600, 850, 1100, 1400, 1700, 2000, 2300, 2600, 2900]
    n = sizes[index - len(fixed)]
    chars_pool = "abcdefghijklmnopqrstuvwxyz0123456789"
    half = [rng.choice(chars_pool) for _ in range(n // 2)]
    core = half + ([rng.choice(chars_pool)] if n % 2 else []) + list(reversed(half))
    if index % 2 == 1:
        pos = max(0, len(core) // 2 - 2)
        core[pos] = "z" if core[pos] != "z" else "a"
    # Inject random case & punctuation noise
    out = []
    for ch in core:
        if rng.random() < 0.12 and len(out) < 2990:
            out.append(rng.choice(" ,.:;-!"))
        out.append(ch.upper() if rng.random() < 0.3 else ch)
    return {"s": "".join(out[:3000])}


def _private_majority_element(index, rng):
    fixed = [
        {"nums": [6, 5, 5]},
        {"nums": [-1, -1, 214748364]},
        {"nums": [8, 8, 7, 7, 7]},
        {"nums": [0, 0, 0, 0]},
        {"nums": [10, 9, 9, 9, 10]},
        {"nums": [4, 5, 4]},
        {"nums": [1, 2, 1, 2, 1, 2, 1]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [11, 25, 45, 75, 111, 175, 261, 381, 521, 701, 901, 1151, 1451, 1751, 2101, 2401, 2701, 2999]
    n = sizes[index - len(fixed)]
    major = rng.randint(-100_000, 100_000)
    maj_count = n // 2 + 1 + rng.randint(0, n // 4)
    maj_count = min(n, maj_count)
    others = [rng.randint(-100_000, 100_000) for _ in range(n - maj_count)]
    values = [major] * maj_count + others
    rng.shuffle(values)
    return {"nums": values}


def _private_longest_substring(index, rng):
    fixed = [
        {"s": ""},
        {"s": " "},
        {"s": "au"},
        {"s": "dvdf"},
        {"s": "abba"},
        {"s": "tmmzuxt"},
        {"s": "anviaj"},
        {"s": "aabaab!bb"},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [15, 30, 50, 80, 120, 180, 260, 400, 600, 850, 1100, 1400, 1800, 2100, 2400, 2700, 3000]
    n = sizes[index - len(fixed)]
    alphabet_small = "abcdef"
    alphabet_full = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_=+ "
    if index == 20:
        return {"s": alphabet_full[: min(n, len(alphabet_full))]}
    if index % 3 == 0:
        return {"s": "".join(rng.choice(alphabet_small) for _ in range(n))}
    if index % 3 == 1:
        chunk = list(alphabet_full[:40])
        rng.shuffle(chunk)
        block = "".join(chunk)
        return {"s": (block * ((n // len(block)) + 1))[:n]}
    return {"s": "".join(rng.choice(alphabet_full) for _ in range(n))}


def _private_merge_intervals(index, rng):
    fixed = [
        {"intervals": [[1, 1]]},
        {"intervals": [[0, 0], [0, 0]]},
        {"intervals": [[1, 10], [2, 3], [4, 5], [6, 7]]},
        {"intervals": [[2, 3], [4, 5], [6, 7], [8, 9], [1, 10]]},
        {"intervals": [[1, 4], [0, 4]]},
        {"intervals": [[1, 4], [0, 0]]},
        {"intervals": [[1, 4], [2, 3]]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [10, 20, 35, 50, 80, 120, 180, 250, 350, 500, 700, 900, 1100, 1400, 1700, 2000, 2250, 2500]
    n = sizes[index - len(fixed)]
    mode = index % 4
    intervals = []
    if mode == 0:
        for i in range(n):
            intervals.append([i * 3, i * 3 + 1])
    elif mode == 1:
        for i in range(n):
            intervals.append([i * 2, i * 2 + 2])
    elif mode == 2:
        for _ in range(n):
            start = rng.randint(0, max(1, n // 2))
            end = start + rng.randint(0, 15)
            intervals.append([start, end])
    else:
        for _ in range(n):
            start = rng.randint(0, 50_000)
            end = min(100_000, start + rng.randint(0, 300))
            intervals.append([start, end])
    rng.shuffle(intervals)
    return {"intervals": intervals}


def _private_coin_change(index, rng):
    fixed = [
        {"coins": [1, 3, 4], "amount": 6},
        {"coins": [186, 419, 83, 408], "amount": 6249},
        {"coins": [2, 5, 10, 1], "amount": 27},
        {"coins": [2, 4, 6], "amount": 11},
        {"coins": [5, 10], "amount": 3},
        {"coins": [7], "amount": 49},
        {"coins": [7], "amount": 50},
        {"coins": [1, 6, 7, 9, 11], "amount": 13},
        {"coins": [1, 214748], "amount": 2},
        {"coins": [3, 7, 405, 436], "amount": 1500},
    ]
    if index < len(fixed):
        return fixed[index]
    amounts = [15, 37, 63, 99, 150, 240, 380, 550, 800, 1100, 1500, 2000, 2600, 3500, 5000]
    amount = amounts[index - len(fixed)]
    num_coins = rng.randint(3, 8)
    if index % 4 == 0:
        coins = sorted(rng.sample(range(2, 100, 2), num_coins))
        if amount % 2 == 0:
            amount += 1
    else:
        coins = sorted(rng.sample(range(1, min(amount + 10, 250)), num_coins))
    return {"coins": coins, "amount": amount}


def _private_group_anagrams(index, rng):
    fixed = [
        {"strs": ["", ""]},
        {"strs": ["a", "a"]},
        {"strs": ["ab", "ba", "abc", "cba", "bca"]},
        {"strs": ["cab", "tin", "pew", "duh", "may", "ill", "buy", "bar", "max", "doc"]},
        {"strs": ["bdddddddddd", "bbbbbbbbbbc"]},
        {"strs": ["listen", "silent", "enlist", "google", "gogole"]},
        {"strs": ["", "b", ""]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 24, 40, 65, 90, 130, 180, 240, 320, 420, 520, 640, 760, 880, 980, 1050, 1120, 1200]
    n = sizes[index - len(fixed)]
    alphabet = "abcdefghijklm"
    num_roots = max(3, n // 8)
    roots = ["".join(rng.choice(alphabet) for _ in range(rng.randint(3, 10))) for _ in range(num_roots)]
    words = []
    for _ in range(n):
        base = list(rng.choice(roots))
        rng.shuffle(base)
        words.append("".join(base))
    return {"strs": words}


def _private_product_except_self(index, rng):
    fixed = [
        {"nums": [1, 0]},
        {"nums": [-1, -1]},
        {"nums": [2, 3, 4, 5]},
        {"nums": [-2, 3, -4, 5]},
        {"nums": [0, 2, 3, 4]},
        {"nums": [2, 0, 4, 0]},
        {"nums": [1, -1, 1, -1, 1]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [10, 20, 35, 60, 90, 140, 210, 320, 450, 620, 800, 1000, 1250, 1500, 1750, 2000, 2250, 2500]
    n = sizes[index - len(fixed)]
    # Keep product safely inside 32-bit int range as specified by LeetCode #238.
    nums = [rng.choice((-1, 1)) for _ in range(n)]
    for pos in rng.sample(range(n), min(n, 8)):
        nums[pos] = rng.choice((-3, -2, 2, 3))
    if index % 5 == 0:
        nums[rng.randrange(n)] = 0
    elif index % 5 == 1:
        for pos in rng.sample(range(n), 2):
            nums[pos] = 0
    return {"nums": nums}


def _private_max_area(index, rng):
    fixed = [
        {"height": [0, 0]},
        {"height": [0, 5]},
        {"height": [1, 2, 1]},
        {"height": [1, 2, 4, 3]},
        {"height": [2, 3, 10, 5, 7, 8, 9]},
        {"height": [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]},
        {"height": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 25, 45, 75, 115, 170, 250, 360, 500, 700, 920, 1180, 1480, 1800, 2100, 2400, 2700, 3000]
    n = sizes[index - len(fixed)]
    mode = index % 4
    if mode == 0:
        height = [rng.randint(1, 50) for _ in range(n)]
        height[n // 2] = 10_000
        height[n // 2 + 1] = 10_000
    elif mode == 1:
        height = [i % 1000 for i in range(n)]
    else:
        height = [rng.randint(0, 10_000) for _ in range(n)]
    return {"height": height}


def _private_daily_temperatures(index, rng):
    fixed = [
        {"temperatures": [70]},
        {"temperatures": [80, 80, 80]},
        {"temperatures": [90, 80, 70, 60, 50]},
        {"temperatures": [50, 49, 48, 47, 100]},
        {"temperatures": [55, 38, 53, 81, 61, 93, 97, 32, 43, 78]},
        {"temperatures": [89, 62, 70, 58, 47, 47, 46, 76, 100, 70]},
        {"temperatures": [30, 30, 31]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 25, 45, 75, 115, 170, 250, 360, 500, 680, 880, 1100, 1350, 1600, 1850, 2050, 2250, 2500]
    n = sizes[index - len(fixed)]
    mode = index % 4
    if mode == 0:
        # Strictly decreasing then spike at end: worst-case for O(n^2)
        temps = [100 - (i * 69) // n for i in range(n - 1)] + [100]
    elif mode == 1:
        temps = [30 + (i % 71) for i in range(n)]
    elif mode == 2:
        temps = [65] * n
    else:
        temps = [rng.randint(30, 100) for _ in range(n)]
    return {"temperatures": temps}


def _private_subarray_sum(index, rng):
    fixed = [
        {"nums": [1], "k": 1},
        {"nums": [1], "k": 0},
        {"nums": [0, 0, 0, 0, 0], "k": 0},
        {"nums": [-1, -1, 1], "k": 0},
        {"nums": [3, 4, 7, 2, -3, 1, 4, 2], "k": 7},
        {"nums": [1, -1, 1, -1, 1, -1], "k": 0},
        {"nums": [-5, 5, -5, 5], "k": -5},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 25, 45, 75, 115, 170, 250, 360, 500, 680, 880, 1100, 1350, 1600, 1850, 2050, 2250, 2500]
    n = sizes[index - len(fixed)]
    mode = index % 4
    if mode == 0:
        nums = [0] * n
        k = 0
    elif mode == 1:
        nums = [1 if i % 2 == 0 else -1 for i in range(n)]
        k = 0
    elif mode == 2:
        nums = [rng.randint(-10, 10) for _ in range(n)]
        k = rng.randint(-15, 15)
    else:
        nums = [rng.randint(-500, 500) for _ in range(n)]
        k = rng.randint(-1000, 1000)
    return {"nums": nums, "k": k}


def _private_trap_rain_water(index, rng):
    fixed = [
        {"height": [0]},
        {"height": [5, 2]},
        {"height": [0, 0, 0, 0]},
        {"height": [1, 2, 3, 4, 5]},
        {"height": [5, 4, 3, 2, 1]},
        {"height": [5, 0, 5]},
        {"height": [1, 7, 5]},
        {"height": [5, 2, 1, 2, 1, 5]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 25, 45, 70, 110, 160, 240, 350, 500, 700, 950, 1200, 1500, 1800, 2200, 2600, 3000]
    n = sizes[index - len(fixed)]
    mode = index % 5
    if mode == 0:
        mid = n // 2
        height = [abs(i - mid) * 10 for i in range(n)]
    elif mode == 1:
        mid = n // 2
        height = [mid - abs(i - mid) for i in range(n)]
    elif mode == 2:
        height = [1000 if i % 2 == 0 else 0 for i in range(n)]
    else:
        height = [rng.randint(0, 100_000) for _ in range(n)]
    return {"height": height}


def _private_min_window(index, rng):
    fixed = [
        {"s": "ab", "t": "a"},
        {"s": "ab", "t": "b"},
        {"s": "abc", "t": "cba"},
        {"s": "aa", "t": "aa"},
        {"s": "aAbBcC", "t": "ABC"},
        {"s": "aAbBcC", "t": "aBc"},
        {"s": "bba", "t": "ab"},
        {"s": "cabwefgewcwaefgcf", "t": "cae"},
        {"s": "aaaaaaaaaaaabbbbbcdd", "t": "abcdd"},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [20, 40, 70, 110, 160, 240, 360, 500, 700, 950, 1200, 1600, 2000, 2400, 2700, 3000]
    n = sizes[index - len(fixed)]
    upper = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    lower = "abcdefghijklmnopqrstuvwxyz"
    if index % 4 == 0:
        s = "".join(rng.choice(upper[:15]) for _ in range(n))
        t = "XYZ" + "".join(rng.choice(upper[:15]) for _ in range(3))
        return {"s": s, "t": t}
    bg = lower[:12] + upper[:12]
    s_chars = [rng.choice(bg) for _ in range(n)]
    t_len = min(max(3, n // 40), 25)
    t_chars = [rng.choice(bg) for _ in range(t_len)]
    insert_pos = rng.randrange(0, max(1, n - t_len))
    s_chars[insert_pos : insert_pos + t_len] = t_chars
    rng.shuffle(t_chars)
    return {"s": "".join(s_chars), "t": "".join(t_chars)}


def _private_max_sliding_window(index, rng):
    fixed = [
        {"nums": [1, -1], "k": 1},
        {"nums": [7, 2, 4], "k": 2},
        {"nums": [1, 3, 1, 2, 0, 5], "k": 3},
        {"nums": [-7, -8, 7, 5, 7, 1, 6, 0], "k": 4},
        {"nums": [4, 4, 4, 4, 4], "k": 3},
        {"nums": [10, 9, 8, 7, 6, 5, 4, 3, 2, 1], "k": 4},
        {"nums": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], "k": 4},
    ]
    if index < len(fixed):
        return fixed[index]
    specs = [
        (15, 3), (25, 5), (40, 8), (60, 1), (80, 80), (120, 25),
        (180, 40), (250, 50), (350, 75), (500, 100), (700, 150), (900, 200),
        (1200, 250), (1500, 300), (1800, 400), (2000, 500), (2200, 500), (2500, 500),
    ]
    n, k = specs[index - len(fixed)]
    mode = index % 4
    if mode == 0:
        nums = [10000 - i for i in range(n)]
    elif mode == 1:
        nums = [-10000 + i for i in range(n)]
    elif mode == 2:
        nums = [rng.randint(-50, 50) for _ in range(n)]
    else:
        nums = [rng.randint(-10_000, 10_000) for _ in range(n)]
    return {"nums": nums, "k": k}


def _private_largest_rectangle(index, rng):
    fixed = [
        {"heights": [0]},
        {"heights": [5]},
        {"heights": [0, 0, 0, 0]},
        {"heights": [1, 2, 3, 4, 5]},
        {"heights": [5, 4, 3, 2, 1]},
        {"heights": [4, 2, 0, 3, 2, 5]},
        {"heights": [2, 1, 2]},
        {"heights": [6, 2, 5, 4, 5, 1, 6]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 25, 45, 70, 110, 160, 240, 350, 500, 700, 950, 1200, 1500, 1800, 2200, 2600, 3000]
    n = sizes[index - len(fixed)]
    mode = index % 4
    if mode == 0:
        heights = list(range(1, n + 1))
    elif mode == 1:
        heights = list(range(n, 0, -1))
    elif mode == 2:
        heights = [500] * n
        heights[n // 2] = 0
    else:
        heights = [rng.randint(0, 10_000) for _ in range(n)]
    return {"heights": heights}


def _private_first_missing_positive(index, rng):
    fixed = [
        {"nums": [1]},
        {"nums": [2]},
        {"nums": [-1, -2, -3]},
        {"nums": [1, 1]},
        {"nums": [1, 2, 3, 4, 5]},
        {"nums": [5, 4, 3, 2, 1]},
        {"nums": [2, 1]},
        {"nums": [1, 1000000000]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 25, 45, 75, 115, 175, 260, 380, 520, 700, 950, 1200, 1500, 1800, 2200, 2600, 3000]
    n = sizes[index - len(fixed)]
    mode = index % 4
    if mode == 0:
        # Full 1..n shuffled -> answer is n + 1
        nums = list(range(1, n + 1))
        rng.shuffle(nums)
    elif mode == 1:
        # Missing a single number in the middle
        missing = rng.randint(2, n)
        nums = [x for x in range(1, n + 2) if x != missing][:n]
        rng.shuffle(nums)
    elif mode == 2:
        nums = [rng.randint(-50, 50) for _ in range(n)]
    else:
        nums = [rng.randint(-1000, n + 500) for _ in range(n)]
    return {"nums": nums}


def _private_longest_valid_parentheses(index, rng):
    fixed = [
        {"s": "("},
        {"s": ")"},
        {"s": "()"},
        {"s": "()(()"},
        {"s": "(()()"},
        {"s": "()(()()"},
        {"s": "((((((("},
        {"s": ")))))))"},
        {"s": "(()(((()"},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [12, 24, 44, 72, 110, 170, 260, 380, 540, 750, 1000, 1300, 1650, 2000, 2500, 3000]
    n = sizes[index - len(fixed)]
    if index == 22:
        half = n // 2
        return {"s": "(" * half + ")" * half}
    if index % 3 == 0:
        # Two valid chunks broken by a single ')'
        a = _make_balanced_brackets((n // 3) * 2, rng, include_all=False)
        b = _make_balanced_brackets(max(2, ((n - len(a) - 1) // 2) * 2), rng, include_all=False)
        return {"s": (a + ")" + b)[:n]}
    return {"s": "".join(rng.choice("()") for _ in range(n))}


def _private_median_two_sorted(index, rng):
    fixed = [
        {"nums1": [0, 0], "nums2": [0, 0]},
        {"nums1": [2], "nums2": []},
        {"nums1": [1, 2, 3], "nums2": [4, 5, 6]},
        {"nums1": [4, 5, 6], "nums2": [1, 2, 3]},
        {"nums1": [-5, -3, -1], "nums2": [-4, -2, 0]},
        {"nums1": [1, 3, 8, 9, 15], "nums2": [7, 11, 18, 19, 21, 25]},
        {"nums1": [1, 2], "nums2": [-1, 3]},
    ]
    if index < len(fixed):
        return fixed[index]
    specs = [
        (5, 6), (10, 0), (0, 15), (20, 25), (40, 40), (60, 85),
        (100, 120), (160, 160), (240, 300), (350, 400), (500, 500), (650, 750),
        (850, 900), (1000, 1100), (1250, 1250), (1500, 1600), (1800, 1900), (2000, 2000),
    ]
    m, n = specs[index - len(fixed)]
    a = sorted(rng.randint(-1_000_000, 1_000_000) for _ in range(m))
    b = sorted(rng.randint(-1_000_000, 1_000_000) for _ in range(n))
    return {"nums1": a, "nums2": b}


def _private_job_scheduling(index, rng):
    fixed = [
        {"startTime": [1], "endTime": [2], "profit": [50]},
        {"startTime": [1, 3, 5], "endTime": [3, 5, 7], "profit": [10, 20, 30]},
        {"startTime": [1, 2, 3], "endTime": [10, 10, 10], "profit": [50, 90, 70]},
        {"startTime": [4, 2, 4, 8, 2], "endTime": [5, 5, 5, 10, 8], "profit": [1, 2, 8, 10, 4]},
        {"startTime": [6, 15, 7, 11, 1, 3, 16, 2], "endTime": [19, 18, 19, 16, 10, 8, 19, 8], "profit": [2, 9, 1, 19, 5, 7, 3, 19]},
        {"startTime": [1, 100000000], "endTime": [100000000, 1000000000], "profit": [5000, 5000]},
        {"startTime": [1, 2, 2, 3], "endTime": [2, 5, 3, 4], "profit": [10, 100, 20, 30]},
    ]
    if index < len(fixed):
        return fixed[index]
    sizes = [10, 20, 35, 55, 85, 120, 175, 240, 330, 440, 580, 740, 920, 1100, 1300, 1550, 1800, 2000]
    n = sizes[index - len(fixed)]
    starts, ends, profits = [], [], []
    for i in range(n):
        if index % 3 == 0:
            s = i * 5 + 1
            e = s + rng.randint(2, 15)
        else:
            s = rng.randint(1, n * 4)
            e = s + rng.randint(1, max(5, n // 2))
        starts.append(s)
        ends.append(e)
        profits.append(rng.randint(1, 10_000))
    order = list(range(n))
    rng.shuffle(order)
    return {
        "startTime": [starts[i] for i in order],
        "endTime": [ends[i] for i in order],
        "profit": [profits[i] for i in order],
    }


_GENERATORS = {
    "two-sum": _private_two_sum,
    "valid-parentheses": _private_valid_parentheses,
    "best-time-to-buy-and-sell-stock": _private_max_profit,
    "valid-anagram": _private_valid_anagram,
    "binary-search": _private_binary_search,
    "contains-duplicate": _private_contains_duplicate,
    "valid-palindrome": _private_valid_palindrome,
    "majority-element": _private_majority_element,
    "longest-substring-without-repeating-characters": _private_longest_substring,
    "merge-intervals": _private_merge_intervals,
    "coin-change": _private_coin_change,
    "group-anagrams": _private_group_anagrams,
    "product-of-array-except-self": _private_product_except_self,
    "container-with-most-water": _private_max_area,
    "daily-temperatures": _private_daily_temperatures,
    "subarray-sum-equals-k": _private_subarray_sum,
    "trapping-rain-water": _private_trap_rain_water,
    "minimum-window-substring": _private_min_window,
    "sliding-window-maximum": _private_max_sliding_window,
    "largest-rectangle-in-histogram": _private_largest_rectangle,
    "first-missing-positive": _private_first_missing_positive,
    "longest-valid-parentheses": _private_longest_valid_parentheses,
    "median-of-two-sorted-arrays": _private_median_two_sorted,
    "maximum-profit-in-job-scheduling": _private_job_scheduling,
}


def cases(slug):
    """Yield 3 public samples followed by 25 distinct deterministic private cases."""
    public = PROBLEMS[slug]["public"]
    for sample in public:
        yield {"input": sample["input"], "expected": sample["expected"], "is_public": True}

    rng = Random(f"coding-bank-v{VERSION}/{slug}")
    generator = _GENERATORS[slug]

    def fingerprint(data):
        return sha256(dumps(data, sort_keys=True, separators=(",", ":")).encode()).digest()

    seen = {fingerprint(sample["input"]) for sample in public}
    for index in range(PRIVATE_TEST_COUNT):
        data = generator(index, rng)
        digest = fingerprint(data)
        retry = 0
        while digest in seen and retry < 25:
            data = generator(max(10, index), rng)
            digest = fingerprint(data)
            retry += 1
        seen.add(digest)
        yield {"input": data, "expected": REFERENCES[slug](data), "is_public": False}
