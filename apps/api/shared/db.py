"""service role Supabase 클라이언트 (TRD 2-2: api → supabase는 이 클라이언트 하나).

RLS를 우회하므로 API 서버 안에서만 쓰고, 소유 확인은 auth/ownership.py를 거친다.
"""

from functools import lru_cache

from supabase import Client, create_client

from shared.settings import get_settings


@lru_cache
def get_db() -> Client:
    s = get_settings()
    return create_client(s.SUPABASE_URL, s.SUPABASE_SERVICE_ROLE_KEY)
