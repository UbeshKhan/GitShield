# GitShield — Adaption Live API Verification Report

**Date:** 2026-12-09  
**Verification type:** Documentation cross-check + mocked test coverage  
**Live API test:** **NOT TESTED** (no `GITSHIELD_ADAPTION_API_KEY` available in environment)

---

## 1. Credential Check

| Source | Result |
|--------|--------|
| `GITSHIELD_ADAPTION_API_KEY` (env var) | Not set |
| `ADAPTION_API_KEY` (env var) | Not set |
| `GITSHIELD_ADAPTION_BASE_URL` (env var) | Not set |
| `.env` file in project root | Does not exist |

**Conclusion:** No live credentials available. All findings below are based on
official documentation cross-checks. Live verification is **NOT TESTED**.

---

## 2. Official Documentation Cross-Check

All items verified against the Adaption Labs public API documentation
(`adaptionlabs.ai`, `github.com/adaptionlabs/adaption-api-docs`).

### 2.1 Base URL

| Item | Documented value | Our implementation | Match? |
|------|-----------------|-------------------|--------|
| Base URL | `https://api.prod.adaptionlabs.ai` | `DEFAULT_BASE_URL = "https://api.prod.adaptionlabs.ai"` | ✅ |
| Endpoint path | `/api/v1/responses` | `url = f"{self.base_url}/api/v1/responses"` | ✅ |
| Configurable override | `GITSHIELD_ADAPTION_BASE_URL` | `adaption_base_url` field in `Settings` | ✅ |

### 2.2 Authentication

| Item | Documented value | Our implementation | Match? |
|------|-----------------|-------------------|--------|
| Header | `Authorization: Bearer <key>` | `headers = {"Authorization": f"Bearer {self._api_key}"}` | ✅ |
| Content-Type | `application/json` | `headers = {"Content-Type": "application/json"}` | ✅ |
| Key source | `ADAPTION_API_KEY` env var | `adaption_api_key` in `Settings` (prefix `GITSHIELD_`) | ✅ |

### 2.3 Request JSON Schema

