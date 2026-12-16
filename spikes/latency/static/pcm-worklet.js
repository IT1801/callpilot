const WIRE_SAMPLE_RATE = 16000;
const CHUNK_SAMPLES = 320;

class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / WIRE_SAMPLE_RATE;
    this.position = 0;
    this.pending = new Int16Array(CHUNK_SAMPLES);
    this.pendingCount = 0;
  }

  process(inputs) {
    const channel = inputs[0][0];
    if (!channel) return true;
    while (this.position < channel.length) {
      this.pushSample(channel[Math.floor(this.position)]);
      this.position += this.ratio;
    }
    this.position -= channel.length;
    return true;
  }

  pushSample(sample) {
    const clamped = Math.max(-1, Math.min(1, sample));
    this.pending[this.pendingCount++] = Math.round(clamped * 32767);
    if (this.pendingCount === CHUNK_SAMPLES) {
      const chunk = this.pending.slice().buffer;
      this.port.postMessage(chunk, [chunk]);
      this.pendingCount = 0;
    }
  }
}

registerProcessor("pcm-capture", PcmCaptureProcessor);
