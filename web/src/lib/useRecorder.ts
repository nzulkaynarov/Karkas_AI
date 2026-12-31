import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

/** The longest a question may be said, seconds: the recording ends by itself. */
const LIMIT_S = 120;
/** What a browser can write, in the order we ask for it; an iPhone writes only the last. */
const KINDS = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
const ENDING: Record<string, string> = { "audio/webm": ".webm", "audio/mp4": ".m4a", "audio/ogg": ".ogg" };

type State = "idle" | "listening" | "writing";

/**
 * Says a question instead of typing it: the microphone is recorded in the page and the
 * portal writes down what was said (`POST /api/ai/heard`). The text is handed to
 * `onHeard`, nothing is sent anywhere else: the person reads it and sends it themselves.
 * `available` is false where a browser gives a page no microphone (a plain http address).
 */
export function useRecorder(onHeard: (text: string) => void) {
  const [state, setState] = useState<State>("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const available =
    typeof navigator !== "undefined" &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof MediaRecorder !== "undefined";

  const stop = useCallback(() => {
    if (timer.current) clearInterval(timer.current);
    timer.current = null;
    if (recorder.current?.state === "recording") recorder.current.stop();
  }, []);

  const start = useCallback(async () => {
    setError("");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError("Браузер не дал микрофон. Разрешите его для этой страницы и нажмите ещё раз.");
      return;
    }
    const kind = KINDS.find((k) => MediaRecorder.isTypeSupported?.(k));
    const rec = new MediaRecorder(stream, kind ? { mimeType: kind } : undefined);
    const parts: Blob[] = [];
    rec.ondataavailable = (e) => {
      if (e.data.size) parts.push(e.data);
    };
    rec.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      const said = (rec.mimeType || kind || "audio/webm").split(";")[0];
      const blob = new Blob(parts, { type: said });
      setState("writing");
      api
        .aiHeard(blob, `запись${ENDING[said] ?? ".webm"}`)
        .then((res) => onHeard(res.text))
        .catch((err: unknown) => setError(err instanceof Error ? err.message : String(err)))
        .finally(() => setState("idle"));
    };
    recorder.current = rec;
    setSeconds(0);
    setState("listening");
    rec.start();
    timer.current = setInterval(() => {
      setSeconds((prev) => {
        if (prev + 1 >= LIMIT_S) stop();
        return prev + 1;
      });
    }, 1000);
  }, [onHeard, stop]);

  // A panel that closes while listening lets the microphone go.
  useEffect(() => stop, [stop]);

  return { available, state, seconds, error, start, stop, limit: LIMIT_S };
}