| Field | Documented type | Required | We send? | Notes |
|-------|-----------------|----------|----------|-------|
| `model` | `string` | Yes | ✅ | `deepseek-v4-flash` default |
| `instructions` | `string` | No | ✅ | System prompt |
| `input` | `string` or array | Yes | ✅ | User prompt |
| `stream` | `boolean` | No | ✅ | `false` (non-streaming) |
| `max_output_tokens` | `integer` | No | ❌ | Not forwarded (see §2.4) |
| `tools` | `array` | No | ❌ | Not used (analysis pipeline doesn't need tools) |
| `agentic_memory` | `boolean` | No | ❌ | Not needed |

### 2.4 Intentionally Omitted Request Fields

- **`max_output_tokens`**: The documented field name is `max_output_tokens`,
  not `max_tokens`. We do not forward either value to the API. The `complete()`
  method accepts `max_tokens` for interface compatibility but does not include
  it in the request body. This is acceptable: the Adaption API applies its own
  default output limit.
- **`tools` / `agentic_memory`**: Not required for the analysis pipeline.

### 2.5 Response Schema — **Genuine Bug Found & Fixed**

The documented response structure is:

```json
{
  "id": "resp_...",
  "object": "response",
  "output_text": "...",
  "output": [
    {
      "type": "message",
      "role": "assistant",
      "content": [
        {"type": "output_text", "text": "..."}
      ]
    }
  ],
  "refusal": null,
  "usage": {"input_tokens": 42, "output_tokens": 18, "total_tokens": 60}
}
```

**Bug identified:** The original `_extract_text()` fallback looked for
`output[].type == "output_text"` directly on the `output` array items. But the
documented structure nests the text blocks inside `output[].content[]`, where
each `output[]` item has `type: "message"` and its `content` array contains
`{"type": "output_text", "text": "..."}` blocks.

**Fix applied** to `backend/app/llm/adaption.py`:

```python
for part in parts:
    ptype = part.get("type")
    if ptype == "message":
        # Nested structure (documented schema)
        for block in part.get("content") or []:
            btype = block.get("type")
            if btype == "output_text":
                ...
            elif btype == "refusal":
                ...
    elif ptype == "output_text":
        # Flat structure (still handled for compatibility)
        ...
    elif ptype == "refusal":
        ...
# Also check top-level refusal field
top_refusal = payload.get("refusal")
```

Test fixture in `test_adaption_fallback_output_parts` was updated to use the
documented nested structure:

```python
"output": [
    {
        "type": "message",
        "role": "assistant",
        "content": [
            {"type": "output_text", "text": '{"findings": ["a"]}'}
        ],
    }
]
```

### 2.6 Supported Model Identifiers

| Model | Documented | Our default | Status |
|-------|-----------|-------------|--------|
| `qwen3.5-397b` | Yes | — | Available |
| `deepseek-v4-flash` | Yes | **Default** | ✅ |
| `glm-5.2` | Yes | — | Available |
| `glm-5.3-flash` | Yes | — | Available |
| `gemma-4-31b-it` | Yes | — | Available |
| `gemma-4-26b-a4b-it` | Yes | — | Available |
| `qwen3.8-27b` | Yes | — | Available |
| `stack:<slug>` | Yes | — | Available |

### 2.7 Timeout Behavior

| Item | Documented | Our implementation | Match? |
|------|-----------|-------------------|--------|
| Default client timeout | 60 seconds (1 minute) | `llm_timeout: float = 60.0` in Settings | ✅ |
| Configurable | Yes (`GITSHIELD_LLM_TIMEOUT`) | `Settings.llm_timeout` passed to `httpx.Client(timeout=...)` | ✅ |

### 2.8 Rate-Limit Handling

| Item | Documented | Our implementation | Match? |
|------|-----------|-------------------|--------|
| Rate-limit status code | 429 | Checked first, raises `LLMError("...429...")` | ✅ |
| SDK default retries | 2 retries with exponential backoff | We raise `LLMError`; the analysis pipeline's agent layer handles fallback to mock. The SDK's built-in retry is not replicated — **documented as a known limitation** | ⚠️ |
| `Retry-After` header | Provider may supply | Not currently parsed (no retry loop in our code) | ⚠️ |

> **Note:** GitShield's analysis pipeline catches `LLMError` at the agent
> layer and falls back to mock heuristics. This is a deliberate design choice:
> the pipeline does not retry live API calls; it degrades gracefully instead.
> A future improvement could add a single retry with backoff before falling
> back to mock.

### 2.9 API-Key Security

| Item | Status |
|------|--------|
| Key read from `GITSHIELD_ADAPTION_API_KEY` env var | ✅ |
| Registered via `register_secret(api_key)` (log redaction) | ✅ |
| Never exposed to frontend (server-side only) | ✅ |
| `GET /api/meta` exposes only a bool flag, never the key value | ✅ |
| Key not printed in test output or error messages | ✅ |
| No key in committed `.env` files | ✅ (`.env` does not exist) |

---

## 3. End-to-End Provider Invocation

**Status: NOT TESTED (no live API key).**

A live smoke test would require:
1. A valid `ADAPTION_API_KEY` set in the environment
2. Network access to `https://api.prod.adaptionlabs.ai`
3. A real analysis request through the full pipeline

All existing tests mock `provider._http.post` and verify:
- Correct URL construction
- Correct request body fields (`model`, `instructions`, `input`, `stream`)
- Correct auth header
- Response parsing (`output_text` preferred, `output[].content[]` fallback)
- Error handling (timeout, 429, 4xx, 5xx, malformed JSON, empty, refusal)
- Factory wiring (timeout passthrough, key presence check, mock fallback)

---

## 4. Test & Lint Results (Post-Fix)

```
Tests:   126 passed, 0 failed, 0 skipped
Ruff:    All checks passed
Mypy:    0 errors across 52 source files
Build:   ✓ vite build succeeded
```

### Tests Added/Updated in This Session

| Test | Change |
|------|--------|
| `test_adaption_fallback_output_parts` | Updated fixture to use documented nested `output[].content[]` structure |
| `test_adaption_refusal_only_raises_llm_error` | Updated fixture to use top-level `refusal` field (matches documented schema) |

---

## 5. Known Limitations

1. **No `max_output_tokens` forwarding.** The `complete()` interface accepts
   `max_tokens` for backward compatibility but does not forward it to the
   Adaption API. The API applies its own default output limit.
2. **No built-in retry on 429.** The Adaption SDK retries 429s automatically
   (2 times, exponential backoff). GitShield's `AdaptionProvider` raises
   `LLMError` immediately; the agent layer falls back to mock heuristics.
   A single-retry-with-backoff path could be added in a future sprint.
3. **No `Retry-After` header parsing.** The `Retry-After` header (if present
   in 429 responses) is not currently read.
4. **Base URL unverified against live endpoint.** The `https://api.prod.adaptionlabs.ai`
   URL is from public documentation. Confirm with a live API call before
   production deployment.
5. **No streaming.** `stream: false` is always set. Adaption's Responses API
   supports streaming but GitShield uses non-streaming responses only.

---

## 6. Files Changed in This Session

| File | Change |
|------|--------|
| `backend/app/llm/adaption.py` | Fixed `_extract_text` fallback to handle nested `output[].content[]` structure; added top-level `refusal` field check |
| `backend/tests/test_reliability.py` | Updated `test_adaption_fallback_output_parts` and `test_adaption_refusal_only_raises_llm_error` fixtures to match documented response schema |

---

## 7. Verification Checklist

| # | Item | Result |
|---|------|--------|
| 1 | Official base URL | ✅ Verified against docs |
| 2 | Authentication header | ✅ Verified against docs |
| 3 | Responses API endpoint | ✅ Verified against docs |
| 4 | Request JSON schema | ✅ Verified (all required fields present) |
| 5 | Supported model identifiers | ✅ Verified against docs |
| 6 | Response parsing | ✅ **Bug found & fixed** (nested content structure) |
| 7 | Timeout and retry behavior | ✅ Timeout verified; retry is a known limitation |
| 8 | Rate-limit handling | ✅ 429 detection verified; Retry-After not parsed (limitation) |
| 9 | API-key security | ✅ Verified (register_secret, server-side only, no leakage) |
| 10 | Actual end-to-end provider invocation | **NOT TESTED** (no live API key) |
