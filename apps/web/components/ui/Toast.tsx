"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import s from "./ui.module.css";

const ToastContext = createContext<((message: string) => void) | null>(null);

/** 알림 영역은 항상 DOM에 두어 읽기 프로그램이 바뀐 글을 읽게 합니다. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState("");
  const [visible, setVisible] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  const show = useCallback((next: string) => {
    setMessage(next);
    setVisible(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setVisible(false), 3200);
  }, []);

  useEffect(() => () => clearTimeout(timer.current), []);

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className={visible ? s.toast : `${s.toast} ${s.hidden}`} role="status" aria-live="polite">
        {message}
      </div>
    </ToastContext.Provider>
  );
}

/** const toast = useToast(); toast("저장했습니다") */
export function useToast() {
  const show = useContext(ToastContext);
  if (!show) throw new Error("useToast는 ToastProvider 안에서만 씁니다.");
  return show;
}
