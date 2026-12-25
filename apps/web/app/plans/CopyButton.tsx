"use client";

import { useEffect, useState, type ComponentProps } from "react";
import { Button } from "@/components/ui";

const DONE_MS = 1500;

/**
 * 복사 버튼 (API_SPEC 9-10). 복사되면 1.5초 동안 "✓ 복사됨"으로 바뀌어,
 * 여러 섹션을 차례로 붙여 넣을 때 어디까지 복사했는지 보이게 합니다.
 */
export function CopyButton({
  onCopy,
  children = "복사",
  ...props
}: Omit<ComponentProps<typeof Button>, "onClick"> & { onCopy: () => Promise<boolean> }) {
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!done) return;
    const timer = setTimeout(() => setDone(false), DONE_MS);
    return () => clearTimeout(timer);
  }, [done]);

  return (
    <Button {...props} onClick={async () => setDone(await onCopy())}>
      {done ? "✓ 복사됨" : children}
    </Button>
  );
}
