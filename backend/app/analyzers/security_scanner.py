"""Deterministic security scanner.

A small, well-attested rule set that catches the highest-signal issues
without a full SAST toolchain. Each hit carries real evidence. This is a
first pass; it does not replace a full scanner (Semgrep, Bandit, etc.).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from ..models import Category, Finding, Severity, SourceFileContent
from .static_analyzer import _Rule, _scan  # reuse engine

SECURITY_RULES: Sequence[_Rule] = (
    _Rule(
        "hardcoded_credential",
        r"(?i)\b(password|passwd|pwd|secret|api_key|apikey|access_key|private_key|auth_token|token)\s*[:=]\s*['\"][^'\"\s]{6,}['\"]",
        Severity.HIGH,
        Category.SECURITY,
        "Hardcoded credential or secret in source",
        "A literal value is assigned to a credential-looking variable. Secrets in "
        "source control are compromised by anyone who can read the repository.",
        "Move the value to an environment variable or a secrets manager; rotate the "
        "exposed credential and purge it from git history.",
        confidence=0.85,
    ),
    _Rule(
        "tls_verification_disabled",
        r"verify\s*=\s*False\b|_create_unverified_context\(|InsecureSkipVerify\s*:\s*true",
        Severity.CRITICAL,
        Category.SECURITY,
        "TLS certificate verification disabled",
        "Disabling certificate validation allows man-in-the-middle attacks on " "all traffic.",
        "Always verify certificates; if using a private CA, point the client at it.",
        confidence=0.95,
    ),
    _Rule(
        "shell_true",
        r"shell\s*=\s*True\b|subprocess\.[a-z_]+\([^)]*shell",
        Severity.HIGH,
        Category.SECURITY,
        "subprocess with shell=True",
        "Running commands through a shell with dynamic input enables command " "injection.",
        "Pass the argument list directly to subprocess and avoid shell=True.",
        ("python",),
        confidence=0.90,
    ),
    _Rule(
        "os_system",
        r"os\.(system|popen)\s*\(",
        Severity.HIGH,
        Category.SECURITY,
        "Use of os.system / os.popen",
        "Shell execution through os.system ignores argument separation and is a "
        "classic command-injection vector.",
        "Use subprocess with a list of arguments and check=True.",
        ("python",),
        confidence=0.95,
    ),
    _Rule(
        "unsafe_deserialization",
        r"pickle\.loads?\s*\(|yaml\.load\s*\((?![^)]*SafeLoader|[^)]*Loader=)",
        Severity.HIGH,
        Category.SECURITY,
        "Unsafe deserialization (pickle / yaml.load)",
        "Deserializing untrusted data with pickle or plain yaml.load can execute "
        "arbitrary code.",
        "Use pickle only on fully trusted data; use yaml.safe_load for YAML.",
        ("python",),
        confidence=0.90,
    ),
    _Rule(
        "insecure_random",
        r"(?i)\brandom\.(random|randint|choice|getrandbits|uniform|sample)\s*\([^)]*(token|secret|otp|captcha|password|key)",
        Severity.MEDIUM,
        Category.SECURITY,
        "Non-cryptographic random used for a security value",
        "The random module is not cryptographically secure; values used for "
        "tokens or secrets must come from secrets/os.urandom.",
        "Use the secrets module (secrets.token_urlsafe, secrets.randbelow).",
        ("python",),
        confidence=0.85,
    ),
    _Rule(
        "weak_hash",
        r"hashlib\.(md5|sha1)\s*\(|crypto\.createHash\s*\(\s*['\"](md5|sha1)['\"]|crypto\.createHash\(['\"](md5|sha1)['\"]\)",
        Severity.MEDIUM,
        Category.SECURITY,
        "Weak hash algorithm (MD5/SHA-1)",
        "MD5 and SHA-1 are collision-broken; do not use them for integrity or " "password storage.",
        "Use SHA-256 or better; use a KDF (bcrypt/scrypt/argon2) for passwords.",
        confidence=0.90,
    ),
    _Rule(
        "string_sql",
        r"execute\s*\(\s*(f['\"]|['\"][^'\"]*\{)",
        Severity.CRITICAL,
        Category.SECURITY,
        "Possible SQL injection via string-built query",
        "A query appears to be built by string interpolation. If any fragment is "
        "user-controlled, this is SQL injection.",
        "Use parameterised queries (cursor.execute(sql, params)).",
        ("python",),
        confidence=0.80,
    ),
    _Rule(
        "url_credentials",
        r"https?://[^/@\s]+:[^@\s]+@",
        Severity.HIGH,
        Category.SECURITY,
        "Credentials embedded in a URL",
        "Usernames/passwords inside URLs leak into logs, history and error " "messages.",
        "Pass credentials via headers or a secrets manager instead.",
        confidence=0.90,
    ),
    _Rule(
        "debug_mode",
        r"(?i)^\s*(app\.)?debug\s*=\s*(True|true)\b",
        Severity.MEDIUM,
        Category.SECURITY,
        "Debug mode enabled in application code",
        "Debug mode can expose stack traces, local variables and debug tooling " "to end users.",
        "Keep debug off in production; gate it behind a non-default flag.",
        path_excludes=("test",),
        confidence=0.70,
    ),
    _Rule(
        "jwt_no_algorithms",
        r"jwt\.decode\s*\((?:(?![^)]*algorithms)[^)])",
        Severity.MEDIUM,
        Category.SECURITY,
        "JWT verified without pinning the algorithm",
        "Decoding without specifying an allowed algorithm set allows attackers "
        "to confuse the verifier about which algorithm to trust.",
        "Pass algorithms=['HS256'] (or the specific set you trust) to jwt.decode.",
        ("python",),
        confidence=0.85,
    ),
    _Rule(
        "eval_exec",
        r"\b(eval|exec)\s*\(",
        Severity.HIGH,
        Category.SECURITY,
        "Dynamic code execution (eval/exec)",
        "eval/exec on any dynamic value is a code-injection risk.",
        "Avoid dynamic execution; use an explicit mapping or a safe parser.",
        ("python", "javascript"),
        confidence=0.80,
    ),
    _Rule(
        "dangerous_rsync",
        r"rsync\s+[^;&\n]*--delete(?:-after|-before)?\s*[^;&\n]*\S+/",
        Severity.MEDIUM,
        Category.SECURITY,
        "rsync --delete against a broad target",
        "An rsync with --delete pointing at a broad or user-influenced path can "
        "wipe far more than intended.",
        "Scope the --delete to the destination you actually manage; add "
        "--max-delete for a safety cap.",
        ("shell", "generic"),
        confidence=0.75,
    ),
    # -- new rules ------------------------------------------------------- #
    _Rule(
        "ssrf_variable_url",
        r"(?:requests|httpx|urllib\.request)\.(?:get|post|put|delete|request)\s*\(\s*[a-zA-Z_][\w.]*\s*[,)]",
        Severity.MEDIUM,
        Category.SECURITY,
        "Possible SSRF via user-controlled URL",
        "If the URL passed to requests/httpx/urllib is derived from user input "
        "without validation, an attacker can make the server request internal "
        "resources (SSRF).",
        "Validate and restrict the target URL to expected domains; block private "
        "IP ranges (10.x, 172.16-31.x, 192.168.x, 127.x).",
        ("python",),
        confidence=0.65,
    ),
    _Rule(
        "xxe_parse",
        r"(?:ElementTree|ET)\.(?:parse|fromstring)\s*\(\s*[a-zA-Z_][\w.]*\s*[,)]|xml\.sax\.\w+\s*\(\s*[a-zA-Z_][\w.]*\s*[,)]",
        Severity.MEDIUM,
        Category.SECURITY,
        "XML parsing of untrusted input (XXE risk)",
        "Parsing XML from untrusted sources without disabling external entities "
        "can lead to XML External Entity (XXE) attacks and data exfiltration.",
        "Use a hardened parser: disable external entity resolution "
        "(libxml2 with `no_network=True` or `xml.etree` with a DTD-disabled "
        "factory).",
        ("python",),
        confidence=0.80,
    ),
    _Rule(
        "insecure_temp",
        r"tempfile\.mktemp\s*\(",
        Severity.MEDIUM,
        Category.SECURITY,
        "Insecure temporary file creation (tempfile.mktemp)",
        "`tempfile.mktemp` creates a file with a predictable name, which is "
        "vulnerable to symlink attacks on multi-user systems.",
        "Use `tempfile.NamedTemporaryFile` or `tempfile.mkstemp` instead.",
        ("python",),
        confidence=0.90,
    ),
    _Rule(
        "ecb_mode",
        r"(?i)\bmode\s*=\s*['\"]ecb['\"]|MODE_ECB\b|cipher\.MODE_ECB",
        Severity.MEDIUM,
        Category.SECURITY,
        "AES in ECB mode (no semantic security)",
        "ECB mode encrypts identical blocks to identical ciphertext, leaking "
        "structural information about the plaintext.",
        "Use a mode with authentication: AES-GCM or AES-CCM.",
        ("python", "javascript", "go", "java", "c", "cpp", "csharp"),
        confidence=0.85,
    ),
)


def scan_security(files: Iterable[SourceFileContent]) -> list[Finding]:
    """Run security rules over the given files."""
    return _scan(files, SECURITY_RULES)
