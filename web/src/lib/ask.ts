import { createContext, useContext } from "react";

/** Opens «Поручить ИИ-ГИП или спросить» from anywhere on a page (the top bar owns the sheet). */
export const AskContext = createContext<() => void>(() => {});

export function useAsk() {
  return useContext(AskContext);
}
