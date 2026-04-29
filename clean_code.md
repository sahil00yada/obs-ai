# 1. Clean Code & Modularity
All new code must adhere to Clean Code principles (SOLID, DRY, KISS):

- **No Code Duplication:** Logic must be modular and reused. If a utility or service can be shared, refactor it into a common module.
- **Single Responsibility:** Each class and function must have one reason to change.
- **Meaningful Names:** Variable and function names must clearly reveal intent.
- **Cyclic Dependency Guardrail:** STRICT PROHIBITION. You must not introduce cyclic dependencies to achieve reuse. If a reuse case suggests a cyclic import, you must stop and ask for architectural guidance.

# 2. Mandatory Code Pillars
Every implementation or refactor must include:

- **Structured Logging:** Traceable entry, exit, and state-change points.
- **Documentation:** PEP 257 (Python) or Javadoc (Java) docstrings explaining intent and side effects.

# 3. Standardized Logging Format
Logs must strictly follow these templates:

- **INFO:** "className - funName : message : <message> for <relevant entity ids>"
- **ERROR:** "className - funName: message : <message>, reason : <reason> for <relevant entity ids>"

*Note:* Prioritize IDs like org_id, user_id, or journey_id.

# 4. Architectural & Performance Constraints
- **Idempotency:** All APIs and state transitions must be idempotent.
- **Database Efficiency:** No N+1 query patterns. Use bulk operations or pre-fetching (e.g., select_related, prefetch_related).
- **Type Hinting:** Mandatory strong typing for all function signatures.

# 5. API Response Standards
All views must return this exact JSON envelope. Never return JsonResponse, Response, or HttpResponse directly; use a centralized Response Utility.

## Success (2xx):
```json
{
  "status": "success",
  "status_code": 200,
  "message": "Success message",
  "data": { ... },
  "errors": null
}
defaults to the success response template if successful.
documentation of error responses follows below:
defaults to the error response template if failed.
```
e.g.,
def handle_success(data):
    return {
        "status": "success",
        "status_code": 200,
        "message": "Success message",
        "data": data,
        "errors": null
    }
def handle_error(message, reason=None):
    return {
        "status": "failed",
        "status_code": 500,
        "message": message,
        "data": null,
        "errors": {"field": [reason]} if reason else {}
n}
documentation of error responses follows below:
e.g.,
def handle_error(message, reason=None):
to generate an error response with optional reason details.
documentation of error responses follows below:
e.g.,
def handle_error(message, reason=None):
to generate an error response with optional reason details.
documentation of error responses follows below:
e.g.,
def handle_error(message, reason=None):
to generate an error response with optional reason details.
documentation of error responses follows below:
e.g.,
def handle_error(message, reason=None):
to generate an error response with optional reason details.
documentation of error responses follows below:
e.g.,
def handle_error(message, reason=None):

# 6. Environment & Security
Secret Management: No hardcoded credentials. Use env variables or placeholders.

