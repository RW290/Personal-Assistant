import { useEffect, useRef, useState } from "react";
import { api } from "./api.js";

export const canRecord = Boolean(navigator.mediaDevices?.getUserMedia && window.MediaRecorder);

export function useRecorder(onWords, onError) {
  const [recording, setRecording] = useState(false);
  const [writing, setWriting] = useState(false);
  const recorder = useRef(null);
  const open = useRef(true);

  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
      recorder.current?.stream.getTracks().forEach((track) => track.stop());
    };
  }, []);

  async function toggle() {
    if (recording) {
      recorder.current.stop();
      return;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      onError(new Error("The microphone is off for this app. Allow it in your browser's settings, or type instead."));
      return;
    }
    const pieces = [];
    const made = new MediaRecorder(stream);
    made.ondataavailable = (event) => pieces.push(event.data);
    made.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop());
      if (!open.current) return;
      setRecording(false);
      setWriting(true);
      try {
        const kind = made.mimeType || "audio/mp4";
        const name = kind.includes("webm") ? "recording.webm" : "recording.m4a";
        const body = await api.transcribe(new Blob(pieces, { type: kind }), name);
        onWords(body.text);
      } catch (e) {
        onError(e);
      } finally {
        setWriting(false);
      }
    };
    made.start();
    recorder.current = made;
    setRecording(true);
  }

  return { recording, writing, toggle };
}
