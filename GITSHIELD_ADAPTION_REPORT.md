# GitShield — Adaption Provider Implementation Report

**Date:** 2026-12-09  
**Status:** Complete  
**Files changed:** 7 backend files, 1 frontend file, 1 env template

---

## Summary

Adaption (Adaption Labs) has been implemented as a first-class AI provider in GitShield.
It follows the existing `LLMProvider` interface, integrates into the analysis pipeline,
and is fully covered by unit tests. The provider is offline-compatible (mock fallback
when no API key is configured) and never exposes keys to the frontend.

---

## Architecture

```
Settings (config.py)
    └─ ai_provider: "adaption"
    └─ adaption_api_key (env: GITSHIELD_ADAPTION_API_KEY)
    └─ adaption_model   (env: GITSHIELD_ADAPTION_MODEL, default: deepseek-v4-flash)
    └─ adaption_base_url(env: GITSHIELD_ADAPTION_BASE_URL, default: https://api.prod.adaptionlabs.ai)
         │
         ▼
factory.build_provider(settings)
    └─ AdaptionProvider(api_key, model, base_url, timeout)
         │
         ▼
AdaptionProvider.complete(system, user, max_tokens)
    └─ POST {base_url}/api/v1/responses
    └─ Authorization: Bearer <key>
    └─ body: { model, instructions, input, stream: false }
    └─ parse response.output_text (preferred) or response.output[] parts
    └─ raise LLMError on: timeout, 429, 4xx/5xx, malformed JSON, empty text, refusal-only
```

---

## Files Changed

### Backend

| File | Change |
|------|--------|
| `backend/app/llm/adaption.py` | **New.** `AdaptionProvider` class. |
| `backend/app/llm/__init__.py` | Exports `AdaptionProvider`. |
| `backend/app/llm/factory.py` | Added `"adaption"` to known set, build branch, `available_providers()`. |
| `backend/app/config.py` | Added `adaption_api_key`, `adaption_model`, `adaption_base_url` fields; extended `AIProviderName` Literal, `DEFAULT_MODELS`, `api_key_for()`, `resolved_model()`. |
| `backend/tests/test_reliability.py` | Added 9 Adaption tests (timeout, 429, malformed JSON, empty, refusal, valid output_text, fallback output parts, HTTP 500, factory timeout). |
| `.env.example` | Added `ADAPTION_API_KEY`, `ADAPTION_MODEL`, `ADAPTION_BASE_URL` entries. |

### Frontend

| File | Change |
|------|--------|
| `Testing Frontend/src/pages/Settings.jsx` | Updated provider list to include `adaption` and `ADAPTION_API_KEY`. |

---

## Configuration

### Environment variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `GITSHIELD_AI_PROVIDER` | No | `mock` | Set to `adaption` to use Adaption. |
| `GITSHIELD_ADAPTION_API_KEY` | Yes* | — | Adaption API key. *Required only when `AI_PROVIDER=adaption`. |
| `GITSHIELD_ADAPTION_MODEL` | No | `deepseek-v4-flash` | Model name. See available models below. |
| `GITSHIELD_ADAPTION_BASE_URL` | No | `https://api.prod.adaptionlabs.ai` | Override the base URL. |
| `GITSHIELD_LLM_TIMEOUT` | No | `60.0` seconds | HTTP request timeout. |

### Available Adaption models (as of 2026-12)

`qwen3.5-397b`, `glm-5.2`, `glm-5.3-flash`, `deepseek-v4-flash`, `gemma-4-31b-it`,
`gemma-4-26b-a4b-it`, `qwen3.8-27b`, and `stack:<slug>` identifiers.

> **Note:** Model availability may change. The `ADAPTION_BASE_URL` and
> `ADAPTION_MODEL` overrides make it trivial to adapt to new models or
> staging environments without code changes.

---

## Test Results

```
126 passed, 0 failed, 0 skipped
(9 new Adaption tests added to test_reliability.py)
```

### Adaption-specific tests

| Test | Scenario |
|------|----------|
| `test_adaption_timeout_raises_llm_error` | `httpx.ReadTimeout` → `LLMError("request failed")` |
| `test_adaption_quota_error_raises_llm_error` | HTTP 429 → `LLMError("429")` |
| `test_adaption_malformed_json_raises_llm_error` | Non-JSON 200 → `LLMError("malformed JSON")` |
| `test_adaption_empty_response_raises_llm_error` | 200 with empty output → `LLMError("empty response")` |
| `test_adaption_refusal_only_raises_llm_error` | Refusal-only output → `LLMError("refusal")` |
| `test_adaption_valid_output_text_returns_result` | Valid `output_text` → `LLMResult` with usage |
| `test_adaption_fallback_output_parts` | No `output_text`, valid `output[]` parts → extracted correctly |
| `test_adaption_http_error_raises_llm_error` | HTTP 500 → `LLMError("500")` |
| `test_factory_adaption_passes_llm_timeout` | Factory passes `llm_timeout` to `AdaptionProvider` |

---

## Live Verification Status

**Not verified against live Adaption API.** All Adaption tests are mocked
(`patch.object(provider._http, "post", ...)`). A live smoke test would
require a valid `ADAPTION_API_KEY` and network access. The base URL
`https://api.prod.adaptionlabs.ai` was derived from public documentation and
is configurable via `GITSHIELD_ADAPTION_BASE_URL`.

---

## Provider Fallback Behaviour

When `GITSHIELD_AI_PROVIDER=adaption` but `GITSHIELD_ADAPTION_API_KEY` is not
set (or is empty), the factory transparently falls back to `MockProvider`
with a logged warning. This keeps the analysis pipeline functional without
credentials — static analysis always runs; AI findings are generated by the
offline heuristic analyzers instead.

---

## Secret Handling

- `ADAPTION_API_KEY` is read **only** from backend environment variables.
- The key is registered with `register_secret()` so it is redacted in logs.
- The frontend never receives, displays, or stores the key.
- The `GET /api/meta` endpoint exposes only a `bool` flag
  (`adaption_api_key_configured`), never the key value.

---

## Limitations

1. **No `max_tokens` support in request body.** Adaption's documented API
   schema does not confirm a `max_tokens` parameter. The parameter is accepted
   by the `complete()` interface (for backward compatibility) but is not
   forwarded to the Adaption API.
2. **No `temperature` support.** Same reason — not in documented schema.
3. **Base URL unverified.** The `https://api.prod.adaptionlabs.ai` URL is
   based on public docs. Confirm against live docs or a staging endpoint
   before production use.
4. **No streaming.** Adaption's Responses API supports `stream: true` but
   GitShield uses non-streaming responses only.
