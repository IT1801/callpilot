const WIRE_SAMPLE_RATE = 16000;
const INT16_RANGE = 32768;
const MS_PER_SECOND = 1000;

export type PcmPlayer = {
  play: (chunk: ArrayBuffer) => void;
  stop: () => void;
};

function toAudioBuffer(context: AudioContext, chunk: ArrayBuffer): AudioBuffer {
  const samples = new Int16Array(chunk);
  const buffer = context.createBuffer(1, samples.length, WIRE_SAMPLE_RATE);
  const channel = buffer.getChannelData(0);
  samples.forEach((sample, index) => {
    channel[index] = sample / INT16_RANGE;
  });
  return buffer;
}

function outputLatencyMs(context: AudioContext): number {
  return ((context.outputLatency || 0) + (context.baseLatency || 0)) * MS_PER_SECOND;
}

export function createPcmPlayer(
  context: AudioContext,
  onPlaybackStart: (delayMs: number) => void,
): PcmPlayer {
  let nextStartTime = 0;
  let playingSources: AudioBufferSourceNode[] = [];

  function play(chunk: ArrayBuffer) {
    const buffer = toAudioBuffer(context, chunk);
    const isStartOfUtterance = nextStartTime <= context.currentTime;
    const startAt = Math.max(nextStartTime, context.currentTime);
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    source.start(startAt);
    source.onended = () => {
      playingSources = playingSources.filter((playing) => playing !== source);
    };
    playingSources.push(source);
    nextStartTime = startAt + buffer.duration;
    if (isStartOfUtterance) {
      onPlaybackStart((startAt - context.currentTime) * MS_PER_SECOND + outputLatencyMs(context));
    }
  }

  function stop() {
    playingSources.forEach((source) => source.stop());
    playingSources = [];
    nextStartTime = 0;
  }

  return { play, stop };
}
