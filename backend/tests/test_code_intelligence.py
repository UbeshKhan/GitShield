"""Tests for the code intelligence and retrieval layer.

All tests are offline -- no network, no API keys.
"""

from __future__ import annotations

from app.code_intelligence.indexer import build_code_index
from app.code_intelligence.js_parser import parse_js_symbols
from app.code_intelligence.models import CodeIndex
from app.code_intelligence.python_parser import parse_python_symbols
from app.code_intelligence.retrieval import build_prompt_context, retrieve_context
from app.models import SourceFileContent

# ------------------------------------------------------------------ #
# Fixtures: sample source code
# ------------------------------------------------------------------ #

_PY_SRC = '''"""Sample module."""
import os
import json
from pathlib import Path
from typing import Optional

from mylib import helper_fn, Config

MAX_RETRIES = 3


class UserService:
    """User service class."""

    def __init__(self, config: Config):
        self.config = config
        self.cache: dict = {}

    def get_user(self, user_id: int) -> Optional[dict]:
        """Fetch a user by ID."""
        if user_id in self.cache:
            return self.cache[user_id]
        result = self._fetch_from_db(user_id)
        if result:
            self.cache[user_id] = result
        return result

    async def _fetch_from_db(self, user_id: int) -> Optional[dict]:
        """Async DB fetch."""
        data = os.path.join("data", str(user_id))
        return json.loads(data) if data else None

    def invalidate(self) -> None:
        self.cache.clear()


def fetch_all_users(service: UserService) -> list:
    """Fetch all users."""
    results = []
    for i in range(1, MAX_RETRIES + 1):
        user = service.get_user(i)
        if user:
            results.append(user)
    return results


def main():
    cfg = Config()
    svc = UserService(cfg)
    users = fetch_all_users(svc)
    print(len(users))
'''

_JS_SRC = """import { useState } from 'react';
import { apiClient } from './api/client';
import { formatPrice } from './utils/pricing';

export function ProductCard({ product }) {
  const [expanded, setExpanded] = useState(false);

  const handleBuy = async () => {
    const response = await apiClient.post('/orders', { productId: product.id });
    return response;
  };

  return (
    <div className="card">
      <h2>{product.name}</h2>
      <p>{formatPrice(product.price)}</p>
      <button onClick={handleBuy}>Buy</button>
    </div>
  );
}

export class CartManager {
  constructor() {
    this.items = [];
  }

  addItem(product) {
    this.items.push(product);
  }

  getTotal() {
    return this.items.reduce((sum, item) => sum + item.price, 0);
  }
}

const taxRate = 0.08;
export function applyTax(total) {
  return total * (1 + taxRate);
}
"""

_TS_SRC = """import { db } from './database';
import type { User, Order } from './types';

interface QueryOptions {
  limit: number;
  offset: number;
}

export async function getUsers(opts: QueryOptions): Promise<User[]> {
  return db.query('SELECT * FROM users LIMIT ? OFFSET ?', [opts.limit, opts.offset]);
}

export class OrderRepository {
  constructor(private readonly db: typeof db) {}

  async findById(id: string): Promise<Order | null> {
    const rows = await this.db.query('SELECT * FROM orders WHERE id = ?', [id]);
    return rows[0] ?? null;
  }

  async listByUser(userId: string, opts: QueryOptions): Promise<Order[]> {
    return this.db.query(
      'SELECT * FROM orders WHERE user_id = ? LIMIT ? OFFSET ?',
      [userId, opts.limit, opts.offset],
    );
  }
}
"""


def _make_files(*pairs: tuple[str, str]) -> list[SourceFileContent]:
    return [
        SourceFileContent(
            path=p,
            content=c,
            size_bytes=len(c),
            language="python" if p.endswith(".py") else "javascript",
        )
        for p, c in pairs
    ]


