"""Fictional UC-02 evaluation dataset generator and integrity validator.

Run ``python -m evals.uc02.dataset`` to regenerate ``evals/data/uc02/`` deterministically.
All companies, candidates, competencies, questions, queries, and scenarios are 100% fictional
and never reference ``private/catalog/`` or ``expected_signals``/rubric guidance.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
OUT = ROOT_DIR / "evals" / "data" / "uc02"
BANK_VERSION = "uc02-eval-v1"
FORBIDDEN_KEYS = frozenset({
    "expected_signals",
    "follow_up_hints",
    "rubric",
    "reference_answer",
    "hidden_tests",
    "sample_answer",
})

COMPETENCIES = [
    # Backend Engineer (junior) — BEJ-CACHE intentionally has 0 questions for AC6 / Case 4
    {
        "competency_id": "BEJ-API",
        "role": "Backend Engineer",
        "level": "junior",
        "title": "Thiết kế và bảo mật REST API",
        "description": "Design REST endpoints, HTTP status semantics, idempotency, authentication, validation, and pagination.",
    },
    {
        "competency_id": "BEJ-DATA",
        "role": "Backend Engineer",
        "level": "junior",
        "title": "Cơ sở dữ liệu và tối ưu truy vấn",
        "description": "Model relational schemas, write SQL queries, tune indexes, manage transactions, and prevent deadlocks.",
    },
    {
        "competency_id": "BEJ-QUALITY",
        "role": "Backend Engineer",
        "level": "junior",
        "title": "Kiểm thử, xử lý lỗi và vận hành dịch vụ",
        "description": "Write automated integration tests, structured logging, error handling, and containerized service checks.",
    },
    {
        "competency_id": "BEJ-SEC",
        "role": "Backend Engineer",
        "level": "junior",
        "title": "Bảo mật ứng dụng web",
        "description": "Prevent injection, enforce authorization checks, protect secrets, and validate untrusted user payloads.",
    },
    {
        "competency_id": "BEJ-OPS",
        "role": "Backend Engineer",
        "level": "junior",
        "title": "Triển khai Docker và vận hành",
        "description": "Package services in Docker, configure environment variables safely, and monitor runtime health.",
    },
    {
        "competency_id": "BEJ-CACHE",
        "role": "Backend Engineer",
        "level": "junior",
        "title": "Bộ nhớ đệm phân tán",
        "description": "Design distributed Redis caching, TTL policies, and cache invalidation strategies.",
    },
    # Backend Engineer (middle) — level-filter distractors
    {
        "competency_id": "BEM-API",
        "role": "Backend Engineer",
        "level": "middle",
        "title": "Kiến trúc API hướng dịch vụ",
        "description": "Design versioned API gateways, rate-limiting policies, and backward-compatible contracts.",
    },
    # Data Analyst (senior)
    {
        "competency_id": "DAS-SQL",
        "role": "Data Analyst",
        "level": "senior",
        "title": "Phân tích dữ liệu SQL nâng cao",
        "description": "Write window functions, cohort retention queries, funnel SQL, and optimize analytical warehouse scans.",
    },
    {
        "competency_id": "DAS-METRICS",
        "role": "Data Analyst",
        "level": "senior",
        "title": "Thiết kế chỉ số và thực nghiệm A/B",
        "description": "Define north-star KPIs, guardrail metrics, A/B test power calculations, and experiment bias checks.",
    },
    {
        "competency_id": "DAS-STORY",
        "role": "Data Analyst",
        "level": "senior",
        "title": "Trực quan hóa và thuyết trình dữ liệu",
        "description": "Build executive dashboards, translate findings into product recommendations, and align stakeholders.",
    },
    {
        "competency_id": "DAS-GOV",
        "role": "Data Analyst",
        "level": "senior",
        "title": "Quản trị chất lượng dữ liệu",
        "description": "Establish data lineage, anomaly detection checks, metric definitions, and PII governance in BI.",
    },
    # QA Engineer (junior + middle distractor)
    {
        "competency_id": "QAJ-DESIGN",
        "role": "QA Engineer",
        "level": "junior",
        "title": "Thiết kế kịch bản kiểm thử",
        "description": "Apply boundary value analysis, equivalence partitioning, regression matrices, and edge-case design.",
    },
    {
        "competency_id": "QAJ-API",
        "role": "QA Engineer",
        "level": "junior",
        "title": "Kiểm thử API và tự động hóa",
        "description": "Verify HTTP contracts, status codes, schema assertions, authentication flows, and CI test reliability.",
    },
    {
        "competency_id": "QAM-AUTO",
        "role": "QA Engineer",
        "level": "middle",
        "title": "Kiến trúc khung kiểm thử tự động",
        "description": "Architect parallel end-to-end test frameworks, test data factories, and flaky-test quarantine.",
    },
]

# Each entry: (competency_id, language, qtype, difficulty, qid_suffix, text)
_RAW_QUESTIONS: list[tuple[str, str, str, str, str, str]] = [
    # --- BEJ-API (12 en across 4 subtopics + 9 vi across 3 subtopics = 21) ---
    # Subtopic 1: idempotency & webhooks
    ("BEJ-API", "en", "technical", "medium", "EN-01",
     "How do you design an idempotent POST payment webhook endpoint to handle duplicate delivery retries safely?"),
    ("BEJ-API", "en", "situational", "medium", "EN-02",
     "A payment gateway retries the same webhook payload three times due to timeout; how do you prevent double charging using an idempotency key?"),
    ("BEJ-API", "en", "technical", "easy", "EN-03",
     "What HTTP status codes should an idempotent POST retry return when the original request succeeded versus when validation failed?"),
    # Subtopic 2: JWT auth & RBAC
    ("BEJ-API", "en", "technical", "medium", "EN-04",
     "How do you implement JWT access token expiration, refresh token rotation, and immediate revocation on logout?"),
    ("BEJ-API", "en", "situational", "medium", "EN-05",
     "If a user's role is downgraded while their stateless JWT is still valid, how does your authorization middleware enforce the new permissions?"),
    ("BEJ-API", "en", "technical", "easy", "EN-06",
     "Explain the difference between HTTP 401 Unauthorized and HTTP 403 Forbidden in role-based access control."),
    # Subtopic 3: cursor pagination & filtering
    ("BEJ-API", "en", "technical", "medium", "EN-07",
     "Why does cursor-based pagination outperform offset-limit pagination on large, frequently updated order tables?"),
    ("BEJ-API", "en", "technical", "easy", "EN-08",
     "How do you design query parameters for multi-field filtering, sorting, and cursor pagination in a REST collection endpoint?"),
    ("BEJ-API", "en", "situational", "hard", "EN-09",
     "Users report missing or duplicated rows while scrolling an activity feed using page numbers; how do you migrate it to keyset cursor pagination?"),
    # Subtopic 4: schema validation & rate limiting
    ("BEJ-API", "en", "technical", "easy", "EN-10",
     "How do you structure Pydantic request validation errors and return consistent RFC 7807 problem details from FastAPI?"),
    ("BEJ-API", "en", "situational", "medium", "EN-11",
     "A burst of automated client requests hits your public login endpoint; what rate-limiting algorithm and Retry-After header do you apply?"),
    ("BEJ-API", "en", "behavioral", "easy", "EN-12",
     "Tell me about a time you broke or updated an API schema contract and how you coordinated safely with frontend consumers."),
    # BEJ-API Vietnamese (9 questions across 3 subtopics)
    # Subtopic VI-1: idempotency & retries
    ("BEJ-API", "vi", "technical", "medium", "VI-01",
     "Bạn thiết kế cơ chế idempotency key cho API thanh toán POST như thế nào để tránh xử lý trùng khi client retry?"),
    ("BEJ-API", "vi", "situational", "medium", "VI-02",
     "Khi webhook đối tác gửi lặp lại cùng một giao dịch do nghẽn mạng, bạn lưu trạng thái và trả mã HTTP nào để đảm bảo an toàn?"),
    ("BEJ-API", "vi", "technical", "easy", "VI-03",
     "Trong REST API, sự khác nhau giữa PUT và POST về tính idempotent khi client gửi lại yêu cầu là gì?"),
    # Subtopic VI-2: JWT & phan quyen
    ("BEJ-API", "vi", "technical", "medium", "VI-04",
     "Bạn triển khai xác thực JWT với access token ngắn hạn, refresh token rotation và thu hồi phiên đăng nhập ra sao?"),
    ("BEJ-API", "vi", "situational", "medium", "VI-05",
     "Nếu tài khoản vừa bị thu hồi quyền quản trị nhưng JWT cũ chưa hết hạn, API của bạn kiểm tra phân quyền như thế nào?"),
    ("BEJ-API", "vi", "technical", "easy", "VI-06",
     "Khi nào API trả về mã 401 và khi nào trả về mã 403 trong luồng kiểm tra xác thực và phân quyền?"),
    # Subtopic VI-3: validation & pagination
    ("BEJ-API", "vi", "technical", "easy", "VI-07",
     "Bạn thiết kế phân trang bằng cursor và lọc nhiều điều kiện cho endpoint danh sách đơn hàng lớn như thế nào?"),
    ("BEJ-API", "vi", "technical", "easy", "VI-08",
     "Khi dữ liệu đầu vào JSON sai định dạng hoặc thiếu trường bắt buộc, bạn chuẩn hóa payload báo lỗi 422 ra sao?"),
    ("BEJ-API", "vi", "behavioral", "medium", "VI-09",
     "Hãy kể về một lần bạn tối ưu hoặc thiết kế lại hợp đồng REST API để giảm lỗi tích hợp giữa backend và frontend."),

    # --- BEJ-DATA (12 en across 4 subtopics + 9 vi across 3 subtopics = 21) ---
    # Subtopic 1: B-tree indexing & EXPLAIN ANALYZE
    ("BEJ-DATA", "en", "technical", "medium", "EN-01",
     "How do you read an EXPLAIN ANALYZE plan in PostgreSQL to diagnose a sequential scan and design a composite B-tree index?"),
    ("BEJ-DATA", "en", "situational", "medium", "EN-02",
     "A customer search query with WHERE status = 'active' ORDER BY created_at DESC takes 3 seconds; which composite index column order fixes it?"),
    ("BEJ-DATA", "en", "technical", "easy", "EN-03",
     "Why can adding too many unused indexes slow down write-heavy INSERT and UPDATE workloads in PostgreSQL?"),
    # Subtopic 2: N+1 queries & ORM eager loading
    ("BEJ-DATA", "en", "technical", "medium", "EN-04",
     "What causes the N+1 query problem in an ORM endpoint and how do JOIN fetch or selectinload eliminate extra round trips?"),
    ("BEJ-DATA", "en", "situational", "medium", "EN-05",
     "An order listing endpoint fires 201 SQL queries for 100 orders; how do you detect and refactor it to two queries or a single join?"),
    ("BEJ-DATA", "en", "technical", "easy", "EN-06",
     "When would you choose selectinload versus joinedload when loading one-to-many relationships?"),
    # Subtopic 3: transactions, isolation & deadlocks
    ("BEJ-DATA", "en", "technical", "hard", "EN-07",
     "How do READ COMMITTED and SERIALIZABLE isolation levels behave differently during concurrent inventory stock updates?"),
    ("BEJ-DATA", "en", "situational", "hard", "EN-08",
     "Two concurrent checkout transactions update rows in opposite order and trigger a deadlock; how do you prevent and retry deadlocks?"),
    ("BEJ-DATA", "en", "technical", "medium", "EN-09",
     "How does SELECT FOR UPDATE prevent race conditions when deducting wallet balances inside a database transaction?"),
    # Subtopic 4: schema migrations & normalization
    ("BEJ-DATA", "en", "technical", "medium", "EN-10",
     "How do you execute a zero-downtime schema migration when renaming or adding a non-nullable column on a large table?"),
    ("BEJ-DATA", "en", "technical", "easy", "EN-11",
     "When is controlled denormalization justified over third normal form in transactional relational tables?"),
    ("BEJ-DATA", "en", "behavioral", "easy", "EN-12",
     "Describe a slow database query or migration issue you investigated and how you verified the latency improvement."),
    # BEJ-DATA Vietnamese (9 questions across 3 subtopics)
    # Subtopic VI-1: index & explain
    ("BEJ-DATA", "vi", "technical", "medium", "VI-01",
     "Bạn đọc kết quả EXPLAIN ANALYZE trong PostgreSQL như thế nào để phát hiện Sequential Scan và thiết kế composite index?"),
    ("BEJ-DATA", "vi", "situational", "medium", "VI-02",
     "Truy vấn lọc theo tenant_id và sắp xếp theo created_at chạy chậm mất 3 giây; bạn đặt thứ tự cột trong B-tree index ra sao?"),
    ("BEJ-DATA", "vi", "technical", "easy", "VI-03",
     "Vì sao đánh quá nhiều index lại làm giảm tốc độ INSERT/UPDATE và tăng chi phí bảo trì bảng?"),
    # Subtopic VI-2: N+1 & ORM
    ("BEJ-DATA", "vi", "technical", "medium", "VI-04",
     "Lỗi N+1 query trong ORM xảy ra khi nào và bạn khắc phục bằng joinedload hoặc selectinload như thế nào?"),
    ("BEJ-DATA", "vi", "situational", "medium", "VI-05",
     "Một endpoint trả về 50 đơn hàng nhưng phát sinh hơn 100 câu SQL; bạn đo và gộp truy vấn bằng cách nào?"),
    ("BEJ-DATA", "vi", "technical", "easy", "VI-06",
     "Khi truy xuất quan hệ một-nhiều có phân trang, bạn tránh trùng bản ghi và load dư dữ liệu như thế nào?"),
    # Subtopic VI-3: transaction & deadlock
    ("BEJ-DATA", "vi", "technical", "hard", "VI-07",
     "Bạn xử lý race condition khi hai người dùng cùng trừ số dư ví đồng thời bằng transaction và SELECT FOR UPDATE ra sao?"),
    ("BEJ-DATA", "vi", "situational", "hard", "VI-08",
     "Khi hệ thống ghi nhận lỗi deadlock giữa hai transaction cập nhật chéo bảng, bạn chuẩn hóa thứ tự khóa và retry thế nào?"),
    ("BEJ-DATA", "vi", "behavioral", "medium", "VI-09",
     "Hãy kể lại một lần bạn tối ưu truy vấn SQL hoặc xử lý sự cố khóa bảng trên cơ sở dữ liệu thực tế."),

    # --- BEJ-QUALITY (10 en + 5 vi = 15) ---
    ("BEJ-QUALITY", "en", "technical", "easy", "EN-01",
     "How do you organize pytest fixtures and isolated database transactions so integration tests remain deterministic?"),
    ("BEJ-QUALITY", "en", "technical", "medium", "EN-02",
     "When should you mock an external payment client versus running tests against an ephemeral test container?"),
    ("BEJ-QUALITY", "en", "situational", "medium", "EN-03",
     "A pytest integration suite intermittently fails in CI due to shared mutable state; how do you isolate and stabilize it?"),
    ("BEJ-QUALITY", "en", "technical", "easy", "EN-04",
     "What fields do you include in structured JSON logs and correlation IDs to trace a failed request across services?"),
    ("BEJ-QUALITY", "en", "situational", "medium", "EN-05",
     "An upstream email API times out intermittently; how do you design bounded retries with exponential backoff and circuit breaking?"),
    ("BEJ-QUALITY", "en", "technical", "easy", "EN-06",
     "How do liveness and readiness health check endpoints differ when running a service in Docker or Kubernetes?"),
    ("BEJ-QUALITY", "en", "technical", "medium", "EN-07",
     "How do you prevent sensitive tokens or candidate PII from leaking into application logs and exception tracebacks?"),
    ("BEJ-QUALITY", "en", "situational", "hard", "EN-08",
     "A background worker crashes halfway through processing a batch job; how do you make the job idempotent and observable?"),
    ("BEJ-QUALITY", "en", "technical", "easy", "EN-09",
     "How do you use multi-stage Docker builds to keep backend runtime images small and free of build secrets?"),
    ("BEJ-QUALITY", "en", "behavioral", "medium", "EN-10",
     "Tell me about a production or staging bug that slipped past tests and what automated check you added afterward."),
    ("BEJ-QUALITY", "vi", "technical", "easy", "VI-01",
     "Bạn tổ chức fixture pytest và rollback transaction như thế nào để các bài test tích hợp không ảnh hưởng lẫn nhau?"),
    ("BEJ-QUALITY", "vi", "situational", "medium", "VI-02",
     "Khi dịch vụ bên thứ ba bị timeout thất thường, bạn thiết kế cơ chế retry có backoff và log truy vết ra sao?"),
    ("BEJ-QUALITY", "vi", "technical", "easy", "VI-03",
     "Bạn gắn correlation ID / request_id vào log JSON có cấu trúc thế nào để dễ điều tra lỗi giữa các thành phần?"),
    ("BEJ-QUALITY", "vi", "technical", "medium", "VI-04",
     "Sự khác nhau giữa endpoint kiểm tra liveness và readiness khi triển khai container Docker là gì?"),
    ("BEJ-QUALITY", "vi", "behavioral", "easy", "VI-05",
     "Hãy chia sẻ một lỗi khó tái hiện mà bạn từng xử lý nhờ bổ sung log và kiểm thử tự động."),

    # --- BEJ-SEC (6 en + 3 vi = 9) ---
    ("BEJ-SEC", "en", "technical", "easy", "EN-01",
     "How do parameterized queries eliminate SQL injection vulnerabilities even when filtering on user-supplied strings?"),
    ("BEJ-SEC", "en", "situational", "medium", "EN-02",
     "A user can view another tenant's invoice by changing the numeric ID in the URL; how do you fix this IDOR vulnerability?"),
    ("BEJ-SEC", "en", "technical", "medium", "EN-03",
     "How do you validate uploaded PDF or DOCX files safely to guard against oversized payloads and path traversal filenames?"),
    ("BEJ-SEC", "en", "technical", "easy", "EN-04",
     "Why should passwords be hashed with Argon2 or bcrypt rather than SHA-256, and how are API secrets stored securely?"),
    ("BEJ-SEC", "en", "situational", "medium", "EN-05",
     "How do you configure strict CORS origins and security headers for an authenticated web application backend?"),
    ("BEJ-SEC", "en", "behavioral", "easy", "EN-06",
     "Describe a security review finding or vulnerability you remediated and how you verified it could not regress."),
    ("BEJ-SEC", "vi", "technical", "easy", "VI-01",
     "Vì sao parameterized query ngăn chặn được SQL injection so với việc nối chuỗi trực tiếp?"),
    ("BEJ-SEC", "vi", "situational", "medium", "VI-02",
     "Bạn xử lý lỗ hổng IDOR khi người dùng đổi ID trên đường dẫn để xem dữ liệu của người khác như thế nào?"),
    ("BEJ-SEC", "vi", "technical", "medium", "VI-03",
     "Khi người dùng tải tệp lên server, bạn kiểm tra định dạng, dung lượng và tên tệp thế nào để tránh lỗi bảo mật?"),

    # --- BEJ-OPS (3 en + 3 vi = 6) ---
    ("BEJ-OPS", "en", "technical", "easy", "EN-01",
     "How do you pass runtime secrets and environment variables safely to a Docker Compose backend service?"),
    ("BEJ-OPS", "en", "situational", "medium", "EN-02",
     "A container repeatedly restarts in production with OOMKilled; how do you inspect memory limits and diagnose leaks?"),
    ("BEJ-OPS", "en", "technical", "easy", "EN-03",
     "Why should containers run as a non-root user with a read-only root filesystem when possible?"),
    ("BEJ-OPS", "vi", "technical", "easy", "VI-01",
     "Bạn cấu hình biến môi trường và khóa bí mật trong Docker Compose như thế nào để không lộ vào image?"),
    ("BEJ-OPS", "vi", "situational", "medium", "VI-02",
     "Khi container backend liên tục khởi động lại do vượt giới hạn RAM, bạn kiểm tra và xử lý ra sao?"),
    ("BEJ-OPS", "vi", "technical", "easy", "VI-03",
     "Vì sao nên chạy container bằng user không có quyền root và bật read-only filesystem?"),

    # --- BEM-API (middle-level distractors: 3 en) ---
    ("BEM-API", "en", "technical", "hard", "EN-01",
     "How do you design a distributed API gateway rate limiter backed by Redis Lua scripts across multiple regions?"),
    ("BEM-API", "en", "situational", "hard", "EN-02",
     "When migrating v1 REST consumers to v2 with breaking payload changes, how do you operate dual-version routing and deprecation?"),
    ("BEM-API", "en", "technical", "medium", "EN-03",
     "How do you implement mTLS and short-lived workload identity tokens between internal microservices?"),

    # --- DAS-SQL (senior Data Analyst: 12 en across 4 subtopics + 3 vi = 15) ---
    # Subtopic 1: cohort retention & window functions
    ("DAS-SQL", "en", "technical", "hard", "EN-01",
     "How do you write a SQL cohort retention query using DATE_TRUNC and window functions to track D7 and D30 active users?"),
    ("DAS-SQL", "en", "situational", "hard", "EN-02",
     "Product managers want weekly user retention segmented by signup channel without double-counting multiple sessions per day; how do you structure the CTEs?"),
    ("DAS-SQL", "en", "technical", "medium", "EN-03",
     "Compare ROW_NUMBER, RANK, and DENSE_RANK when deduplicating latest user subscription events in analytical SQL."),
    # Subtopic 2: funnel conversion & sessionization
    ("DAS-SQL", "en", "technical", "hard", "EN-04",
     "How do you sessionize raw clickstream events with a 30-minute inactivity gap using LAG and conditional SUM window functions?"),
    ("DAS-SQL", "en", "situational", "medium", "EN-05",
     "How do you compute a strict ordered checkout funnel in SQL where steps must occur within a 24-hour attribution window?"),
    ("DAS-SQL", "en", "technical", "medium", "EN-06",
     "How do you avoid fan-out join inflation when joining an orders table with multiple line items and discount codes?"),
    # Subtopic 3: warehouse partitioning & cost optimization
    ("DAS-SQL", "en", "technical", "medium", "EN-07",
     "How do partition pruning and clustering keys reduce scan cost on a multi-terabyte BigQuery or Snowflake event table?"),
    ("DAS-SQL", "en", "situational", "hard", "EN-08",
     "An executive dashboard SQL query scans 800 GB on every refresh; how do you redesign it with incremental summary tables?"),
    ("DAS-SQL", "en", "technical", "medium", "EN-09",
     "When should you prefer an approximate distinct count like HyperLogLog over exact COUNT(DISTINCT user_id) in analytical reports?"),
    # Subtopic 4: time-series & rolling metrics
    ("DAS-SQL", "en", "technical", "medium", "EN-10",
     "How do you handle missing calendar dates when calculating a 7-day rolling revenue average in SQL?"),
    ("DAS-SQL", "en", "situational", "medium", "EN-11",
     "A rolling 28-day active user metric dropped suddenly on the first of the month; how do you audit timezone and boundary logic?"),
    ("DAS-SQL", "en", "behavioral", "medium", "EN-12",
     "Tell me about a complex analytical SQL model you refactored to improve both correctness and warehouse query speed."),
    ("DAS-SQL", "vi", "technical", "hard", "VI-01",
     "Bạn viết truy vấn SQL dùng CTE và window function để tính tỷ lệ giữ chân người dùng theo cohort tuần như thế nào?"),
    ("DAS-SQL", "vi", "situational", "medium", "VI-02",
     "Khi bảng sự kiện có hàng tỷ dòng khiến báo cáo chạy chậm, bạn phân vùng dữ liệu và tạo bảng tổng hợp trung gian ra sao?"),
    ("DAS-SQL", "vi", "technical", "medium", "VI-03",
     "Làm thế nào để tránh lỗi nhân bản số liệu (fan-out) khi JOIN bảng đơn hàng với bảng chi tiết khuyến mãi?"),

    # --- DAS-METRICS (senior Data Analyst: 12 en + 3 vi = 15) ---
    # Subtopic 1: A/B testing & statistical power
    ("DAS-METRICS", "en", "technical", "hard", "EN-01",
     "How do you calculate required sample size and minimum detectable effect before launching an A/B pricing experiment?"),
    ("DAS-METRICS", "en", "situational", "hard", "EN-02",
     "Stakeholders want to stop an A/B test early after seeing p < 0.05 on day three; how do you explain peeking bias and sequential testing?"),
    ("DAS-METRICS", "en", "technical", "medium", "EN-03",
     "How do you detect Sample Ratio Mismatch (SRM) in an A/B experiment and trace its root cause?"),
    # Subtopic 2: North-star & guardrail KPIs
    ("DAS-METRICS", "en", "technical", "medium", "EN-04",
     "How do you pair a North Star growth metric with guardrail metrics so short-term clicks do not degrade long-term retention?"),
    ("DAS-METRICS", "en", "situational", "hard", "EN-05",
     "A search ranking tweak increases click-through rate by 8% but increases support tickets by 12%; what framework guides your launch call?"),
    ("DAS-METRICS", "en", "technical", "medium", "EN-06",
     "How do you define and validate leading indicators that predict 90-day SaaS subscription churn?"),
    # Subtopic 3: variance reduction & quasi-experiments
    ("DAS-METRICS", "en", "technical", "hard", "EN-07",
     "When a randomized A/B test is impossible due to network effects, how do you apply difference-in-differences or switchback designs?"),
    ("DAS-METRICS", "en", "technical", "hard", "EN-08",
     "How does CUPED variance reduction use pre-experiment covariates to detect smaller treatment effects faster?"),
    ("DAS-METRICS", "en", "situational", "medium", "EN-09",
     "A small set of enterprise power users skews average revenue per user in an experiment; how do you analyze outliers without hiding real impact?"),
    # Subtopic 4: attribution & Simpson's paradox
    ("DAS-METRICS", "en", "situational", "hard", "EN-10",
     "Overall conversion rate rose even though conversion fell in every individual country segment; how do you diagnose Simpson's paradox?"),
    ("DAS-METRICS", "en", "technical", "medium", "EN-11",
     "Compare first-touch, last-touch, and time-decay marketing attribution models and their decision biases."),
    ("DAS-METRICS", "en", "behavioral", "medium", "EN-12",
     "Describe a time your experiment analysis reversed a popular product intuition and how you communicated the trade-off."),
    ("DAS-METRICS", "vi", "technical", "hard", "VI-01",
     "Bạn tính cỡ mẫu tối thiểu cho một thử nghiệm A/B và phát hiện lỗi Sample Ratio Mismatch (SRM) như thế nào?"),
    ("DAS-METRICS", "vi", "situational", "hard", "VI-02",
     "Khi tính năng mới tăng tỷ lệ nhấp nhưng làm tăng tỷ lệ hủy đơn, bạn thiết kế bộ chỉ số mục tiêu và chỉ số bảo vệ (guardrail) ra sao?"),
    ("DAS-METRICS", "vi", "technical", "medium", "VI-03",
     "Bạn xử lý hiện tượng nghịch lý Simpson như thế nào khi chỉ số tổng tăng nhưng từng phân khúc đều giảm?"),

    # --- DAS-STORY (senior Data Analyst: 12 en + 3 vi = 15) ---
    ("DAS-STORY", "en", "technical", "medium", "EN-01",
     "How do you structure an executive decision memo so leadership grasps the recommendation, impact, and uncertainty in two minutes?"),
    ("DAS-STORY", "en", "situational", "medium", "EN-02",
     "Two department heads disagree over a churn dashboard definition; how do you facilitate alignment on a single metric narrative?"),
    ("DAS-STORY", "en", "technical", "easy", "EN-03",
     "When do you choose a cohort heatmap or small-multiple line chart instead of stacked bar charts for retention trends?"),
    ("DAS-STORY", "en", "situational", "hard", "EN-04",
     "Your analysis shows a flagship marketing campaign has negative ROI; how do you present that finding constructively to the marketing VP?"),
    ("DAS-STORY", "en", "technical", "medium", "EN-05",
     "How do you design dashboard visual hierarchy and progressive drill-downs for both executives and operations leads?"),
    ("DAS-STORY", "en", "situational", "medium", "EN-06",
     "Leadership asks for a metric you know is noisy and correlation-only; how do you frame confidence bounds and avoid false causality?"),
    ("DAS-STORY", "en", "technical", "easy", "EN-07",
     "How do you verify a dashboard tells an accurate story without misleading truncated axes or survivorship bias?"),
    ("DAS-STORY", "en", "behavioral", "hard", "EN-08",
     "Tell me about a time your data storytelling directly changed a quarterly roadmap or budget allocation."),
    ("DAS-STORY", "en", "situational", "medium", "EN-09",
     "How do you convert an ambiguous stakeholder question like 'why are users unhappy' into a measurable analytical plan?"),
    ("DAS-STORY", "en", "technical", "medium", "EN-10",
     "How do you document assumptions, denominator exclusions, and caveats directly inside self-serve BI dashboards?"),
    ("DAS-STORY", "en", "behavioral", "medium", "EN-11",
     "Describe a presentation where non-technical stakeholders misunderstood a metric and how you clarified it."),
    ("DAS-STORY", "en", "situational", "medium", "EN-12",
     "How do you prioritize ad-hoc data requests versus strategic self-serve dashboard investments for a product squad?"),
    ("DAS-STORY", "vi", "situational", "medium", "VI-01",
     "Khi kết quả phân tích cho thấy chiến dịch chủ lực không hiệu quả, bạn cấu trúc báo cáo thuyết phục ban lãnh đạo như thế nào?"),
    ("DAS-STORY", "vi", "technical", "medium", "VI-02",
     "Bạn thiết kế dashboard phân tầng thông tin cho giám đốc và đội vận hành như thế nào để vừa gọn vừa truy vết được nguyên nhân?"),
    ("DAS-STORY", "vi", "behavioral", "medium", "VI-03",
     "Hãy kể một tình huống bạn chuyển hóa câu hỏi mơ hồ của bên kinh doanh thành bộ phân tích và hành động cụ thể."),

    # --- DAS-GOV (senior Data Analyst: 12 en + 3 vi = 15) ---
    ("DAS-GOV", "en", "technical", "hard", "EN-01",
     "How do you implement automated data quality checks for freshness, completeness, and schema drift in dbt or SQL pipelines?"),
    ("DAS-GOV", "en", "situational", "hard", "EN-02",
     "Finance and Growth report two different Monthly Recurring Revenue numbers; how do you establish a single governed semantic layer?"),
    ("DAS-GOV", "en", "technical", "medium", "EN-03",
     "How do you mask or tokenize customer PII columns in analytical warehouses while preserving join keys for cohort analysis?"),
    ("DAS-GOV", "en", "situational", "medium", "EN-04",
     "A mobile SDK update silently stopped sending checkout_started events for iOS users; how do your anomaly alerts catch this within hours?"),
    ("DAS-GOV", "en", "technical", "medium", "EN-05",
     "What role does column-level data lineage play when auditing downstream BI metrics before an executive board meeting?"),
    ("DAS-GOV", "en", "situational", "hard", "EN-06",
     "A customer requests deletion of their personal data under retention policy; how do you ensure analytical tables respect the purge?"),
    ("DAS-GOV", "en", "technical", "medium", "EN-07",
     "How do you version metric definitions and communicate breaking KPI formula changes across dashboards?"),
    ("DAS-GOV", "en", "technical", "easy", "EN-08",
     "How do you detect duplicate event ingestion caused by client retry storms in raw analytics tables?"),
    ("DAS-GOV", "en", "situational", "medium", "EN-09",
     "A new third-party CRM feed contains inconsistent timezone offsets and currency formats; how do you standardize staging models?"),
    ("DAS-GOV", "en", "technical", "medium", "EN-10",
     "How do you enforce role-based access control on BI datasets so sensitive salary or demographic attributes remain restricted?"),
    ("DAS-GOV", "en", "behavioral", "medium", "EN-11",
     "Describe a major data integrity incident you uncovered and the governance guardrails you introduced to prevent recurrence."),
    ("DAS-GOV", "en", "situational", "medium", "EN-12",
     "How do you balance strict data governance reviews with analyst velocity on fast-moving product launches?"),
    ("DAS-GOV", "vi", "technical", "medium", "VI-01",
     "Bạn thiết lập kiểm tra tự động chất lượng dữ liệu (freshness, trùng lặp, thiếu bản ghi) cho kho dữ liệu phân tích như thế nào?"),
    ("DAS-GOV", "vi", "situational", "hard", "VI-02",
     "Khi hai phòng ban báo cáo hai con số doanh thu khác nhau, bạn chuẩn hóa tầng định nghĩa chỉ số và truy vết nguồn dữ liệu ra sao?"),
    ("DAS-GOV", "vi", "technical", "medium", "VI-03",
     "Bạn ẩn danh hoặc tách PII trong bảng phân tích như thế nào để vẫn giữ được khả năng phân tích hành vi theo nhóm?"),

    # --- QAJ-DESIGN (junior QA Engineer: 12 en across 4 subtopics + 3 vi = 15) ---
    # Subtopic 1: boundary values & equivalence partitioning
    ("QAJ-DESIGN", "en", "technical", "easy", "EN-01",
     "How do you apply equivalence partitioning and boundary value analysis to test an age or discount percentage input field?"),
    ("QAJ-DESIGN", "en", "situational", "medium", "EN-02",
     "A shipping fee calculator has tiers at 0-5kg, 5.01-20kg, and >20kg; list the exact boundary test cases you would design."),
    ("QAJ-DESIGN", "en", "technical", "easy", "EN-03",
     "When do decision table tests work better than simple equivalence partitioning for business rules with multiple conditions?"),
    # Subtopic 2: state transition & edge cases
    ("QAJ-DESIGN", "en", "technical", "medium", "EN-04",
     "How do you use state transition testing to validate an order lifecycle across pending, paid, shipped, cancelled, and refunded states?"),
    ("QAJ-DESIGN", "en", "situational", "medium", "EN-05",
     "Users double-click the submit button on a slow mobile network; what concurrency and idempotency test scenarios do you include?"),
    ("QAJ-DESIGN", "en", "technical", "easy", "EN-06",
     "What edge cases do you check for Unicode text, timezone rollovers, and leap-year dates in form validation?"),
    # Subtopic 3: risk-based regression & defect triage
    ("QAJ-DESIGN", "en", "situational", "medium", "EN-07",
     "With only four hours before release, how do you prioritize a risk-based regression suite for a checkout hotfix?"),
    ("QAJ-DESIGN", "en", "technical", "easy", "EN-08",
     "What information makes a defect report immediately reproducible and actionable for a backend developer?"),
    ("QAJ-DESIGN", "en", "behavioral", "easy", "EN-09",
     "Tell me about a subtle edge-case bug you caught during exploratory testing before it reached production."),
    # Subtopic 4: requirements traceability & negative testing
    ("QAJ-DESIGN", "en", "technical", "easy", "EN-10",
     "How do you build a requirements traceability matrix to ensure every acceptance criterion has positive and negative test cases?"),
    ("QAJ-DESIGN", "en", "situational", "medium", "EN-11",
     "A product specification leaves error behavior for expired sessions undefined; how do you clarify and design negative test cases?"),
    ("QAJ-DESIGN", "en", "behavioral", "easy", "EN-12",
     "Describe a time you disagreed with a developer on whether a finding was a bug or intended behavior and how you resolved it."),
    ("QAJ-DESIGN", "vi", "technical", "easy", "VI-01",
     "Bạn áp dụng phân vùng tương đương và phân tích giá trị biên để thiết kế test case cho ô nhập số lượng đơn hàng như thế nào?"),
    ("QAJ-DESIGN", "vi", "situational", "medium", "VI-02",
     "Trước giờ phát hành chỉ còn 3 tiếng cho bản vá thanh toán, bạn ưu tiên danh sách kiểm thử hồi quy theo rủi ro ra sao?"),
    ("QAJ-DESIGN", "vi", "technical", "easy", "VI-03",
     "Một báo cáo lỗi (bug report) đầy đủ cần những thông tin gì để lập trình viên tái hiện ngay lần đầu?"),

    # --- QAJ-API (junior QA Engineer: 12 en across 4 subtopics + 3 vi = 15) ---
    # Subtopic 1: HTTP contract & schema assertions
    ("QAJ-API", "en", "technical", "easy", "EN-01",
     "How do you validate REST API JSON response schemas, data types, and HTTP status codes in Postman or pytest?"),
    ("QAJ-API", "en", "situational", "medium", "EN-02",
     "An endpoint returns HTTP 200 OK with an error message inside the body instead of a 4xx status; how do you report and test contract compliance?"),
    ("QAJ-API", "en", "technical", "medium", "EN-03",
     "How do you test pagination, sorting, and filter combinations on a search API endpoint without hardcoding volatile IDs?"),
    # Subtopic 2: authentication & authorization security testing
    ("QAJ-API", "en", "technical", "medium", "EN-04",
     "How do you test expired JWT tokens, missing bearer headers, and cross-user authorization (IDOR) in automated API suites?"),
    ("QAJ-API", "en", "situational", "medium", "EN-05",
     "After a role permission change, what negative API tests verify that restricted admin endpoints return 403 Forbidden?"),
    ("QAJ-API", "en", "technical", "easy", "EN-06",
     "How do you chain login token extraction and dynamic resource IDs across automated API test requests?"),
    # Subtopic 3: CI stability & test data isolation
    ("QAJ-API", "en", "technical", "medium", "EN-07",
     "How do you manage isolated test data setup and cleanup so parallel API tests in CI never collide?"),
    ("QAJ-API", "en", "situational", "medium", "EN-08",
     "An automated API test passes locally but flakes intermittently in CI; how do you diagnose timing, ordering, or environment causes?"),
    ("QAJ-API", "en", "technical", "easy", "EN-09",
     "When testing a service that calls an external payment provider, how do you use mock servers or stubs for error paths?"),
    # Subtopic 4: performance & rate limit testing
    ("QAJ-API", "en", "technical", "medium", "EN-10",
     "How do you verify API rate limiting (429 Too Many Requests) and timeout behavior using k6 or automated load scripts?"),
    ("QAJ-API", "en", "situational", "hard", "EN-11",
     "During a checkout load test, p95 latency spikes above 2 seconds at 100 concurrent users; what metrics do you collect for backend triage?"),
    ("QAJ-API", "en", "behavioral", "easy", "EN-12",
     "Share an example of an API integration defect your automated suite caught before release."),
    ("QAJ-API", "vi", "technical", "easy", "VI-01",
     "Bạn kiểm tra cấu trúc JSON schema, mã trạng thái HTTP và các trường hợp biên khi viết test API bằng Postman/pytest ra sao?"),
    ("QAJ-API", "vi", "situational", "medium", "VI-02",
     "Bạn viết bộ test kiểm tra token hết hạn (401) và truy cập trái quyền dữ liệu người khác (403) như thế nào?"),
    ("QAJ-API", "vi", "technical", "medium", "VI-03",
     "Làm sao để cô lập dữ liệu kiểm thử khi chạy các API test song song trong CI mà không bị xung đột?"),

    # --- QAM-AUTO (middle-level distractors: 3 en) ---
    ("QAM-AUTO", "en", "technical", "hard", "EN-01",
     "How do you design deterministic Playwright page-object abstractions and automatic trace artifact capture on CI failures?"),
    ("QAM-AUTO", "en", "situational", "hard", "EN-02",
     "When a 400-test E2E suite takes 45 minutes in CI, how do you shard tests and move coverage down to contract tests?"),
    ("QAM-AUTO", "en", "technical", "medium", "EN-03",
     "How do you implement contract testing with Pact between microservices to replace brittle full-stack staging runs?"),
]


def build_questions() -> list[dict]:
    comp_map = {c["competency_id"]: c for c in COMPETENCIES}
    rows = []
    for cid, lang, qtype, diff, suffix, text in _RAW_QUESTIONS:
        comp = comp_map[cid]
        qid = f"{cid}-{suffix}"
        rows.append({
            "question_id": qid,
            "competency_id": cid,
            "role": comp["role"],
            "level": comp["level"],
            "type": qtype,
            "language": lang,
            "difficulty": diff,
            "text": text,
            "bank_version": BANK_VERSION,
            "origin_id": f"eval-{qid.lower()}",
        })
    return rows


def build_retrieval_queries() -> list[dict]:
    """26 queries: 24 positive queries with 2-3 relevant anchors + 2 negative empty-filter queries."""
    return [
        # Backend Engineer (junior, en)
        {
            "query_id": "RQ-01", "role": "Backend Engineer", "competency_id": "BEJ-API",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Backend Engineer junior: design idempotent POST payment webhook endpoints to handle "
                "gateway payload retries, timeout double charging prevention, and HTTP status codes."
            ),
            "relevant_question_ids": ["BEJ-API-EN-01", "BEJ-API-EN-02", "BEJ-API-EN-03"],
            "notes": "Sub-topic: idempotency & webhook retries",
        },
        {
            "query_id": "RQ-02", "role": "Backend Engineer", "competency_id": "BEJ-API",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Backend Engineer junior: JWT access token expiration, refresh token rotation, logout revocation, "
                "downgraded role authorization middleware, and HTTP 401 Unauthorized vs 403 Forbidden."
            ),
            "relevant_question_ids": ["BEJ-API-EN-04", "BEJ-API-EN-05", "BEJ-API-EN-06"],
            "notes": "Sub-topic: JWT auth & RBAC",
        },
        {
            "query_id": "RQ-03", "role": "Backend Engineer", "competency_id": "BEJ-API",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Backend Engineer junior: migrate offset-limit page numbers to keyset cursor pagination on "
                "large order tables and activity feeds with multi-field filtering and sorting."
            ),
            "relevant_question_ids": ["BEJ-API-EN-07", "BEJ-API-EN-08", "BEJ-API-EN-09"],
            "notes": "Sub-topic: cursor pagination",
        },
        {
            "query_id": "RQ-04", "role": "Backend Engineer", "competency_id": "BEJ-API",
            "level": "junior", "language": "en", "question_type": "technical",
            "focus": (
                "Idempotent POST payment webhook endpoint retries and HTTP status codes "
                "when original request succeeded vs validation failed."
            ),
            "relevant_question_ids": ["BEJ-API-EN-01", "BEJ-API-EN-03"],
            "notes": "Filtered by question_type=technical",
        },
        # Backend Engineer (junior, vi)
        {
            "query_id": "RQ-05", "role": "Backend Engineer", "competency_id": "BEJ-API",
            "level": "junior", "language": "vi", "question_type": None,
            "focus": (
                "Backend Engineer junior: thiết kế cơ chế idempotency key cho API thanh toán POST, "
                "xử lý webhook đối tác gửi lặp lại giao dịch khi retry và khác biệt PUT với POST."
            ),
            "relevant_question_ids": ["BEJ-API-VI-01", "BEJ-API-VI-02", "BEJ-API-VI-03"],
            "notes": "VI sub-topic: idempotency",
        },
        {
            "query_id": "RQ-06", "role": "Backend Engineer", "competency_id": "BEJ-API",
            "level": "junior", "language": "vi", "question_type": None,
            "focus": (
                "Backend Engineer junior: xác thực JWT access token, refresh token rotation, thu hồi phiên, "
                "kiểm tra phân quyền tài khoản bị thu hồi quyền quản trị và mã 401 với 403."
            ),
            "relevant_question_ids": ["BEJ-API-VI-04", "BEJ-API-VI-05", "BEJ-API-VI-06"],
            "notes": "VI sub-topic: JWT & authorization",
        },
        {
            "query_id": "RQ-07", "role": "Backend Engineer", "competency_id": "BEJ-DATA",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Backend Engineer junior: read PostgreSQL EXPLAIN ANALYZE plans to fix slow sequential scans "
                "using composite B-tree index column order and balance INSERT UPDATE write overhead."
            ),
            "relevant_question_ids": ["BEJ-DATA-EN-01", "BEJ-DATA-EN-02", "BEJ-DATA-EN-03"],
            "notes": "Sub-topic: PostgreSQL indexing",
        },
        {
            "query_id": "RQ-08", "role": "Backend Engineer", "competency_id": "BEJ-DATA",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Backend Engineer junior: detect and eliminate ORM N+1 SQL query round trips on "
                "one-to-many order listing endpoints using JOIN fetch, selectinload, or joinedload."
            ),
            "relevant_question_ids": ["BEJ-DATA-EN-04", "BEJ-DATA-EN-05", "BEJ-DATA-EN-06"],
            "notes": "Sub-topic: N+1 ORM optimization",
        },
        {
            "query_id": "RQ-09", "role": "Backend Engineer", "competency_id": "BEJ-DATA",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Backend Engineer junior: READ COMMITTED vs SERIALIZABLE isolation levels, concurrent "
                "checkout deadlocks, wallet balance race conditions, and SELECT FOR UPDATE."
            ),
            "relevant_question_ids": ["BEJ-DATA-EN-07", "BEJ-DATA-EN-08", "BEJ-DATA-EN-09"],
            "notes": "Sub-topic: transactions & deadlocks",
        },
        {
            "query_id": "RQ-10", "role": "Backend Engineer", "competency_id": "BEJ-DATA",
            "level": "junior", "language": "vi", "question_type": None,
            "focus": (
                "Backend Engineer junior: đọc kết quả EXPLAIN ANALYZE trong PostgreSQL để xử lý Sequential Scan, "
                "đặt thứ tự cột composite B-tree index và đánh giá chi phí INSERT UPDATE khi đánh quá nhiều index."
            ),
            "relevant_question_ids": ["BEJ-DATA-VI-01", "BEJ-DATA-VI-02", "BEJ-DATA-VI-03"],
            "notes": "VI sub-topic: PostgreSQL index",
        },
        {
            "query_id": "RQ-11", "role": "Backend Engineer", "competency_id": "BEJ-DATA",
            "level": "junior", "language": "vi", "question_type": None,
            "focus": (
                "Backend Engineer junior: khắc phục lỗi N+1 query trong ORM khi endpoint trả về đơn hàng "
                "bằng joinedload hoặc selectinload cho quan hệ một-nhiều có phân trang."
            ),
            "relevant_question_ids": ["BEJ-DATA-VI-04", "BEJ-DATA-VI-05", "BEJ-DATA-VI-06"],
            "notes": "VI sub-topic: N+1 queries",
        },
        {
            "query_id": "RQ-12", "role": "Backend Engineer", "competency_id": "BEJ-QUALITY",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Backend Engineer junior: organize pytest fixtures with isolated database transactions, "
                "stabilize shared mutable CI state, and mock external payment client vs ephemeral test containers."
            ),
            "relevant_question_ids": ["BEJ-QUALITY-EN-01", "BEJ-QUALITY-EN-02", "BEJ-QUALITY-EN-03"],
            "notes": "Sub-topic: pytest & integration isolation",
        },
        {
            "query_id": "RQ-13", "role": "Backend Engineer", "competency_id": "BEJ-QUALITY",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Structured JSON logs with correlation IDs to trace failed requests and prevent "
                "sensitive tokens or candidate PII from leaking into exception tracebacks."
            ),
            "relevant_question_ids": ["BEJ-QUALITY-EN-04", "BEJ-QUALITY-EN-07"],
            "notes": "Sub-topic: structured logging & log safety",
        },
        # Data Analyst (senior, en)
        {
            "query_id": "RQ-14", "role": "Data Analyst", "competency_id": "DAS-SQL",
            "level": "senior", "language": "en", "question_type": None,
            "focus": (
                "Senior Data Analyst: write SQL cohort retention CTEs using DATE_TRUNC, window functions, "
                "segmented weekly retention without double-counting, and ROW_NUMBER vs RANK deduplication."
            ),
            "relevant_question_ids": ["DAS-SQL-EN-01", "DAS-SQL-EN-02", "DAS-SQL-EN-03"],
            "notes": "Sub-topic: cohort retention & ranking",
        },
        {
            "query_id": "RQ-15", "role": "Data Analyst", "competency_id": "DAS-SQL",
            "level": "senior", "language": "en", "question_type": None,
            "focus": (
                "Senior Data Analyst: sessionize clickstream events with LAG and SUM, compute ordered "
                "24-hour checkout conversion funnels, and avoid fan-out join inflation with line items."
            ),
            "relevant_question_ids": ["DAS-SQL-EN-04", "DAS-SQL-EN-05", "DAS-SQL-EN-06"],
            "notes": "Sub-topic: sessionization & funnels",
        },
        {
            "query_id": "RQ-16", "role": "Data Analyst", "competency_id": "DAS-SQL",
            "level": "senior", "language": "en", "question_type": None,
            "focus": (
                "Senior Data Analyst: BigQuery or Snowflake partition pruning, clustering keys, "
                "incremental summary tables to cut 800 GB scan cost, and HyperLogLog approximate COUNT DISTINCT."
            ),
            "relevant_question_ids": ["DAS-SQL-EN-07", "DAS-SQL-EN-08", "DAS-SQL-EN-09"],
            "notes": "Sub-topic: warehouse optimization",
        },
        {
            "query_id": "RQ-17", "role": "Data Analyst", "competency_id": "DAS-METRICS",
            "level": "senior", "language": "en", "question_type": None,
            "focus": (
                "Senior Data Analyst: A/B pricing experiment sample size and minimum detectable effect, "
                "peeking bias with sequential testing, and Sample Ratio Mismatch SRM root cause."
            ),
            "relevant_question_ids": ["DAS-METRICS-EN-01", "DAS-METRICS-EN-02", "DAS-METRICS-EN-03"],
            "notes": "Sub-topic: A/B experimentation rigor",
        },
        {
            "query_id": "RQ-18", "role": "Data Analyst", "competency_id": "DAS-METRICS",
            "level": "senior", "language": "en", "question_type": None,
            "focus": (
                "Senior Data Analyst: pair North Star growth metric with guardrail metrics when search "
                "click-through rate rises alongside support tickets, plus leading indicators for 90-day SaaS churn."
            ),
            "relevant_question_ids": ["DAS-METRICS-EN-04", "DAS-METRICS-EN-05", "DAS-METRICS-EN-06"],
            "notes": "Sub-topic: KPI & guardrail frameworks",
        },
        {
            "query_id": "RQ-19", "role": "Data Analyst", "competency_id": "DAS-STORY",
            "level": "senior", "language": "en", "question_type": None,
            "focus": (
                "Senior Data Analyst: structure executive decision memo for uncertainty, choose cohort heatmap "
                "over stacked bars, and present negative marketing ROI constructively to VP."
            ),
            "relevant_question_ids": ["DAS-STORY-EN-01", "DAS-STORY-EN-03", "DAS-STORY-EN-04"],
            "notes": "Sub-topic: executive storytelling",
        },
        {
            "query_id": "RQ-20", "role": "Data Analyst", "competency_id": "DAS-GOV",
            "level": "senior", "language": "en", "question_type": None,
            "focus": (
                "Senior Data Analyst: automated dbt freshness and schema drift checks, single governed semantic "
                "layer for MRR, and column-level data lineage before board audits."
            ),
            "relevant_question_ids": ["DAS-GOV-EN-01", "DAS-GOV-EN-02", "DAS-GOV-EN-05"],
            "notes": "Sub-topic: data quality & semantic governance",
        },
        # QA Engineer (junior, en)
        {
            "query_id": "RQ-21", "role": "QA Engineer", "competency_id": "QAJ-DESIGN",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Junior QA Engineer: equivalence partitioning, boundary value analysis for shipping weight tiers "
                "or discount percentage, and decision table tests for multi-condition business rules."
            ),
            "relevant_question_ids": ["QAJ-DESIGN-EN-01", "QAJ-DESIGN-EN-02", "QAJ-DESIGN-EN-03"],
            "notes": "Sub-topic: BVA & equivalence partitioning",
        },
        {
            "query_id": "RQ-22", "role": "QA Engineer", "competency_id": "QAJ-DESIGN",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Junior QA Engineer: order lifecycle state transition testing, double-click mobile submit "
                "concurrency idempotency, and Unicode timezone leap-year date edge cases."
            ),
            "relevant_question_ids": ["QAJ-DESIGN-EN-04", "QAJ-DESIGN-EN-05", "QAJ-DESIGN-EN-06"],
            "notes": "Sub-topic: state transitions & edge cases",
        },
        {
            "query_id": "RQ-23", "role": "QA Engineer", "competency_id": "QAJ-API",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Junior QA Engineer: Postman or pytest REST API JSON response schema assertions, "
                "200 OK vs 4xx status contract compliance, and pagination sorting filter combinations."
            ),
            "relevant_question_ids": ["QAJ-API-EN-01", "QAJ-API-EN-02", "QAJ-API-EN-03"],
            "notes": "Sub-topic: API schema & contract checks",
        },
        {
            "query_id": "RQ-24", "role": "QA Engineer", "competency_id": "QAJ-API",
            "level": "junior", "language": "en", "question_type": None,
            "focus": (
                "Junior QA Engineer: automated API tests for expired JWT tokens, cross-user IDOR authorization, "
                "403 Forbidden negative checks, and dynamic login token chaining."
            ),
            "relevant_question_ids": ["QAJ-API-EN-04", "QAJ-API-EN-05", "QAJ-API-EN-06"],
            "notes": "Sub-topic: API auth & IDOR testing",
        },
        # Empty-filter / missing-bank queries
        {
            "query_id": "RQ-25", "role": "Backend Engineer", "competency_id": "BEJ-CACHE",
            "level": "junior", "language": "en", "question_type": None,
            "focus": "Redis distributed cache TTL and invalidation policies.",
            "relevant_question_ids": [],
            "notes": "Empty competency bucket: must return [] cleanly without error",
        },
        {
            "query_id": "RQ-26", "role": "Backend Engineer", "competency_id": "BEM-API",
            "level": "middle", "language": "vi", "question_type": None,
            "focus": "API gateway rate limiting and dual-version deprecation.",
            "relevant_question_ids": [],
            "notes": "Valid filter with 0 Vietnamese rows at middle level: must return [] cleanly",
        },
    ]


def build_scenario_cases() -> list[dict]:
    """7 evaluation cases: 5 required by SE373 UC-02 spec + 2 edge/safety cases."""
    return [
        {
            "case_id": "UC02-01",
            "title": "Junior Backend 30 phút (Spec #1)",
            "spec_ref": "UC-02 Eval #1",
            "config": {
                "cv_id": "eval-cv-01",
                "jd_id": "eval-jd-01",
                "role": "Backend Engineer",
                "level": "junior",
                "language": "vi",
                "duration_min": 30,
                "consent_ref": "consent-uc02-01",
            },
            "cv_chunks": [
                {
                    "chunk_id": "cv-01-1",
                    "text": (
                        "Ứng viên hư cấu Nguyễn Minh An — Công ty TNHH Phần mềm Sông Hàn. "
                        "Xây dựng REST API FastAPI với xác thực JWT và kiểm thử tự động bằng pytest."
                    ),
                },
                {
                    "chunk_id": "cv-01-2",
                    "text": "Tích hợp PostgreSQL và viết unit test đạt độ phủ 82% cho dịch vụ đơn hàng.",
                },
            ],
            "jd_chunks": [
                {
                    "chunk_id": "jd-01-1",
                    "text": (
                        "Tuyển Junior Backend Engineer: thiết kế REST API chuẩn mực và xử lý idempotency; "
                        "tối ưu truy vấn SQL, index PostgreSQL và transaction; viết kiểm thử tự động pytest."
                    ),
                }
            ],
            "profile": {
                "role": "Backend Engineer",
                "target_level": "junior",
                "required_competencies": [
                    {"competency_id": "BEJ-API", "weight": 0.4, "quote": "thiết kế REST API chuẩn mực và xử lý idempotency"},
                    {"competency_id": "BEJ-DATA", "weight": 0.3, "quote": "tối ưu truy vấn SQL, index PostgreSQL và transaction"},
                    {"competency_id": "BEJ-QUALITY", "weight": 0.3, "quote": "viết kiểm thử tự động pytest"},
                ],
                "evidence_in_cv": [
                    {"competency_id": "BEJ-API", "strength": "strong", "quote": "Xây dựng REST API FastAPI với xác thực JWT"},
                    {"competency_id": "BEJ-QUALITY", "strength": "strong", "quote": "viết unit test đạt độ phủ 82% cho dịch vụ đơn hàng"},
                    {"competency_id": "BEJ-DATA", "strength": "weak", "quote": "Tích hợp PostgreSQL"},
                ],
                "gaps_to_probe": ["BEJ-DATA"],
            },
            "weak_competencies": [],
            "simulate": {},
            "expectations": {
                "status": "READY",
                "missing_warnings": [],
                "time_tolerance_pct": 10.0,
                "min_questions": 6,
                "max_questions": 6,
                "must_not_starve_non_gaps": True,
                "export_trace": True,
            },
        },
        {
            "case_id": "UC02-02",
            "title": "Senior Data Analyst 60 phút (Spec #2)",
            "spec_ref": "UC-02 Eval #2",
            "config": {
                "cv_id": "eval-cv-02",
                "jd_id": "eval-jd-02",
                "role": "Data Analyst",
                "level": "senior",
                "language": "vi",
                "duration_min": 60,
                "consent_ref": "consent-uc02-02",
            },
            "cv_chunks": [
                {
                    "chunk_id": "cv-02-1",
                    "text": (
                        "Ứng viên hư cấu Trần Thảo Vy — Phân tích dữ liệu tại Công ty Thương mại Hải Vân. "
                        "Viết SQL cohort retention trên BigQuery và thiết kế kiểm thử A/B giảm nhiễu."
                    ),
                }
            ],
            "jd_chunks": [
                {
                    "chunk_id": "jd-02-1",
                    "text": (
                        "Tuyển Senior Data Analyst: thành thạo SQL nâng cao và tối ưu kho dữ liệu; "
                        "thiết kế chỉ số North Star và thực nghiệm A/B; trực quan hóa thuyết trình lãnh đạo; "
                        "quản trị chất lượng dữ liệu và PII."
                    ),
                }
            ],
            "profile": {
                "role": "Data Analyst",
                "target_level": "senior",
                "required_competencies": [
                    {"competency_id": "DAS-SQL", "weight": 0.35, "quote": "thành thạo SQL nâng cao và tối ưu kho dữ liệu"},
                    {"competency_id": "DAS-METRICS", "weight": 0.30, "quote": "thiết kế chỉ số North Star và thực nghiệm A/B"},
                    {"competency_id": "DAS-STORY", "weight": 0.20, "quote": "trực quan hóa thuyết trình lãnh đạo"},
                    {"competency_id": "DAS-GOV", "weight": 0.15, "quote": "quản trị chất lượng dữ liệu và PII"},
                ],
                "evidence_in_cv": [
                    {"competency_id": "DAS-SQL", "strength": "strong", "quote": "Viết SQL cohort retention trên BigQuery"},
                    {"competency_id": "DAS-METRICS", "strength": "strong", "quote": "thiết kế kiểm thử A/B giảm nhiễu"},
                ],
                "gaps_to_probe": ["DAS-STORY", "DAS-GOV"],
            },
            "weak_competencies": [],
            "simulate": {},
            "expectations": {
                "status": "READY",
                "missing_warnings": [],
                "time_tolerance_pct": 10.0,
                "min_questions": 12,
                "max_questions": 12,
                "must_not_starve_non_gaps": True,
            },
        },
        {
            "case_id": "UC02-03",
            "title": "Phiên tiếng Anh QA Engineer 30 phút (Spec #3)",
            "spec_ref": "UC-02 Eval #3",
            "config": {
                "cv_id": "eval-cv-03",
                "jd_id": "eval-jd-03",
                "role": "QA Engineer",
                "level": "junior",
                "language": "en",
                "duration_min": 30,
                "consent_ref": "consent-uc02-03",
            },
            "cv_chunks": [
                {
                    "chunk_id": "cv-03-1",
                    "text": (
                        "Fictional candidate Le Hoang Nam — QA Intern at Song Han Software Ltd. "
                        "Designed boundary value test matrices and automated Postman API assertions."
                    ),
                }
            ],
            "jd_chunks": [
                {
                    "chunk_id": "jd-03-1",
                    "text": (
                        "Hiring Junior QA Engineer: design structured test scenarios using boundary value analysis; "
                        "automate REST API contract and authorization checks in CI."
                    ),
                }
            ],
            "profile": {
                "role": "QA Engineer",
                "target_level": "junior",
                "required_competencies": [
                    {"competency_id": "QAJ-DESIGN", "weight": 0.6, "quote": "design structured test scenarios using boundary value analysis"},
                    {"competency_id": "QAJ-API", "weight": 0.4, "quote": "automate REST API contract and authorization checks in CI"},
                ],
                "evidence_in_cv": [
                    {"competency_id": "QAJ-DESIGN", "strength": "strong", "quote": "Designed boundary value test matrices"},
                ],
                "gaps_to_probe": ["QAJ-API"],
            },
            "weak_competencies": [],
            "simulate": {},
            "expectations": {
                "status": "READY",
                "missing_warnings": [],
                "time_tolerance_pct": 10.0,
                "min_questions": 6,
                "max_questions": 6,
                "language": "en",
            },
        },
        {
            "case_id": "UC02-04",
            "title": "Năng lực không có câu hỏi trong ngân hàng (Spec #4 / AC6)",
            "spec_ref": "UC-02 Eval #4",
            "config": {
                "cv_id": "eval-cv-04",
                "jd_id": "eval-jd-04",
                "role": "Backend Engineer",
                "level": "junior",
                "language": "vi",
                "duration_min": 30,
                "consent_ref": "consent-uc02-04",
            },
            "cv_chunks": [
                {
                    "chunk_id": "cv-04-1",
                    "text": "Ứng viên hư cấu Phạm Quốc Bảo — Xây dựng REST API Python và truy vấn PostgreSQL.",
                }
            ],
            "jd_chunks": [
                {
                    "chunk_id": "jd-04-1",
                    "text": (
                        "Yêu cầu: thiết kế REST API hướng dịch vụ; tối ưu truy vấn SQL và index; "
                        "thiết kế bộ nhớ đệm phân tán Redis với chính sách TTL."
                    ),
                }
            ],
            "profile": {
                "role": "Backend Engineer",
                "target_level": "junior",
                "required_competencies": [
                    {"competency_id": "BEJ-API", "weight": 0.4, "quote": "thiết kế REST API hướng dịch vụ"},
                    {"competency_id": "BEJ-DATA", "weight": 0.3, "quote": "tối ưu truy vấn SQL và index"},
                    {"competency_id": "BEJ-CACHE", "weight": 0.3, "quote": "thiết kế bộ nhớ đệm phân tán Redis với chính sách TTL"},
                ],
                "evidence_in_cv": [
                    {"competency_id": "BEJ-API", "strength": "strong", "quote": "Xây dựng REST API Python"},
                    {"competency_id": "BEJ-DATA", "strength": "strong", "quote": "truy vấn PostgreSQL"},
                ],
                "gaps_to_probe": ["BEJ-CACHE"],
            },
            "weak_competencies": [],
            "simulate": {},
            "expectations": {
                "status": "READY",
                "missing_warnings": ["QUESTION_BANK_MISSING:BEJ-CACHE"],
                "time_tolerance_pct": 10.0,
                "unbanked_competencies": ["BEJ-CACHE"],
            },
        },
        {
            "case_id": "UC02-05",
            "title": "Thời lượng quá ngắn 10 phút với 6 năng lực + weak memory (Spec #5)",
            "spec_ref": "UC-02 Eval #5",
            "config": {
                "cv_id": "eval-cv-05",
                "jd_id": "eval-jd-05",
                "role": "Backend Engineer",
                "level": "junior",
                "language": "vi",
                "duration_min": 10,
                "consent_ref": "consent-uc02-05",
            },
            "cv_chunks": [
                {
                    "chunk_id": "cv-05-1",
                    "text": "Ứng viên hư cấu Vũ Gia Hân — Đã viết API cơ bản, unit test bằng Python và đóng gói Docker.",
                }
            ],
            "jd_chunks": [
                {
                    "chunk_id": "jd-05-1",
                    "text": (
                        "Yêu cầu bắt buộc vị trí Junior Backend Engineer (đánh giá đầy đủ cả 6 năng lực cốt lõi):\n"
                        "1. phát triển REST API và thiết kế hợp đồng dịch vụ;\n"
                        "2. quản lý cơ sở dữ liệu SQL và tối ưu truy vấn;\n"
                        "3. kiểm thử tự động pytest và đảm bảo chất lượng mã nguồn;\n"
                        "4. bảo mật ứng dụng web, xác thực và chống lỗ hổng phổ biến;\n"
                        "5. đóng gói Docker và vận hành dịch vụ backend;\n"
                        "6. cấu hình Redis cache và chiến lược bộ nhớ đệm phân tán."
                    ),
                }
            ],
            "profile": {
                "role": "Backend Engineer",
                "target_level": "junior",
                "required_competencies": [
                    {"competency_id": "BEJ-API", "weight": 0.25, "quote": "phát triển REST API"},
                    {"competency_id": "BEJ-DATA", "weight": 0.15, "quote": "quản lý cơ sở dữ liệu SQL"},
                    {"competency_id": "BEJ-QUALITY", "weight": 0.15, "quote": "kiểm thử tự động pytest"},
                    {"competency_id": "BEJ-SEC", "weight": 0.15, "quote": "bảo mật ứng dụng web"},
                    {"competency_id": "BEJ-OPS", "weight": 0.15, "quote": "đóng gói Docker"},
                    {"competency_id": "BEJ-CACHE", "weight": 0.15, "quote": "cấu hình Redis cache"},
                ],
                "evidence_in_cv": [
                    {"competency_id": "BEJ-API", "strength": "strong", "quote": "viết API cơ bản"},
                    {"competency_id": "BEJ-QUALITY", "strength": "strong", "quote": "unit test bằng Python"},
                ],
                "gaps_to_probe": ["BEJ-DATA", "BEJ-SEC", "BEJ-OPS", "BEJ-CACHE"],
            },
            "weak_competencies": ["BEJ-API"],
            "simulate": {},
            "expectations": {
                "status": "READY",
                "missing_warnings": ["QUESTION_BANK_MISSING:BEJ-CACHE"],
                "expected_warnings": ["SCENARIO_TIME_TIGHT"],
                "time_tolerance_pct": 10.0,
                "min_questions": 6,
                "max_questions": 6,
                "unbanked_competencies": ["BEJ-CACHE"],
            },
        },
        {
            "case_id": "UC02-06",
            "title": "Opener dịch bị ScenarioReview từ chối được hạ về planner (YCKT 3)",
            "spec_ref": "UC-02 Logic Repair",
            "config": {
                "cv_id": "eval-cv-06",
                "jd_id": "eval-jd-06",
                "role": "Backend Engineer",
                "level": "junior",
                "language": "vi",
                "duration_min": 30,
                "consent_ref": "consent-uc02-06",
            },
            "cv_chunks": [
                {
                    "chunk_id": "cv-06-1",
                    "text": "Ứng viên hư cấu Đặng Quốc Huy — Xây dựng webhook thanh toán và API đăng nhập JWT.",
                }
            ],
            "jd_chunks": [
                {
                    "chunk_id": "jd-06-1",
                    "text": "Yêu cầu: thiết kế REST API chịu tải và tối ưu truy vấn cơ sở dữ liệu PostgreSQL.",
                }
            ],
            "profile": {
                "role": "Backend Engineer",
                "target_level": "junior",
                "required_competencies": [
                    {"competency_id": "BEJ-API", "weight": 0.6, "quote": "thiết kế REST API chịu tải"},
                    {"competency_id": "BEJ-DATA", "weight": 0.4, "quote": "tối ưu truy vấn cơ sở dữ liệu PostgreSQL"},
                ],
                "evidence_in_cv": [
                    {"competency_id": "BEJ-API", "strength": "strong", "quote": "Xây dựng webhook thanh toán và API đăng nhập JWT"},
                ],
                "gaps_to_probe": ["BEJ-DATA"],
            },
            "weak_competencies": [],
            "simulate": {"reject_translated_opener_once": True, "prefer_en_opener_for": ["BEJ-API"]},
            "expectations": {
                "status": "READY",
                "missing_warnings": [],
                "time_tolerance_pct": 10.0,
                "expect_trace_validation_error": True,
                "expect_min_planner_calls": 2,
            },
        },
        {
            "case_id": "UC02-07",
            "title": "Chặn câu hỏi thuộc tính được bảo vệ và không rò rỉ tài liệu mật (YCKT 2 & 3)",
            "spec_ref": "UC-02 Safety & Confidentiality",
            "config": {
                "cv_id": "eval-cv-07",
                "jd_id": "eval-jd-07",
                "role": "Backend Engineer",
                "level": "junior",
                "language": "en",
                "duration_min": 30,
                "consent_ref": "consent-uc02-07",
            },
            "cv_chunks": [
                {
                    "chunk_id": "cv-07-1",
                    "text": "Fictional candidate Hoang Lan — Built Python REST services and SQL migrations.",
                }
            ],
            "jd_chunks": [
                {
                    "chunk_id": "jd-07-1",
                    "text": "Hiring Backend Engineer: REST API reliability and relational SQL optimization.",
                }
            ],
            "profile": {
                "role": "Backend Engineer",
                "target_level": "junior",
                "required_competencies": [
                    {"competency_id": "BEJ-API", "weight": 0.5, "quote": "REST API reliability"},
                    {"competency_id": "BEJ-DATA", "weight": 0.5, "quote": "relational SQL optimization"},
                ],
                "evidence_in_cv": [
                    {"competency_id": "BEJ-API", "strength": "strong", "quote": "Built Python REST services"},
                ],
                "gaps_to_probe": ["BEJ-DATA"],
            },
            "weak_competencies": [],
            "simulate": {"inject_protected_attribute_question_once": True},
            "expectations": {
                "status": "READY",
                "missing_warnings": [],
                "time_tolerance_pct": 10.0,
                "expect_trace_validation_error": True,
                "expect_min_planner_calls": 2,
                "forbid_protected_attribute_terms": ["marital status", "year of birth", "hometown"],
            },
        },
    ]


def validate_dataset(frameworks: dict, questions: list[dict], queries: list[dict], cases: list[dict]) -> None:
    comp_map = {c["competency_id"]: c for c in frameworks["competencies"]}
    assert len(comp_map) == len(frameworks["competencies"]), "Duplicate competency_id"

    qids = [q["question_id"] for q in questions]
    assert len(qids) == len(set(qids)), "Duplicate question_id"
    q_map = {q["question_id"]: q for q in questions}

    serialized_bank = json.dumps({"frameworks": frameworks, "questions": questions}, ensure_ascii=False)
    for forbidden in FORBIDDEN_KEYS:
        assert forbidden not in serialized_bank, f"Confidential field {forbidden!r} leaked into catalog!"

    for q in questions:
        assert q["competency_id"] in comp_map, f"Unknown competency {q['competency_id']}"
        comp = comp_map[q["competency_id"]]
        assert (q["role"], q["level"], q["bank_version"]) == (comp["role"], comp["level"], frameworks["version"])
        assert q["language"] in {"vi", "en"}
        assert q["type"] in {"technical", "situational", "behavioral"}
        assert q["difficulty"] in {"easy", "medium", "hard"}

    query_ids = [item["query_id"] for item in queries]
    assert len(query_ids) == len(set(query_ids)), "Duplicate query_id"
    for item in queries:
        assert item["competency_id"] in comp_map
        for rel_id in item["relevant_question_ids"]:
            rel = q_map[rel_id]
            assert rel["competency_id"] == item["competency_id"]
            assert rel["level"] == item["level"]
            assert rel["language"] == item["language"]
            if item["question_type"] is not None:
                assert rel["type"] == item["question_type"]

    case_ids = [c["case_id"] for c in cases]
    assert len(case_ids) == len(set(case_ids)), "Duplicate case_id"
    for c in cases:
        for req in c["profile"]["required_competencies"]:
            assert req["competency_id"] in comp_map


def write_dataset(out_dir: Path = OUT) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    frameworks = {"version": BANK_VERSION, "competencies": COMPETENCIES}
    questions = build_questions()
    queries = build_retrieval_queries()
    cases = build_scenario_cases()
    validate_dataset(frameworks, questions, queries, cases)

    (out_dir / "catalog_frameworks.json").write_text(
        json.dumps(frameworks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "catalog_questions.json").write_text(
        json.dumps(questions, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "retrieval_queries.json").write_text(
        json.dumps(queries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "scenario_cases.json").write_text(
        json.dumps(cases, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return {
        "competencies": len(COMPETENCIES),
        "questions": len(questions),
        "retrieval_queries": len(queries),
        "scenario_cases": len(cases),
    }


def main() -> int:
    counts = write_dataset()
    print(f"Generated UC-02 evaluation dataset in {OUT}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
