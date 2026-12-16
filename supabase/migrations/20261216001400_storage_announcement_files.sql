-- 첨부 원본 비공개 버킷 (DATA_MODEL 6-6)
-- 경로: {announcement_id}/{file_id}/{원본 파일명}. 정책 없음 → API 서버(service role)만 접근
insert into storage.buckets (id, name, public)
values ('announcement-files', 'announcement-files', false)
on conflict (id) do nothing;
