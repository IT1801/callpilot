const WORKLET_URL = "/audio/pcm-worklet.js";
const WORKLET_NAME = "pcm-capture";

export type StopMicrophone = () => void;

export type StartMicrophone = (context: AudioContext, onChunk: (chunk: ArrayBuffer) => void) => Promise<StopMicrophone>;

export async function startMicrophone(
  context: AudioContext,
  onChunk: (chunk: ArrayBuffer) => void,
): Promise<StopMicrophone> {
  await context.audioWorklet.addModule(WORKLET_URL);
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  });
  const source = context.createMediaStreamSource(stream);
  const capture = new AudioWorkletNode(context, WORKLET_NAME);
  capture.port.onmessage = (event: MessageEvent<ArrayBuffer>) => onChunk(event.data);
  source.connect(capture);

  return () => {
    source.disconnect();
    capture.disconnect();
    stream.getTracks().forEach((track) => track.stop());
  };
}