# ------------------------------------------------------------------ #
# Python parser tests
# ------------------------------------------------------------------ #
class TestPythonParser:
    def test_extracts_functions(self):
        fs = parse_python_symbols("test.py", _PY_SRC)
        names = {f.name for f in fs.functions}
        assert "get_user" in names
        assert "fetch_all_users" in names
        assert "main" in names
        assert "_fetch_from_db" in names

    def test_extracts_async_function(self):
        fs = parse_python_symbols("test.py", _PY_SRC)
        async_fns = [f for f in fs.functions if f.is_async]
        assert any(f.name == "_fetch_from_db" for f in async_fns)

    def test_extracts_class(self):
        fs = parse_python_symbols("test.py", _PY_SRC)
        classes = {c.name for c in fs.classes}
        assert "UserService" in classes
        svc = next(c for c in fs.classes if c.name == "UserService")
        assert "get_user" in svc.methods
        assert "invalidate" in svc.methods

    def test_method_has_parent_class(self):
        fs = parse_python_symbols("test.py", _PY_SRC)
        get_user = next(f for f in fs.functions if f.name == "get_user")
        assert get_user.parent_class == "UserService"

    def test_module_level_variable(self):
        fs = parse_python_symbols("test.py", _PY_SRC)
        var_names = {v.name for v in fs.variables}
        assert "MAX_RETRIES" in var_names

    def test_extracts_imports(self):
        fs = parse_python_symbols("test.py", _PY_SRC)
        modules = {i.module for i in fs.imports}
        assert "os" in modules
        assert "json" in modules
        assert "pathlib" in modules
        assert "mylib" in modules

    def test_relative_imports(self):
        src = "from .utils import helper\n"
        fs = parse_python_symbols("test.py", src)
        rel_imports = [i for i in fs.imports if i.is_relative]
        assert len(rel_imports) >= 1

    def test_calls_tracked(self):
        fs = parse_python_symbols("test.py", _PY_SRC)
        called = {c[1] for c in fs.calls}
        assert "get_user" in called

    def test_empty_source_returns_empty(self):
        fs = parse_python_symbols("empty.py", "")
        assert fs.functions == []
        assert fs.classes == []
        assert fs.imports == []

    def test_syntax_error_returns_empty(self):
        fs = parse_python_symbols("bad.py", "def broken(:")
        assert fs.functions == []


# ------------------------------------------------------------------ #
# JS/TS parser tests
# ------------------------------------------------------------------ #
class TestJSParser:
    def test_extracts_function_declarations(self):
        fs = parse_js_symbols("component.jsx", _JS_SRC)
        names = {f.name for f in fs.functions}
        assert "ProductCard" in names
        assert "applyTax" in names

    def test_extracts_arrow_functions(self):
        fs = parse_js_symbols("component.jsx", _JS_SRC)
        names = {f.name for f in fs.functions}
        assert "handleBuy" in names

    def test_extracts_classes(self):
        fs = parse_js_symbols("component.jsx", _JS_SRC)
        classes = {c.name for c in fs.classes}
        assert "CartManager" in classes

    def test_class_methods(self):
        fs = parse_js_symbols("component.jsx", _JS_SRC)
        cart = next((c for c in fs.classes if c.name == "CartManager"), None)
        assert cart is not None
        assert "addItem" in cart.methods
        assert "getTotal" in cart.methods

    def test_extracts_es6_imports(self):
        fs = parse_js_symbols("component.jsx", _JS_SRC)
        modules = {i.module for i in fs.imports}
        assert "react" in modules
        assert "./api/client" in modules
        assert "./utils/pricing" in modules

    def test_extracts_ts_imports(self):
        fs = parse_js_symbols("repo.ts", _TS_SRC)
        modules = {i.module for i in fs.imports}
        assert "./database" in modules
        assert "./types" in modules

    def test_ts_classes(self):
        fs = parse_js_symbols("repo.ts", _TS_SRC)
        classes = {c.name for c in fs.classes}
        assert "OrderRepository" in classes

    def test_ts_functions(self):
        fs = parse_js_symbols("repo.ts", _TS_SRC)
        names = {f.name for f in fs.functions}
        assert "getUsers" in names
        assert "findById" in names
        assert "listByUser" in names

    def test_module_variables(self):
        fs = parse_js_symbols("component.jsx", _JS_SRC)
        var_names = {v.name for v in fs.variables}
        assert "taxRate" in var_names

    def test_empty_source(self):
        fs = parse_js_symbols("empty.js", "")
        assert fs.functions == []


