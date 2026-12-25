"use client";

import { useState } from "react";
import { useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { copyText, planApi, saveBlob } from "@/lib/plans";

/** 섹션·전체 복사와 DOCX 받기 (API_SPEC 9-9·9-10). 평가·개선 화면과 문서 보기가 함께 씁니다. */
export function useExport(planId: number) {
  const toast = useToast();
  const [downloading, setDownloading] = useState(false);

  async function copy(text: string): Promise<boolean> {
    const ok = await copyText(text);
    toast(ok ? "복사했습니다" : "복사 권한이 없어 복사하지 못했습니다. 본문을 선택해 Ctrl+C로 복사하세요");
    return ok;
  }

  async function downloadDocx() {
    setDownloading(true);
    try {
      const { blob, filename } = await planApi.exportDocx(planId);
      saveBlob(blob, filename ?? `사업계획서_${planId}.docx`);
      toast("DOCX를 내려받았습니다");
    } catch (e) {
      toast(e instanceof ApiError && e.code === "PLAN_BUSY" ? "계획서를 만드는 중입니다. 끝난 뒤 받아 주세요" : "DOCX를 만들지 못했습니다");
    } finally {
      setDownloading(false);
    }
  }

  return { copy, downloadDocx, downloading };
}
