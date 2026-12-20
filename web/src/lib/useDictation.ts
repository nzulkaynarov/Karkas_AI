import { useCallback, useState } from "react";

type Recognition = {
  lang: string;
  interimResults: boolean;
  onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
  onend: () => void;
  onerror: () => void;
  start: () => void;
};

type SpeechWindow = {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

/** Russian speech-to-text via the browser's Web Speech API; `supported` is false where absent. */
export function useDictation(onPhrase: (phrase: string) => void) {
  const [listening, setListening] = useState(false);
  const supported =
    typeof window !== "undefined" &&
    ("SpeechRecognition" in window || "webkitSpeechRecognition" in window);

  const start = useCallback(() => {
    const speechWin = window as unknown as SpeechWindow;
    const Rec = speechWin.SpeechRecognition || speechWin.webkitSpeechRecognition;
    if (!Rec) return;
    const rec = new Rec();
    rec.lang = "ru-RU";
    rec.interimResults = false;
    setListening(true);
    rec.onresult = (ev) => {
      const phrase = ev.results[0]?.[0]?.transcript;
      if (phrase) onPhrase(phrase);
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    rec.start();
  }, [onPhrase]);

  return { supported, listening, start };
}