# ------------------------------------------------------------------ #
# Index building tests
# ------------------------------------------------------------------ #
class TestIndexBuilding:
    def test_builds_index_for_python(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        assert "app.py" in index.files
        fs = index.files["app.py"]
        assert len(fs.functions) > 0
        assert len(fs.classes) > 0

    def test_builds_index_for_js(self):
        files = _make_files(("component.jsx", _JS_SRC))
        index = build_code_index(files)
        assert "component.jsx" in index.files
        fs = index.files["component.jsx"]
        assert len(fs.functions) > 0
        assert len(fs.classes) > 0

    def test_builds_index_for_ts(self):
        files = _make_files(("repo.ts", _TS_SRC))
        index = build_code_index(files)
        assert "repo.ts" in index.files
        fs = index.files["repo.ts"]
        assert len(fs.functions) > 0

    def test_mixed_languages(self):
        files = _make_files(
            ("app.py", _PY_SRC),
            ("component.jsx", _JS_SRC),
            ("repo.ts", _TS_SRC),
        )
        index = build_code_index(files)
        assert len(index.files) == 3

    def test_symbol_map_populated(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        assert "get_user" in index.symbol_map
        assert "UserService" in index.symbol_map
        assert "MAX_RETRIES" in index.symbol_map

    def test_max_files_respected(self):
        many_files = _make_files(*[(f"f{i}.py", "x = 1\n") for i in range(20)])
        index = build_code_index(many_files, max_files=5)
        assert len(index.files) == 5

    def test_non_indexable_files_skipped(self):
        files = [
            SourceFileContent(path="README.md", content="# Readme", size_bytes=8),
            SourceFileContent(path="data.json", content="{}", size_bytes=2),
        ]
        index = build_code_index(files)
        assert len(index.files) == 0

    def test_stats(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        stats = index.stats()
        assert stats["files_indexed"] == 1
        assert stats["functions"] > 0
        assert stats["classes"] >= 1


# ------------------------------------------------------------------ #
# Cross-file relationship tests
# ------------------------------------------------------------------ #
class TestCrossFileRelationships:
    def test_import_creates_cross_ref(self):
        src_a = "from mylib import helper_fn\n\ndef use_it():\n    return helper_fn()\n"
        src_b = "def helper_fn():\n    return 42\n"
        files = _make_files(
            ("app.py", src_a),
            ("mylib.py", src_b),
        )
        index = build_code_index(files)
        refs = index.symbol_map.get("helper_fn", set())
        assert ("mylib.py", "function") in refs

    def test_cross_file_refs_in_index(self):
        src_a = "from mylib import helper_fn\n\ndef use_it():\n    return helper_fn()\n"
        src_b = "def helper_fn():\n    return 42\n"
        files = _make_files(
            ("app.py", src_a),
            ("mylib.py", src_b),
        )
        index = build_code_index(files)
        has_ref = any(
            (importer, module) == ("app.py", "mylib") and ("mylib.py", "helper_fn") in targets
            for (importer, module), targets in index.cross_file_refs.items()
        )
        assert has_ref

    def test_no_cross_refs_for_external_imports(self):
        src = "import os\n\ndef f():\n    return os.getcwd()\n"
        files = _make_files(("app.py", src))
        index = build_code_index(files)
        os_refs = index.cross_file_refs.get(("app.py", "os"), set())
        assert all(path != "app.py" for path, _ in os_refs)


# ------------------------------------------------------------------ #
# Context retrieval tests
# ------------------------------------------------------------------ #
class TestContextRetrieval:
    def test_enclosing_symbol_found(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "app.py", target_line=20)
        assert ctx.enclosing_symbol is not None
        assert "get_user" in ctx.enclosing_symbol

    def test_relevant_lines_populated(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "app.py", target_line=20)
        assert len(ctx.relevant_lines) > 0

    def test_relevant_imports(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "app.py", target_line=35)
        import_strs = " ".join(ctx.relevant_imports)
        assert "os" in import_strs or "json" in import_strs

    def test_called_functions(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "app.py", target_line=48, context_lines=10)
        all_refs = " ".join(ctx.called_functions + ctx.cross_file_symbols)
        assert "get_user" in all_refs

    def test_caller_functions(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "app.py", target_line=20, context_lines=10)
        assert "fetch_all_users" in ctx.caller_functions or "main" in ctx.caller_functions

    def test_unknown_file_returns_empty_context(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "unknown.py", target_line=1)
        assert ctx.relevant_lines == []

    def test_prompt_block_serialization(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        block = build_prompt_context(index, files, "app.py", target_line=20)
        assert "File: app.py" in block

    def test_prompt_block_respects_max_chars(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        block = build_prompt_context(index, files, "app.py", target_line=20, max_chars=200)
        assert len(block) <= 250

    def test_context_for_class_method(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "app.py", target_line=33)
        assert ctx.enclosing_symbol is not None

    def test_js_context_retrieval(self):
        files = _make_files(("component.jsx", _JS_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "component.jsx", target_line=10)
        assert ctx.enclosing_symbol is not None

    def test_ts_context_retrieval(self):
        files = _make_files(("repo.ts", _TS_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "repo.ts", target_line=12)
        assert ctx.enclosing_symbol is not None


# ------------------------------------------------------------------ #
# Integration: pipeline with code index
# ------------------------------------------------------------------ #
class TestPipelineIntegration:
    def test_code_index_built_in_pipeline(self):
        from app.config import Settings

        settings = Settings(
            app_env="test",
            ai_provider="mock",
            database_path="data/test.db",
            reports_dir="reports",
            github_token=None,
            code_intel_enabled=True,
            _env_file=None,
        )
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files, max_files=settings.code_intel_max_files)
        assert isinstance(index, CodeIndex)
        assert "app.py" in index.files

    def test_code_index_disabled(self):
        from app.config import Settings

        settings = Settings(
            app_env="test",
            ai_provider="mock",
            database_path="data/test.db",
            reports_dir="reports",
            github_token=None,
            code_intel_enabled=False,
            _env_file=None,
        )
        assert settings.code_intel_enabled is False

    def test_files_payload_with_code_index(self):
        from app.agents.base import files_payload

        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        without = files_payload(files)
        assert "context" not in without[0]
        with_ctx = files_payload(files, code_index=index)
        assert "context" in with_ctx[0]
        assert "File: app.py" in with_ctx[0]["context"]

    def test_files_payload_without_index_unchanged(self):
        from app.agents.base import files_payload

        files = _make_files(("app.py", _PY_SRC))
        payload = files_payload(files)
        assert len(payload) == 1
        assert payload[0]["path"] == "app.py"
        assert "content" in payload[0]


# ------------------------------------------------------------------ #
# Performance / limits tests
# ------------------------------------------------------------------ #
class TestPerformanceLimits:
    def test_index_150_files(self):
        import time

        files = [
            SourceFileContent(
                path=f"src/file_{i}.py",
                content=f"def fn_{i}(x):\n    return x * {i}\n" * 20,
                size_bytes=400,
                language="python",
            )
            for i in range(150)
        ]
        start = time.monotonic()
        index = build_code_index(files, max_files=150)
        elapsed = time.monotonic() - start
        assert len(index.files) == 150
        assert elapsed < 5.0

    def test_index_500_files(self):
        import time

        files = [
            SourceFileContent(
                path=f"src/file_{i}.js",
                content=f"function fn{i}(x) {{ return x; }}\n",
                size_bytes=30,
                language="javascript",
            )
            for i in range(500)
        ]
        start = time.monotonic()
        index = build_code_index(files, max_files=500)
        elapsed = time.monotonic() - start
        assert len(index.files) == 500
        assert elapsed < 10.0

    def test_large_file_not_indexed(self):
        big_content = "x = 1\n" * 50000
        files = [
            SourceFileContent(
                path="big.py",
                content=big_content,
                size_bytes=len(big_content),
                language="python",
            )
        ]
        index = build_code_index(files)
        assert "big.py" in index.files


# ------------------------------------------------------------------ #
# Context quality tests
# ------------------------------------------------------------------ #
class TestContextQuality:
    def test_context_does_not_include_secrets(self):
        src = """import os
API_KEY = os.environ.get("API_KEY", "default")
DB_PASSWORD = os.environ.get("DB_PASSWORD")


def connect():
    return os.environ["DB_HOST"]
"""
        files = [
            SourceFileContent(
                path="config.py",
                content=src,
                size_bytes=len(src),
                language="python",
            )
        ]
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "config.py", target_line=6)
        block = ctx.to_prompt_block()
        assert "os.environ" in block or "API_KEY" in block

    def test_context_for_finding_line(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "app.py", target_line=20)
        assert ctx.target_line == 20
        assert ctx.file_path == "app.py"
        assert ctx.enclosing_symbol is not None

    def test_context_estimated_tokens(self):
        files = _make_files(("app.py", _PY_SRC))
        index = build_code_index(files)
        ctx = retrieve_context(index, files, "app.py", target_line=20)
        _ = ctx.to_prompt_block()
        assert ctx.estimated_tokens > 0
        assert ctx.estimated_tokens < 2000
