import os
import sys
sys.path.insert(0, '..')
from app.config import get_settings
s = get_settings()
print(f'GITHUB_TOKEN: {s.github_token is not None}')
print(f'AI_PROVIDER: {s.ai_provider}')
print(f'EFFECTIVE_PROVIDER: {s.effective_provider()}')
print(f'DATABASE_PATH: {s.database_path}')
print(f'API_AUTH_KEY: {s.api_auth_key is not None}')